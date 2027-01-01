"""
Jarvis voice: talk and listen at the same time, and cut in whenever you like (FastAPI, one WebSocket per conversation).
What is said goes to the Jarvis server (/api/voice/duplex_turn), which answers; this program does the hearing and the speaking.
Everything here needs X-Voice-Token, except a page opened on this computer itself. Start it with: python server.py
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from contextlib import asynccontextmanager
import hmac
import json
import sys
from urllib.parse import urlsplit
from difflib import SequenceMatcher
import re
import time
from collections import OrderedDict, deque
from typing import Awaitable, Callable, Dict, List, Optional

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import config
from hud_bridge import MacBrainHUDBridge, TurnHUDEnvelopeTracker
from llm_tts import StreamingVoiceResponder
from stt import LocalSTT
from vad import SileroONNXEngine, SileroVADSession

vad_engine: Optional[SileroONNXEngine] = None
stt_engine: Optional[LocalSTT] = None
responder: Optional[StreamingVoiceResponder] = None
hud_bridge: Optional[MacBrainHUDBridge] = None


DESK_MUTE_FLAG = Path(os.getenv("JARVIS_DESK_MUTE_FLAG", str(Path.home() / ".jarvis_desk_muted")))

_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}

# Actions a remote viewer may ask the primary desk tab to perform.
_REMOTE_ACTIONS = {"toggle_mic", "barge_in", "reset", "text_input", "set_interject", "set_stt_mode", "config", "sync", "reload"}


class RemoteViewerHub:
    """Mirrors the single primary desk session (the `?desk=1` tab on this computer) to any number of remote
    browser viewers (`/ws/remote`). Viewers never get audio and never own a pipeline; their button
    presses are relayed to the desk tab as `remote_cmd` messages."""

    FEED_MAX = 80

    def __init__(self) -> None:
        self._queues: Dict[WebSocket, asyncio.Queue] = {}
        self.ui: dict = {}
        self.hello: Optional[dict] = None
        self.latency: Optional[dict] = None
        self.feed: "OrderedDict[str, dict]" = OrderedDict()
        self.log: deque = deque(maxlen=200)
        self.epoch = 0
        self._seq = 0
        self._last_vad = 0.0

    @property
    def count(self) -> int:
        return len(self._queues)

    def add(self, ws: WebSocket) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._queues[ws] = q
        return q

    def remove(self, ws: WebSocket) -> None:
        self._queues.pop(ws, None)

    def new_desk_epoch(self) -> None:
        self.epoch += 1

    def broadcast(self, payload: dict) -> None:
        """Non-blocking fan-out: a slow viewer drops frames instead of stalling the desk pipeline."""
        if not self._queues:
            return
        txt = json.dumps(payload)
        for q in list(self._queues.values()):
            try:
                q.put_nowait(txt)
            except asyncio.QueueFull:
                pass

    def _feed_put(self, key: str, payload: dict) -> None:
        self.feed[key] = payload
        while len(self.feed) > self.FEED_MAX:
            self.feed.popitem(last=False)

    def mirror(self, payload: dict) -> None:
        """Called with every JSON event the server sends to the primary desk tab."""
        t = payload.get("type")
        if t in ("pong", "desk_mute", "desk_start", "desk_stop", "remote_cmd"):
            return
        if t == "vad":
            now = time.monotonic()
            if now - self._last_vad < 0.08:
                return
            self._last_vad = now
        elif t == "hello":
            self.hello = payload
        elif t == "latency":
            self.latency = payload
        elif t == "transcript":
            self._seq += 1
            self._feed_put(f"u{self._seq}", payload)
        elif t in ("assistant_token", "assistant_done"):
            key = f"{self.epoch}-{payload.get('turn_id')}"
            payload = dict(payload, turn_key=key)
            prev = self.feed.get(f"a{key}")
            stored = dict(payload)
            if prev and not stored.get("text"):
                stored["text"] = prev.get("text", "")
            self._feed_put(f"a{key}", stored)
        elif t == "history_cleared":
            self.feed.clear()
        self.broadcast(payload)

    def set_ui(self, ui: dict) -> None:
        self.ui = ui
        self.broadcast({"type": "ui_sync", "ui": ui})

    def add_log(self, line: str) -> None:
        line = str(line)[:500]
        self.log.append(line)
        self.broadcast({"type": "desk_log", "line": line})

    def hello_for_viewer(self) -> dict:
        return {
            "type": "remote_hello",
            "desk_connected": desk_mgr.connected,
            "desk_active": desk_mgr.session_active,
            "desk_muted": desk_mgr.muted,
            "viewers": self.count,
            "ui": self.ui,
            "hello": self.hello,
            "latency": self.latency,
            "feed": list(self.feed.values()),
            "log": list(self.log),
        }


viewer_hub = RemoteViewerHub()


class DeskSessionManager:
    """Coordinates openWakeWord (`POST /api/desk/wake`) with the standby `?desk=1` browser tab."""

    def __init__(self) -> None:
        self._tabs: Dict[WebSocket, Callable[[dict], Awaitable[None]]] = {}
        self._aborts: Dict[WebSocket, Callable[[], Awaitable[None]]] = {}
        self.ws: Optional[WebSocket] = None
        self.send_fn: Optional[Callable[[dict], Awaitable[None]]] = None
        self.done_event = asyncio.Event()
        self.done_event.set()
        self.session_active: bool = False
        self.last_reason: str = "idle"
        self._wake_lock = asyncio.Lock()

    def register(
        self,
        ws: WebSocket,
        send_fn: Callable[[dict], Awaitable[None]],
        abort_fn: Optional[Callable[[], Awaitable[None]]] = None,
    ) -> None:
        self._tabs[ws] = send_fn
        if abort_fn is not None:
            self._aborts[ws] = abort_fn
        self.ws = ws
        self.send_fn = send_fn
        viewer_hub.new_desk_epoch()
        viewer_hub.broadcast({"type": "desk_presence", "connected": True})
        print(f"[VoiceWS] Desk standby browser tab registered (?desk=1, open_tabs={len(self._tabs)})", flush=True)

    def set_abort_fn(self, ws: WebSocket, abort_fn: Callable[[], Awaitable[None]]) -> None:
        self._aborts[ws] = abort_fn

    def unregister(self, ws: WebSocket) -> None:
        self._tabs.pop(ws, None)
        self._aborts.pop(ws, None)
        if self.ws is ws:
            if self._tabs:
                # Fall back to the newest remaining open ?desk=1 tab
                last_ws = next(reversed(self._tabs))
                self.ws = last_ws
                self.send_fn = self._tabs[last_ws]
            else:
                self.ws = None
                self.send_fn = None
            if self.session_active:
                self.last_reason = "desk_tab_disconnected"
                self.session_active = False
            self.done_event.set()
            viewer_hub.broadcast({"type": "desk_presence", "connected": self.connected})
            print(f"[VoiceWS] Desk standby browser tab disconnected (remaining_tabs={len(self._tabs)})", flush=True)

    def notify_done(self, ws: WebSocket, reason: str = "done") -> None:
        if self.ws is ws or self.session_active:
            self.last_reason = reason or "done"
            self.session_active = False
            self.done_event.set()
            print(f"[VoiceWS] Desk session finished (reason={self.last_reason})", flush=True)

    @property
    def muted(self) -> bool:
        return DESK_MUTE_FLAG.exists()

    async def set_muted(self, value: bool) -> None:
        if value:
            DESK_MUTE_FLAG.write_text(str(time.time()))
            # Immediately abort any in-flight LLM/Kokoro TTS stream + flush browser audio playback
            for abort_fn in list(self._aborts.values()):
                try:
                    await abort_fn()
                except Exception:
                    pass
        else:
            try:
                DESK_MUTE_FLAG.unlink()
            except FileNotFoundError:
                pass
        viewer_hub.broadcast({"type": "desk_mute", "muted": value})
        for fn in list(self._tabs.values()):
            try:
                if value:
                    await fn({"type": "desk_stop", "reason": "muted"})
                await fn({"type": "desk_mute", "muted": value})
            except Exception:
                pass
        if value and self.session_active:
            self.last_reason = "muted"
            self.session_active = False
            self.done_event.set()
        if hud_bridge:
            if value:
                hud_bridge.emit_idle_now()
            else:
                hud_bridge.emit_state("idle")
        print(f"[VoiceWS] Desk mic {'MUTED (wake word off)' if value else 'UNMUTED (wake word on)'}", flush=True)

    @property
    def connected(self) -> bool:
        return self.ws is not None and self.send_fn is not None

    async def wake_and_wait(self, timeout_s: float = 300.0) -> tuple[int, dict]:
        if not self.connected or self.send_fn is None:
            return 503, {"ok": False, "connected": False, "error": "No desk browser tab (?desk=1) connected"}

        async with self._wake_lock:
            if not self.connected or self.send_fn is None:
                return 503, {"ok": False, "connected": False, "error": "No desk browser tab (?desk=1) connected"}

            self.done_event.clear()
            self.session_active = True
            self.last_reason = "active"
            t0 = time.monotonic()

            try:
                await self.send_fn({"type": "desk_start", "ts": time.time()})
            except Exception as e:
                self.session_active = False
                self.done_event.set()
                return 503, {"ok": False, "connected": False, "error": f"Failed to signal desk tab: {e}"}

            print("[VoiceWS] Sent desk_start to desk tab; waiting for desk_done...", flush=True)
            try:
                await asyncio.wait_for(self.done_event.wait(), timeout=timeout_s)
                dur = round(time.monotonic() - t0, 2)
                if self.last_reason == "desk_tab_disconnected" and dur < 0.5:
                    return 503, {"ok": False, "connected": False, "error": "Desk tab disconnected on wake"}
                return 200, {"ok": True, "reason": self.last_reason, "duration_s": dur}
            except asyncio.TimeoutError:
                self.session_active = False
                self.last_reason = "wake_timeout"
                if self.send_fn is not None:
                    try:
                        await self.send_fn({"type": "desk_stop", "reason": "server_timeout"})
                    except Exception:
                        pass
                return 200, {"ok": True, "reason": "wake_timeout", "duration_s": round(time.monotonic() - t0, 2)}


desk_mgr = DeskSessionManager()

_STOP_ECHO_WORDS = {"a", "an", "the", "is", "it", "its", "to", "of", "in", "on", "for", "and", "sir"}


def _norm_echo_words(text: str) -> List[str]:
    clean = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    return [w for w in clean.split() if w]


def is_likely_speaker_echo(heard_text: str, assistant_text: str) -> bool:
    """Detects when the microphone picked up Jarvis's own spoken output from the speakers."""
    if not heard_text or not assistant_text:
        return False
    hw = _norm_echo_words(heard_text)
    aw = _norm_echo_words(assistant_text)
    if not hw or not aw:
        return False
    h_str = " ".join(hw)
    a_str = " ".join(aw)
    # Direct substring match (e.g. "turned on computer", "the computer is all", "if you d like to")
    if len(h_str) >= 6 and h_str in a_str:
        return True
    # Catch clipped word echoes (e.g. 'the computer is all' vs 'the computer is already on')
    if len(h_str) >= 8:
        win = len(h_str)
        for i in range(0, max(1, len(a_str) - win + 6), 3):
            if SequenceMatcher(None, h_str, a_str[i : i + win + 3]).ratio() >= 0.82:
                return True
    # High token overlap with what Jarvis just said
    a_set = set(aw)
    if len(hw) >= 2:
        overlap = sum(1 for w in hw if w in a_set) / float(len(hw))
        content_hw = [w for w in hw if w not in _STOP_ECHO_WORDS]
        content_overlap = (
            sum(1 for w in content_hw if w in a_set) / float(len(content_hw))
            if content_hw
            else overlap
        )
        if overlap >= 0.75 and content_overlap >= 0.66:
            return True
    return False


_DISABLE_INTERJECT_RE = re.compile(
    r"\b(don'?t|do\s+not|stop|never|disable|turn\s+off)\s+(interrupt(?:ing)?|cut(?:ting)?\s+me\s+off|auto[- ]?interrupt)",
    re.I,
)
_ENABLE_INTERJECT_RE = re.compile(
    r"\b(interrupt\s+me|cut\s+me\s+off|stop\s+me\s+(?:if|when|whenever)|correct\s+me\s+(?:immediately|right\s+away|when|if))",
    re.I,
)


# Spoken "mute" command: the whole utterance must be a mute request (so "mute the TV" still goes to the brain)
_VOICE_MUTE_RE = re.compile(
    r"^(?:(?:hey|ok(?:ay)?|yo)\s+)?(?:jarvis\s+)?(?:please\s+)?"
    r"(?:(?:go\s+(?:on\s+)?)?mute"
    r"(?:\s+(?:yourself|it|now|please|(?:the\s+|your\s+|desk\s+|the\s+desk\s+)?(?:mic|microphone)))*"
    r"|go\s+on\s+mute)"
    r"(?:\s+(?:jarvis|please|now))*$",
    re.I,
)


def is_voice_mute_command(text: str) -> bool:
    clean = re.sub(r"[^a-z\s']", " ", (text or "").lower())
    clean = re.sub(r"\s+", " ", clean).strip()
    clean = re.sub(r"\b(?:moot|mutes|muted)\b", "mute", clean)
    clean = re.sub(r"\bmute(?:\s+mute)+\b", "mute", clean)  # "mute mute"
    return bool(clean) and len(clean.split()) <= 6 and bool(_VOICE_MUTE_RE.match(clean))


@asynccontextmanager
async def lifespan(app: FastAPI):
    global vad_engine, stt_engine, responder, hud_bridge
    t0 = time.perf_counter()
    print("[VoiceWS] Initializing Silero VAD v5 (ONNX)...", flush=True)
    vad_engine = SileroONNXEngine(config.SILERO_MODEL_PATH)

    print(f"[VoiceWS] Loading faster-whisper ({config.STT_MODEL}, {config.STT_COMPUTE_TYPE})...", flush=True)
    stt_engine = LocalSTT()
    stt_engine.warmup()

    print(f"[VoiceWS] Warming Ollama ({config.OLLAMA_MODEL})...", flush=True)
    responder = StreamingVoiceResponder()
    await responder.warmup_llm()

    hud_bridge = MacBrainHUDBridge()

    boot_ms = int((time.perf_counter() - t0) * 1000)
    print(
        f"[VoiceWS] Ready in {boot_ms}ms | JarvisBrain={config.JARVIS_SERVER_URL} "
        f"(enabled={config.USE_JARVIS_BRAIN}) | BrainHUD={hud_bridge.base_url} (enabled={hud_bridge.enabled})",
        flush=True,
    )
    yield
    if hud_bridge:
        await hud_bridge.close()
    if responder:
        await responder.close()


app = FastAPI(title="Jarvis Local Full-Duplex Voice Server", lifespan=lifespan)


class Door:
    """Lets in the Jarvis server, which shows the token, and a page opened on this computer itself. Nobody else: this program can hear, and it speaks for you."""

    def __init__(self, app):
        self.app = app

    @staticmethod
    def may(scope) -> bool:
        h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        given = h.get("x-voice-token", "")
        if given:
            return bool(config.TOKEN) and hmac.compare_digest(given.encode(), config.TOKEN.encode())
        if (scope.get("client") or ("",))[0] not in _LOOPBACK_HOSTS or any(k in h for k in ("x-forwarded-for", "forwarded", "cf-connecting-ip", "x-real-ip")):
            return False
        host, origin = h.get("host", ""), h.get("origin")
        name = (urlsplit("//" + host).hostname or "")
        return name in _LOOPBACK_HOSTS and (origin is None or urlsplit(origin).netloc == host)      # not a web page from somewhere else, open in this computer's browser

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket") or scope.get("path") == "/health" or self.may(scope):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            await receive()
            return await send({"type": "websocket.close", "code": 1008})
        await JSONResponse({"error": "X-Voice-Token is missing or wrong"}, status_code=401)(scope, receive, send)


app.add_middleware(Door)

config.STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")


@app.get("/health")
async def health():
    return JSONResponse(
        {
            "status": "ok",
            "vad_loaded": vad_engine is not None,
            "stt_loaded": stt_engine is not None,
        }
    )


@app.get("/api/desk/status")
async def api_desk_status():
    return JSONResponse(
        {
            "connected": desk_mgr.connected,
            "active": desk_mgr.session_active,
            "muted": desk_mgr.muted,
            "last_reason": desk_mgr.last_reason,
            "remote_viewers": viewer_hub.count,
        }
    )


@app.post("/api/desk/mute")
async def api_desk_mute(request: Request):
    """Body {"muted": true|false}; omit body to toggle. Wake daemon reads the same flag file."""
    target = None
    try:
        body = await request.json()
        if isinstance(body, dict) and "muted" in body:
            target = bool(body["muted"])
    except Exception:
        pass
    if target is None:
        target = not desk_mgr.muted
    await desk_mgr.set_muted(target)
    return JSONResponse({"ok": True, "muted": desk_mgr.muted})


def _desk_state_payload() -> dict:
    ui = viewer_hub.ui or {}
    return {
        "connected": desk_mgr.connected,
        "active": desk_mgr.session_active,
        "muted": desk_mgr.muted,
        "session_active": bool(ui.get("deskSessionActive")) or desk_mgr.session_active,
        "mic_active": bool(ui.get("micActive")),
        "proactive_interrupt": ui.get("proactiveInterrupt"),
        "ui_state": ui.get("uiState"),
        "state_text": ui.get("stateText"),
        "remote_viewers": viewer_hub.count,
    }


async def _relay_remote_cmd(ctrl: dict, origin: str) -> Optional[str]:
    """Relays a viewer/HUD command to the primary desk tab. Returns an error string, or None on success."""
    action = ctrl.get("action")
    if action == "desk_mute":
        if "muted" in ctrl and ctrl["muted"] is not None:
            target_muted = bool(ctrl["muted"])
        else:
            target_muted = not desk_mgr.muted
        await desk_mgr.set_muted(target_muted)
        return None
    if action not in _REMOTE_ACTIONS:
        return f"unknown action {action!r}"
    if not desk_mgr.connected or desk_mgr.send_fn is None:
        return "The desk window isn't open"
    if action == "toggle_mic" and desk_mgr.muted and not desk_mgr.session_active:
        await desk_mgr.set_muted(False)
    cmd = {k: v for k, v in ctrl.items() if k in ("action", "text", "enabled", "mode", "values")}
    if action == "set_interject" and ("enabled" not in ctrl or ctrl["enabled"] is None):
        cur_ij = (viewer_hub.ui or {}).get("proactiveInterrupt")
        if cur_ij is None:
            cur_ij = config.PROACTIVE_INTERJECT_DEFAULT
        cmd["enabled"] = not bool(cur_ij)
    cmd["type"] = "remote_cmd"
    cmd["from"] = origin
    try:
        await desk_mgr.send_fn(cmd)
    except Exception as e:
        return f"Relay to desk failed: {e}"
    return None


@app.get("/api/desk/state")
async def api_desk_state():
    """Desk status plus the desk tab's live UI snapshot (for the Brain HUD controls)."""
    return JSONResponse(_desk_state_payload())


@app.post("/api/desk/remote")
async def api_desk_remote(request: Request):
    """Body {"action": "toggle_mic" | "set_interject" | "desk_mute" | ..., ...}: same commands as /ws/remote."""
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        return JSONResponse({"ok": False, "error": "JSON body required"}, status_code=400)
    origin = (request.headers.get("x-remote-origin") or (request.client.host if request.client else "http"))[:60]
    err = await _relay_remote_cmd(body, origin)
    if err:
        return JSONResponse({"ok": False, "error": err, **_desk_state_payload()}, status_code=409)
    return JSONResponse({"ok": True, **_desk_state_payload()})


@app.post("/api/desk/wake")
async def api_desk_wake(request: Request):
    timeout_s = 300.0
    try:
        if request.headers.get("content-length") not in (None, "0", ""):
            body = await request.json()
            if isinstance(body, dict) and body.get("timeout"):
                timeout_s = max(5.0, min(900.0, float(body["timeout"])))
    except Exception:
        pass
    q_to = request.query_params.get("timeout")
    if q_to:
        try:
            timeout_s = max(5.0, min(900.0, float(q_to)))
        except ValueError:
            pass

    if desk_mgr.muted:
        return JSONResponse({"ok": False, "muted": True, "error": "Desk mic is muted"}, status_code=423)

    if not desk_mgr.connected:
        return JSONResponse(
            {"ok": False, "connected": False, "error": "No desk browser tab (?desk=1) connected"},
            status_code=503,
        )

    if hud_bridge:
        hud_bridge.emit_state("listening")

    code, payload = await desk_mgr.wake_and_wait(timeout_s=timeout_s)
    if hud_bridge and not desk_mgr.session_active:
        hud_bridge.emit_state("idle")
    return JSONResponse(payload, status_code=code)


@app.get("/")
@app.get("/voice.html")
async def serve_voice_html():
    html_path = config.STATIC_DIR / "voice.html"
    if html_path.exists():
        return FileResponse(str(html_path), media_type="text/html")
    return HTMLResponse("<h3>Jarvis Voice WS Backend is running.</h3>")


@app.websocket("/ws/voice")
async def ws_voice(ws: WebSocket):
    await ws.accept()
    client_host = ws.client.host if ws.client else "unknown"
    username = (ws.query_params.get("user") or config.DEFAULT_USER).strip() or config.DEFAULT_USER
    chat_id = (ws.query_params.get("chat_id") or "").strip()
    page = (ws.query_params.get("page") or "").strip()      # which page is talking, so Jarvis can ask it for a picture
    is_desk = (ws.query_params.get("desk") or "").strip() in ("1", "true", "yes")
    if is_desk and client_host not in _LOOPBACK_HOSTS:
        # Only this computer itself may own the primary desk session (mic + speakers); others must use /ws/remote.
        print(f"[VoiceWS] Rejected remote ?desk=1 connection from {client_host}", flush=True)
        try:
            await ws.send_text(json.dumps({"type": "error", "stage": "desk", "message": "desk=1 is only allowed from this computer itself; use the remote view"}))
            await ws.close(code=4003)
        except Exception:
            pass
        return
    print(f"[VoiceWS] Client connected from {client_host} (user={username}, desk={is_desk})", flush=True)

    assert vad_engine is not None and stt_engine is not None and responder is not None
    vad_session = SileroVADSession(vad_engine)
    send_lock = asyncio.Lock()

    history: List[Dict[str, str]] = []
    last_completed_turn_id: Optional[int] = None
    last_completed_spoken_clauses: List[str] = []
    last_assistant_spoken_text: str = ""
    last_assistant_spoken_mono: float = 0.0
    last_private = False

    tts_voice = config.KOKORO_VOICE
    tts_speed = config.KOKORO_SPEED
    proactive_interrupt = config.PROACTIVE_INTERJECT_DEFAULT
    interject_rule = ""

    turn_id = 0
    active_turn_task: Optional[asyncio.Task] = None
    playback_tail_task: Optional[asyncio.Task] = None
    interject_check_task: Optional[asyncio.Task] = None
    last_checked_words = 0
    playback_end_mono = 0.0
    client_playing = False
    played_out_mono = 0.0      # when the browser had played everything; 0 while something is playing
    to_say: List[Dict[str, str]] = []       # things the server wants said (a question from a task on a PC, or how it ended), once nobody is talking
    say_task: Optional[asyncio.Task] = None
    said_id = ""               # the last of those, until the next turn

    async def send_json(payload: dict):
        async with send_lock:
            try:
                await ws.send_text(json.dumps(payload))
            except (WebSocketDisconnect, RuntimeError):
                pass
        if is_desk and desk_mgr.ws is ws:
            viewer_hub.mirror(payload)

    async def send_pcm(pcm_bytes: bytes):
        async with send_lock:
            try:
                await ws.send_bytes(pcm_bytes)
            except (WebSocketDisconnect, RuntimeError):
                pass

    if is_desk:
        desk_mgr.register(ws, send_json)

    def is_assistant_busy() -> bool:
        if active_turn_task is not None and not active_turn_task.done():
            return True
        now = time.monotonic()
        # Keep strict barge-in echo protection active until browser sends playback_done (with +1.5s safety cap)
        if client_playing and now < (playback_end_mono + 1.5):
            return True
        return now < playback_end_mono

    def cancel_interject_probe():
        nonlocal interject_check_task, last_checked_words
        last_checked_words = 0
        if interject_check_task and not interject_check_task.done():
            interject_check_task.cancel()
        interject_check_task = None

    async def cancel_active_turn(reason: str):
        nonlocal turn_id, active_turn_task, playback_tail_task, playback_end_mono, client_playing, last_completed_turn_id
        interrupted_id = turn_id
        was_still_playing = client_playing or (time.monotonic() < playback_end_mono)
        turn_id += 1
        playback_end_mono = 0.0
        client_playing = False

        if playback_tail_task and not playback_tail_task.done():
            playback_tail_task.cancel()
        playback_tail_task = None

        task_was_running = active_turn_task is not None and not active_turn_task.done()
        if task_was_running:
            active_turn_task.cancel()
            try:
                await active_turn_task
            except (asyncio.CancelledError, Exception):
                pass
        elif was_still_playing and last_completed_turn_id == interrupted_id and history and history[-1]["role"] == "assistant":
            heard = " ".join(last_completed_spoken_clauses).strip() or history[-1]["content"].rstrip()
            if not heard.endswith("[interrupted by user]"):
                updated = f"{heard} [interrupted by user]"
                history[-1]["content"] = updated
                asyncio.create_task(
                    responder.log_duplex_event(chat_id, username, "update_interrupted", assistant_text=updated)
                )
                await send_json(
                    {"type": "assistant_done", "turn_id": interrupted_id, "text": heard, "interrupted": True}
                )
        active_turn_task = None

        if hud_bridge:
            if reason in ("muted", "voice_mute", "desk_done"):
                hud_bridge.emit_idle_now()
            else:
                hud_bridge.emit_barge_in()

        print(f"[VoiceWS] Barge-in / interrupt on turn #{interrupted_id} (reason={reason})", flush=True)
        await send_json({"type": "clear_audio", "turn_id": interrupted_id, "reason": reason})
        if reason in ("muted", "voice_mute", "desk_done") and is_desk:
            await send_json({"type": "state", "state": "desk_standby", "reason": reason})
        else:
            await send_json({"type": "state", "state": "interrupted", "reason": reason})

    async def abort_for_desk_mute():
        cancel_interject_probe()
        vad_session.reset_utterance()
        if is_assistant_busy() or (active_turn_task is not None and not active_turn_task.done()):
            await cancel_active_turn("muted")
        else:
            await send_json({"type": "clear_audio", "turn_id": turn_id, "reason": "muted"})
            if is_desk:
                await send_json({"type": "state", "state": "desk_standby", "reason": "muted"})

    if is_desk:
        desk_mgr.set_abort_fn(ws, abort_for_desk_mute)

    async def schedule_listening_after_playback(my_turn_id: int):
        nonlocal playback_end_mono, client_playing, played_out_mono
        try:
            rem = playback_end_mono - time.monotonic()
            if rem > 0:
                await asyncio.sleep(rem + 0.85)
            if turn_id == my_turn_id and not vad_session.in_speech and not client_playing:
                playback_end_mono = 0.0
                await send_json({"type": "state", "state": "listening"})
        except asyncio.CancelledError:
            pass

    async def spot_voice_mute(burst_audio):
        """Fast STT on a short burst heard while Jarvis was talking; mutes the desk mic if it was "mute"."""
        try:
            text, ms = await stt_engine.transcribe(burst_audio, fast_partial=True)
            if not text:
                return
            if not is_voice_mute_command(text):
                print(f"[VoiceWS] Mute spotter heard {text!r} ({ms}ms) - not a mute command", flush=True)
                return
            if re.search(r"\bmute\b", last_assistant_spoken_text or "", re.I) and is_likely_speaker_echo(
                text, last_assistant_spoken_text
            ):
                print(f"[VoiceWS] Mute spotter ignored Jarvis self-echo {text!r}", flush=True)
                return
            if desk_mgr.muted:
                return
            print(f"[VoiceWS] Voice mute (while Jarvis speaking): {text!r} ({ms}ms) -> muting desk mic", flush=True)
            cancel_interject_probe()
            vad_session.reset_utterance()
            await cancel_active_turn("voice_mute")
            await send_json({"type": "transcript", "role": "user", "turn_id": turn_id, "text": text, "stt_ms": ms})
            if hud_bridge:
                hud_bridge.emit_state("idle")
            await desk_mgr.set_muted(True)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[VoiceWS] Mute spotter error: {e}", flush=True)

    async def maybe_update_interject_rule(user_text: str):
        nonlocal proactive_interrupt, interject_rule
        if _DISABLE_INTERJECT_RE.search(user_text):
            proactive_interrupt = False
            interject_rule = ""
            await send_json({"type": "interject_mode", "enabled": False, "rule": ""})
            print("[VoiceWS] Proactive interjection disabled by voice command", flush=True)
        elif _ENABLE_INTERJECT_RE.search(user_text):
            proactive_interrupt = True
            interject_rule = user_text
            await send_json({"type": "interject_mode", "enabled": True, "rule": interject_rule})
            print(f"[VoiceWS] Proactive interjection rule updated: {interject_rule!r}", flush=True)

    async def run_proactive_interjection(partial_user_text: str, stt_ms: int, interjection: str):
        """Executes when Jarvis proactively cuts the user off mid-sentence."""
        nonlocal turn_id, playback_tail_task, playback_end_mono, last_completed_turn_id, last_completed_spoken_clauses
        turn_id += 1
        my_turn = turn_id
        t_start = time.perf_counter()
        spoken_clauses: List[str] = []
        hud_tracker = (
            TurnHUDEnvelopeTracker(hud_bridge, sample_rate=config.OUT_SAMPLE_RATE)
            if hud_bridge and hud_bridge.enabled
            else None
        )
        if hud_tracker:
            hud_tracker.set_text(interjection)

        cut_user = f"{partial_user_text.strip()} — [interrupted by Jarvis]"
        await send_json({"type": "partial_transcript", "text": ""})
        await send_json(
            {"type": "transcript", "role": "user", "turn_id": my_turn, "text": cut_user, "stt_ms": stt_ms, "cut_off": True}
        )

        history.append({"role": "user", "content": cut_user})
        history.append({"role": "assistant", "content": interjection})
        asyncio.create_task(
            responder.log_duplex_event(
                chat_id=chat_id,
                username=username,
                mode="interjection",
                user_text=cut_user,
                assistant_text=interjection,
            )
        )

        async def on_token(_tok: str, full_so_far: str):
            if my_turn != turn_id:
                return
            await send_json(
                {"type": "assistant_token", "turn_id": my_turn, "token": _tok, "text": full_so_far, "interjected": True}
            )

        def on_clause(c: str):
            spoken_clauses.append(c)

        async def on_first_audio(tts_ms: int):
            if my_turn != turn_id:
                return
            e2e = int((time.perf_counter() - t_start) * 1000)
            await send_json({"type": "state", "state": "speaking", "turn_id": my_turn, "interjected": True})
            await send_json(
                {
                    "type": "latency",
                    "turn_id": my_turn,
                    "stt_ms": stt_ms,
                    "llm_ttft_ms": 0,
                    "tts_first_audio_ms": tts_ms,
                    "e2e_first_audio_ms": e2e,
                    "source": "proactive_interject",
                }
            )
            print(
                f"[VoiceWS] PROACTIVE INTERJECT #{my_turn} | CutOff={partial_user_text!r} -> Jarvis={interjection!r} (TTS={tts_ms}ms)",
                flush=True,
            )

        async def on_audio_chunk(pcm_bytes: bytes):
            nonlocal playback_end_mono, client_playing, played_out_mono
            if my_turn != turn_id:
                return
            dur_s = len(pcm_bytes) / float(config.OUT_SAMPLE_RATE * 2)
            client_playing = True
            played_out_mono = 0.0
            playback_end_mono = max(playback_end_mono, time.monotonic()) + dur_s
            if hud_tracker:
                hud_tracker.add_pcm_chunk(pcm_bytes, text=interjection)
            await send_pcm(pcm_bytes)

        try:
            await responder.speak_direct_text(
                text=interjection,
                tts_voice=tts_voice,
                tts_speed=tts_speed,
                on_token=on_token,
                on_clause_started=on_clause,
                on_first_audio=on_first_audio,
                on_audio_chunk=on_audio_chunk,
            )
            if my_turn == turn_id:
                if hud_tracker:
                    hud_tracker.flush(interjection)
                last_completed_turn_id = my_turn
                last_completed_spoken_clauses = list(spoken_clauses)
                await send_json(
                    {
                        "type": "assistant_done",
                        "turn_id": my_turn,
                        "text": interjection,
                        "interrupted": False,
                        "interjected": True,
                    }
                )
                playback_tail_task = asyncio.create_task(schedule_listening_after_playback(my_turn))
        except asyncio.CancelledError:
            await send_json({"type": "assistant_done", "turn_id": my_turn, "text": interjection, "interrupted": True})
            raise

    async def say_unasked(item: Dict[str, str]):
        """Speaks one of to_say as a turn of its own. The server has already saved it, so it isn't logged or kept from here."""
        nonlocal turn_id, playback_tail_task, last_assistant_spoken_text, last_assistant_spoken_mono, last_private, said_id
        turn_id += 1
        my_turn = turn_id
        text = item["text"]
        said_id = ""

        async def on_token(_tok: str, full_so_far: str):
            if my_turn == turn_id:
                await send_json({"type": "assistant_token", "turn_id": my_turn, "token": _tok, "text": full_so_far})

        def on_clause(c: str):
            nonlocal last_assistant_spoken_text, last_assistant_spoken_mono, last_private
            last_assistant_spoken_text, last_assistant_spoken_mono, last_private = text, time.monotonic(), True

        async def on_first_audio(_tts_ms: int):
            if my_turn == turn_id:
                await send_json({"type": "state", "state": "speaking", "turn_id": my_turn})

        async def on_audio_chunk(pcm_bytes: bytes):
            nonlocal playback_end_mono, client_playing, played_out_mono
            if my_turn != turn_id:
                return
            client_playing, played_out_mono = True, 0.0
            playback_end_mono = max(playback_end_mono, time.monotonic()) + len(pcm_bytes) / float(config.OUT_SAMPLE_RATE * 2)
            await send_pcm(pcm_bytes)

        try:
            await responder.speak_direct_text(text=text, tts_voice=tts_voice, tts_speed=tts_speed, on_token=on_token, on_clause_started=on_clause,
                                              on_first_audio=on_first_audio, on_audio_chunk=on_audio_chunk)
            if my_turn == turn_id:
                last_assistant_spoken_mono = time.monotonic()
                said_id = item["id"]
                await send_json({"type": "assistant_done", "turn_id": my_turn, "text": text, "interrupted": False})
                playback_tail_task = asyncio.create_task(schedule_listening_after_playback(my_turn))
        except asyncio.CancelledError:
            await send_json({"type": "assistant_done", "turn_id": my_turn, "text": text, "interrupted": True})
            raise
        except Exception as e:
            print(f"[VoiceWS] Couldn't say it: {type(e).__name__}", flush=True)
            await send_json({"type": "assistant_done", "turn_id": my_turn, "text": text, "interrupted": False})

    async def say_when_quiet():
        """Waits until neither side has talked for a moment."""
        nonlocal active_turn_task
        quiet = 0
        while to_say:
            await asyncio.sleep(0.2)
            quiet = 0 if vad_session.in_speech or is_assistant_busy() else quiet + 1
            if quiet >= 4 and to_say:
                quiet = 0
                active_turn_task = asyncio.create_task(say_unasked(to_say.pop(0)))

    async def probe_mid_speech_interjection(snapshot_audio):
        """Runs in background while user is still talking; cuts in if factual error / rule hit."""
        nonlocal last_checked_words, active_turn_task
        try:
            partial_text, part_ms = await stt_engine.transcribe(snapshot_audio, fast_partial=True)
            if not vad_session.in_speech or not partial_text:
                return
            await send_json({"type": "partial_transcript", "text": partial_text})

            wc = len(partial_text.split())
            if wc < 5 or wc < last_checked_words + 3:
                return
            last_checked_words = wc

            interjection = await responder.evaluate_proactive_interjection(
                partial_text=partial_text,
                interject_rule=interject_rule,
                recent_history=history,
            )
            if interjection and vad_session.in_speech and not is_assistant_busy():
                vad_session.set_interject_grace(config.INTERJECT_GRACE_S)
                last_checked_words = 0
                active_turn_task = asyncio.create_task(
                    run_proactive_interjection(partial_text, part_ms, interjection)
                )
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[VoiceWS] Mid-speech probe error: {e}", flush=True)

    async def process_utterance(audio_f32, direct_text: Optional[str] = None):
        nonlocal turn_id, active_turn_task, playback_tail_task, playback_end_mono, chat_id
        nonlocal last_completed_turn_id, last_completed_spoken_clauses, last_assistant_spoken_text, last_assistant_spoken_mono, last_private, said_id
        cancel_interject_probe()
        turn_id += 1
        my_turn = turn_id
        t_turn_start = time.perf_counter()

        user_text = ""
        partial_llm_text = ""
        spoken_clauses: List[str] = []
        turn_source = "jarvis_brain"
        private = False      # something done on the phone: its words are never logged, kept or sent to the database from here
        hud_tracker = (
            TurnHUDEnvelopeTracker(hud_bridge, sample_rate=config.OUT_SAMPLE_RATE)
            if hud_bridge and hud_bridge.enabled
            else None
        )

        try:
            await send_json({"type": "partial_transcript", "text": ""})
            await send_json({"type": "state", "state": "thinking", "turn_id": my_turn})
            if hud_bridge:
                hud_bridge.emit_state("thinking")

            if direct_text is not None:
                user_text = direct_text.strip()
                stt_ms = 0
            else:
                user_text, stt_ms = await stt_engine.transcribe(audio_f32)

            if my_turn != turn_id:
                return

            if not user_text:
                await send_json({"type": "state", "state": "listening"})
                if hud_bridge:
                    hud_bridge.emit_state("listening" if (is_desk and desk_mgr.session_active) else "idle")
                return

            # Typed words are never an echo (browser speech is checked before it gets here). Nor is an answer to a question
            # that began after the question had been played: "Which one, A or B?" is answered with words Jarvis just said.
            # The same goes for "Say allow or refuse", asked for a task on a PC.
            answers = bool(
                direct_text is None and played_out_mono and (said_id or (last_assistant_spoken_text or "").rstrip().endswith("?"))
                and time.monotonic() - stt_ms / 1000.0 - len(audio_f32) / float(config.IN_SAMPLE_RATE) > played_out_mono
            )
            if direct_text is None and not answers and (
                client_playing or (time.monotonic() - last_assistant_spoken_mono) < 5.0
            ) and is_likely_speaker_echo(user_text, last_assistant_spoken_text):
                print("[VoiceWS] Dropped speaker self-echo" + ("" if last_private else f": {user_text!r} (matched Jarvis={last_assistant_spoken_text[:80]!r})"), flush=True)
                await send_json({"type": "state", "state": "speaking" if client_playing else "listening"})
                return

            if is_desk and not desk_mgr.muted and is_voice_mute_command(user_text):
                # Voice "mute": works whether or not Jarvis is mid-reply (speech_end/text_input already
                # cancelled any playing turn). Skip the LLM and fully mute the desk mic (wake word off).
                print(f"[VoiceWS] Voice mute command: {user_text!r} -> muting desk mic", flush=True)
                await send_json(
                    {"type": "transcript", "role": "user", "turn_id": my_turn, "text": user_text, "stt_ms": stt_ms}
                )
                await send_json({"type": "clear_audio", "turn_id": my_turn, "reason": "voice_mute"})
                if hud_bridge:
                    hud_bridge.emit_state("idle")
                await desk_mgr.set_muted(True)
                return

            after, said_id = (said_id if answers else ""), ""      # only the very next turn counts, and only if it began after the question

            await maybe_update_interject_rule(user_text)
            await send_json(
                {"type": "transcript", "role": "user", "turn_id": my_turn, "text": user_text, "stt_ms": stt_ms}
            )

            fallback_messages: List[Dict[str, str]] = [{"role": "system", "content": config.SYSTEM_PROMPT}]
            fallback_messages.extend(history[-(config.MAX_HISTORY_TURNS * 2) :])
            fallback_messages.append({"role": "user", "content": user_text})

            t_llm_start = time.perf_counter()
            metrics = {
                "stt_ms": stt_ms,
                "llm_ttft_ms": 0,
                "tts_first_audio_ms": 0,
                "e2e_first_audio_ms": 0,
            }

            def on_chat_id(cid: str):
                nonlocal chat_id
                chat_id = cid

            def on_source(src: str):
                nonlocal turn_source
                turn_source = src

            def on_private():
                nonlocal private, last_private, hud_tracker
                private = last_private = True
                hud_tracker = None

            async def on_cards(cards: list):
                if my_turn == turn_id:
                    await send_json({"type": "cards", "turn_id": my_turn, "cards": cards})

            async def on_desk_task(task_id: str):
                if my_turn == turn_id:
                    await send_json({"type": "desk_task", "turn_id": my_turn, "task_id": task_id})

            last_private = False

            async def on_llm_first_token(_rel_ms: int):
                if my_turn != turn_id:
                    return
                metrics["llm_ttft_ms"] = int((time.perf_counter() - t_llm_start) * 1000)

            async def on_token(tok: str, full_so_far: str):
                nonlocal partial_llm_text
                partial_llm_text = full_so_far
                if my_turn != turn_id:
                    return
                if hud_tracker:
                    hud_tracker.set_text(full_so_far)
                await send_json(
                    {"type": "assistant_token", "turn_id": my_turn, "token": tok, "text": full_so_far}
                )

            def on_clause_started(clause: str):
                nonlocal last_assistant_spoken_text, last_assistant_spoken_mono
                spoken_clauses.append(clause)
                last_assistant_spoken_text = " ".join(spoken_clauses)
                last_assistant_spoken_mono = time.monotonic()
                if hud_tracker:
                    hud_tracker.set_text(" ".join(spoken_clauses))

            async def on_first_audio(tts_ms: int):
                if my_turn != turn_id:
                    return
                metrics["tts_first_audio_ms"] = tts_ms
                metrics["e2e_first_audio_ms"] = int((time.perf_counter() - t_turn_start) * 1000)
                await send_json({"type": "state", "state": "speaking", "turn_id": my_turn})
                await send_json({"type": "latency", "turn_id": my_turn, "source": turn_source, **metrics})
                print(
                    f"[VoiceWS] Turn #{my_turn} ({turn_source}) | User={'(for the phone)' if private else repr(user_text)} | "
                    f"STT={metrics['stt_ms']}ms | LLM_TTFT={metrics['llm_ttft_ms']}ms | "
                    f"TTS_1st={metrics['tts_first_audio_ms']}ms | E2E_1stAudio={metrics['e2e_first_audio_ms']}ms",
                    flush=True,
                )

            async def on_audio_chunk(pcm_bytes: bytes):
                nonlocal playback_end_mono, client_playing, played_out_mono
                if my_turn != turn_id:
                    return
                dur_s = len(pcm_bytes) / float(config.OUT_SAMPLE_RATE * 2)
                client_playing = True
                played_out_mono = 0.0
                playback_end_mono = max(playback_end_mono, time.monotonic()) + dur_s
                if hud_tracker:
                    hud_tracker.add_pcm_chunk(pcm_bytes, text=partial_llm_text or " ".join(spoken_clauses))
                await send_pcm(pcm_bytes)

            reply_text = await responder.run_turn(
                user_text=user_text,
                username=username,
                chat_id=chat_id,
                page=page,
                spoken=direct_text is None,
                on_cards=on_cards,
                on_private=on_private,
                on_desk_task=on_desk_task,
                after=after,
                fallback_messages=fallback_messages,
                tts_voice=tts_voice,
                tts_speed=tts_speed,
                on_chat_id=on_chat_id,
                on_source=on_source,
                on_llm_first_token=on_llm_first_token,
                on_token=on_token,
                on_clause_started=on_clause_started,
                on_first_audio=on_first_audio,
                on_audio_chunk=on_audio_chunk,
                t_turn_start=t_turn_start,
            )

            if my_turn != turn_id:
                if user_text and not private:
                    heard = " ".join(spoken_clauses).strip() or partial_llm_text[:200].strip()
                    saved_reply = f"{heard} [interrupted by user]" if heard else "[interrupted by user]"
                    history.append({"role": "user", "content": user_text})
                    history.append({"role": "assistant", "content": saved_reply})
                    asyncio.create_task(
                        responder.log_duplex_event(chat_id, username, "update_interrupted", assistant_text=saved_reply)
                    )
                return

            if reply_text:
                last_assistant_spoken_text = reply_text
                last_assistant_spoken_mono = time.monotonic()
                if hud_tracker:
                    hud_tracker.flush(reply_text)
                if not private:
                    history.append({"role": "user", "content": user_text})
                    history.append({"role": "assistant", "content": reply_text})
                    last_completed_turn_id = my_turn
                    last_completed_spoken_clauses = list(spoken_clauses)

            await send_json(
                {"type": "assistant_done", "turn_id": my_turn, "text": reply_text, "interrupted": False}
            )
            playback_tail_task = asyncio.create_task(schedule_listening_after_playback(my_turn))

        except asyncio.CancelledError:
            if user_text and not private:
                heard = " ".join(spoken_clauses).strip() or partial_llm_text[:200].strip()
                saved_reply = f"{heard} [interrupted by user]" if heard else "[interrupted by user]"
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": saved_reply})
                asyncio.create_task(
                    responder.log_duplex_event(chat_id, username, "update_interrupted", assistant_text=saved_reply)
                )
                print(f"[VoiceWS] Saved interrupted turn #{my_turn} to history (user={user_text!r})", flush=True)
            ui_partial = " ".join(spoken_clauses).strip() or partial_llm_text.strip()
            await send_json({"type": "assistant_done", "turn_id": my_turn, "text": ui_partial, "interrupted": True})
            raise
        except Exception as e:
            print(f"[VoiceWS] Error in turn #{my_turn}: {e}", flush=True)
            if hud_bridge:
                hud_bridge.emit_state("idle")
            await send_json({"type": "error", "stage": "pipeline", "message": str(e)})
            await send_json({"type": "state", "state": "listening"})

    await send_json(
        {
            "type": "hello",
            "in_rate": config.IN_SAMPLE_RATE,
            "out_rate": config.OUT_SAMPLE_RATE,
            "vad_frame_samples": config.VAD_FRAME_SAMPLES,
            "stt_model": config.STT_MODEL,
            "llm_model": config.OLLAMA_MODEL,
            "tts_voice": tts_voice,
            "tts_speed": tts_speed,
            "vad_threshold": vad_session.start_threshold,
            "barge_in_threshold": vad_session.barge_in_threshold,
            "silence_ms": vad_session.silence_ms,
            "proactive_interrupt": proactive_interrupt,
            "jarvis_brain_enabled": config.USE_JARVIS_BRAIN,
            "desk_mode": is_desk,
        }
    )
    await send_json({"type": "state", "state": "desk_standby" if is_desk else "listening"})
    if is_desk:
        await send_json({"type": "desk_mute", "muted": desk_mgr.muted})

    vad_telemetry_counter = 0
    mute_spot_task: Optional[asyncio.Task] = None

    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break

            if msg.get("bytes") is not None:
                events = vad_session.feed_pcm16(msg["bytes"], assistant_busy=is_assistant_busy())
                for ev in events:
                    if ev.kind == "meter":
                        await send_json(
                            {
                                "type": "vad",
                                "prob": round(ev.prob, 3),
                                "rms": round(ev.rms, 4),
                                "speaking": vad_session.in_speech,
                            }
                        )
                    elif ev.kind == "busy_burst":
                        if (
                            is_desk
                            and ev.audio is not None
                            and not desk_mgr.muted
                            and (mute_spot_task is None or mute_spot_task.done())
                        ):
                            mute_spot_task = asyncio.create_task(spot_voice_mute(ev.audio))
                    elif ev.kind == "barge_in":
                        cancel_interject_probe()
                        await cancel_active_turn("vad_barge_in")
                    elif ev.kind == "speech_start":
                        cancel_interject_probe()
                        if hud_bridge:
                            hud_bridge.emit_state("listening")
                        await send_json({"type": "state", "state": "user_speaking"})
                        await send_json(
                            {"type": "vad", "prob": round(ev.prob, 3), "rms": round(ev.rms, 4), "speaking": True}
                        )
                    elif ev.kind == "speech_progress":
                        if (
                            proactive_interrupt
                            and ev.audio is not None
                            and not is_assistant_busy()
                            and (interject_check_task is None or interject_check_task.done())
                        ):
                            interject_check_task = asyncio.create_task(
                                probe_mid_speech_interjection(ev.audio)
                            )
                    elif ev.kind == "speech_end":
                        cancel_interject_probe()
                        await send_json({"type": "partial_transcript", "text": ""})
                        await send_json(
                            {"type": "vad", "prob": round(ev.prob, 3), "rms": round(ev.rms, 4), "speaking": False}
                        )
                        if ev.audio is not None:
                            if is_assistant_busy():
                                await cancel_active_turn("new_utterance")
                            active_turn_task = asyncio.create_task(process_utterance(ev.audio))
                        else:
                            if not is_assistant_busy():
                                await send_json({"type": "state", "state": "listening"})

            elif msg.get("text") is not None:
                try:
                    ctrl = json.loads(msg["text"])
                except Exception:
                    continue
                ctype = ctrl.get("type")

                if ctype == "barge_in":
                    cancel_interject_probe()
                    vad_session.reset_utterance()
                    await cancel_active_turn("manual")
                    await send_json({"type": "state", "state": "listening"})
                elif ctype == "playback_done":
                    client_playing = False
                    played_out_mono = time.monotonic()
                    if active_turn_task is None or active_turn_task.done():
                        playback_end_mono = 0.0
                        if not vad_session.in_speech:
                            # 450ms room-reverb cooldown so speaker tail never triggers a phantom turn
                            vad_session.set_interject_grace(config.POST_PLAYBACK_COOLDOWN_S)
                            vad_session.reset_utterance()
                            if hud_bridge:
                                active_desk_follow = bool((viewer_hub.ui or {}).get("deskSessionActive")) or desk_mgr.session_active
                                hud_bridge.emit_state("listening" if (not is_desk or active_desk_follow) else "idle")
                            await send_json({"type": "state", "state": "listening"})
                elif ctype == "desk_done":
                    cancel_interject_probe()
                    vad_session.reset_utterance()
                    if is_assistant_busy():
                        await cancel_active_turn("desk_done")
                    desk_mgr.notify_done(ws, reason=str(ctrl.get("reason") or "done"))
                    if hud_bridge:
                        hud_bridge.emit_state("idle")
                    await send_json({"type": "state", "state": "desk_standby"})
                elif ctype == "text_input":
                    txt = (ctrl.get("text") or "").strip()
                    if txt:
                        if ctrl.get("from_sr") and (
                            client_playing or is_assistant_busy() or (time.monotonic() - last_assistant_spoken_mono) < 5.0
                        ) and is_likely_speaker_echo(txt, last_assistant_spoken_text):
                            print(f"[VoiceWS] Dropped Browser-SR speaker self-echo: {txt!r}", flush=True)
                            continue
                        if is_assistant_busy():
                            await cancel_active_turn("text_input")
                        active_turn_task = asyncio.create_task(process_utterance(None, direct_text=txt))
                elif ctype == "reset_history":
                    history.clear()
                    interject_rule = ""
                    await send_json({"type": "history_cleared"})
                elif ctype == "config":
                    vad_session.update_config(ctrl)
                    if "tts_speed" in ctrl:
                        tts_speed = max(0.7, min(1.8, float(ctrl["tts_speed"])))
                    if "proactive_interrupt" in ctrl:
                        proactive_interrupt = bool(ctrl["proactive_interrupt"])
                    if "interject_rule" in ctrl and isinstance(ctrl["interject_rule"], str):
                        interject_rule = ctrl["interject_rule"].strip()
                    await send_json(
                        {
                            "type": "config_ack",
                            "vad_threshold": vad_session.start_threshold,
                            "barge_in_threshold": vad_session.barge_in_threshold,
                            "silence_ms": vad_session.silence_ms,
                            "tts_speed": tts_speed,
                            "proactive_interrupt": proactive_interrupt,
                            "interject_rule": interject_rule,
                        }
                    )
                elif ctype == "ping":
                    await send_json({"type": "pong", "t": ctrl.get("t")})
                elif ctype == "say":                   # from the Jarvis server only: its proxy doesn't let a page send these
                    if isinstance(ctrl.get("text"), str) and ctrl["text"].strip():
                        to_say.append({"id": str(ctrl.get("id") or ""), "text": ctrl["text"].strip()[:700]})
                        del to_say[:-3]
                        if say_task is None or say_task.done():
                            say_task = asyncio.create_task(say_when_quiet())
                elif ctype == "unsay":                 # answered with a button before Jarvis got to say it
                    to_say[:] = [x for x in to_say if x["id"] != ctrl.get("id")]
                elif ctype == "ui_sync":
                    if is_desk and desk_mgr.ws is ws and isinstance(ctrl.get("ui"), dict):
                        prev_active = bool((viewer_hub.ui or {}).get("deskSessionActive") or (viewer_hub.ui or {}).get("micActive"))
                        viewer_hub.set_ui(ctrl["ui"])
                        now_active = bool(ctrl["ui"].get("deskSessionActive") or ctrl["ui"].get("micActive"))
                        desk_mgr.session_active = now_active
                        if hud_bridge and now_active != prev_active and not is_assistant_busy():
                            hud_bridge.emit_state("listening" if (now_active and not desk_mgr.muted) else "idle")
                elif ctype == "desk_log":
                    if is_desk and desk_mgr.ws is ws and ctrl.get("line"):
                        viewer_hub.add_log(ctrl["line"])

    except WebSocketDisconnect:
        pass
    finally:
        if is_desk:
            desk_mgr.unregister(ws)
        cancel_interject_probe()
        if say_task and not say_task.done():
            say_task.cancel()
        if playback_tail_task and not playback_tail_task.done():
            playback_tail_task.cancel()
        if active_turn_task and not active_turn_task.done():
            active_turn_task.cancel()
        if mute_spot_task and not mute_spot_task.done():
            mute_spot_task.cancel()
        if hud_bridge and not desk_mgr.session_active:
            hud_bridge.emit_state("idle")
        print(f"[VoiceWS] Client disconnected ({client_host}, desk={is_desk})", flush=True)


@app.websocket("/ws/remote")
async def ws_remote(ws: WebSocket):
    """Remote viewer/controller of the primary desk session. No audio in either direction."""
    await ws.accept()
    client_host = ws.client.host if ws.client else "unknown"
    q = viewer_hub.add(ws)
    print(f"[VoiceWS] Remote viewer connected from {client_host} (viewers={viewer_hub.count})", flush=True)

    async def pump():
        try:
            while True:
                txt = await q.get()
                await ws.send_text(txt)
        except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
            pass
        except Exception:
            pass

    pump_task = asyncio.create_task(pump())
    try:
        q.put_nowait(json.dumps(viewer_hub.hello_for_viewer()))
    except asyncio.QueueFull:
        pass

    def reply(payload: dict) -> None:
        try:
            q.put_nowait(json.dumps(payload))
        except asyncio.QueueFull:
            pass

    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("text") is None:
                continue
            try:
                ctrl = json.loads(msg["text"])
            except Exception:
                continue
            ctype = ctrl.get("type")
            if ctype == "ping":
                reply({"type": "pong", "t": ctrl.get("t")})
            elif ctype == "remote_cmd":
                err = await _relay_remote_cmd(ctrl, client_host)
                if err:
                    reply({"type": "error", "stage": "remote", "message": err})
    except WebSocketDisconnect:
        pass
    finally:
        viewer_hub.remove(ws)
        pump_task.cancel()
        print(f"[VoiceWS] Remote viewer disconnected ({client_host}, viewers={viewer_hub.count})", flush=True)


if __name__ == "__main__":
    import uvicorn
    if not config.TOKEN:
        sys.exit("JARVIS_VOICE_TOKEN is not set. Run setup.py, or put the same long random text in .env here and where the Jarvis server runs.")
    uvicorn.run(app, host=config.HTTP_HOST, port=config.HTTP_PORT, ws_ping_interval=20, ws_ping_timeout=20)
