"""
Milestone 5:
1. Streams turns through Jarvis Server (/api/voice/duplex_turn) so Home Assistant, Brain Wiki recall,
   Nextcloud, Immich, Sitrep, and jarvis.db all work at streaming speed (with local Ollama fallback).
2. Evaluates live mid-speech transcripts for 2-way proactive Jarvis interjections.
3. Streams raw 24 kHz 16-bit PCM from Kokoro TTS with instant barge-in cancellation.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import AsyncIterator, Awaitable, Callable, Dict, List, Optional
import httpx

import config

_MD_CLEAN_RE = re.compile(r"[*_`#~]+")
_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_FIRST_SENT_RE = re.compile(r"([.?!:;]\s+|\n+)")
_FIRST_CLAUSE_RE = re.compile(r"(,\s+|—\s+|\s+-\s+)")
_FIRST_PHRASE_BREAK_RE = re.compile(r"\s+(?=that\s+|which\s+|because\s+|while\s+|where\s+|and\s+|to\s+|by\s+)", re.I)
_NEXT_SENT_RE = re.compile(r"([.?!]\s+|\n+)")
_NEXT_CLAUSE_RE = re.compile(r"([,:;—]\s+)")

_INTERJECT_SCHEMA = {
    "type": "object",
    "properties": {
        "interrupt": {"type": "boolean"},
        "reply": {"type": "string"},
    },
    "required": ["interrupt", "reply"],
}


def clean_for_tts(text: str) -> str:
    no_code = _CODE_BLOCK_RE.sub(" I have put the code on screen. ", text or "")
    cleaned = _MD_CLEAN_RE.sub("", no_code)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not re.search(r"[A-Za-z0-9]", cleaned):
        return ""
    return cleaned


class ClauseSplitter:
    def __init__(self):
        self.buf = ""
        self.first_emitted = False

    def push(self, token: str) -> List[str]:
        self.buf += token
        out: List[str] = []
        while True:
            chunk = self._try_pop()
            if not chunk:
                break
            cleaned = clean_for_tts(chunk)
            if cleaned:
                out.append(cleaned)
                self.first_emitted = True
        return out

    def _try_pop(self) -> Optional[str]:
        s = self.buf
        if not s.strip():
            return None

        if not self.first_emitted:
            m = _FIRST_SENT_RE.search(s)
            if m and len(s[: m.end()].split()) >= 2:
                head = s[: m.end()]
                self.buf = s[m.end() :]
                return head
            mc = _FIRST_CLAUSE_RE.search(s)
            if mc and len(s[: mc.end()].split()) >= 4:
                head = s[: mc.end()]
                self.buf = s[mc.end() :]
                return head
            words = s.split()
            if len(words) >= 10:
                prefix_min = " ".join(words[:6])
                mb = _FIRST_PHRASE_BREAK_RE.search(s, len(prefix_min))
                if mb:
                    head = s[: mb.start()]
                    self.buf = s[mb.end() :]
                    return head
        else:
            m = _NEXT_SENT_RE.search(s)
            if m and len(s[: m.end()].split()) >= 4:
                head = s[: m.end()]
                self.buf = s[m.end() :]
                return head
            mc = _NEXT_CLAUSE_RE.search(s)
            if mc and len(s[: mc.end()].split()) >= 18:
                head = s[: mc.end()]
                self.buf = s[mc.end() :]
                return head
        return None

    def flush(self) -> Optional[str]:
        rem = clean_for_tts(self.buf)
        self.buf = ""
        return rem if rem else None


class StreamingVoiceResponder:
    def __init__(self):
        self.jarvis = {"X-Voice-Token": config.TOKEN}            # only ever sent to the Jarvis server
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=3.5, read=55.0, write=10.0, pool=5.0),
            limits=httpx.Limits(max_keepalive_connections=12, max_connections=24),
        )

    async def close(self):
        await self.client.aclose()

    async def warmup_llm(self):
        try:
            await self.client.post(
                f"{config.OLLAMA_URL}/api/chat",
                json={
                    "model": config.OLLAMA_MODEL,
                    "messages": [{"role": "user", "content": "hi"}],
                    "stream": False,
                    "keep_alive": config.OLLAMA_KEEP_ALIVE,
                    "options": {"num_predict": 1, "num_ctx": config.OLLAMA_NUM_CTX},
                },
            )
        except Exception as e:
            print(f"[VoiceWS] Warning: Ollama warmup failed: {e}", flush=True)

    async def log_duplex_event(
        self,
        chat_id: str,
        username: str,
        mode: str,
        user_text: str = "",
        assistant_text: str = "",
    ):
        """Syncs proactive interjections or truncated interrupted answers back to jarvis.db."""
        if not config.USE_JARVIS_BRAIN or not config.JARVIS_SERVER_URL:
            return
        try:
            await self.client.post(
                f"{config.JARVIS_SERVER_URL}/api/voice/duplex_log",
                headers=self.jarvis,
                json={
                    "chat_id": chat_id,
                    "username": username,
                    "mode": mode,  # "interjection" | "update_interrupted"
                    "user_text": user_text,
                    "assistant_text": assistant_text,
                },
                timeout=3.0,
            )
        except Exception:
            pass

    async def evaluate_proactive_interjection(
        self,
        partial_text: str,
        interject_rule: str,
        recent_history: List[Dict[str, str]],
    ) -> Optional[str]:
        words = (partial_text or "").strip().split()
        if len(words) < 6:
            return None

        custom = f" Additional user rule: {interject_rule.strip()}" if interject_rule.strip() else ""
        sys_msg = (
            f"You are {config.ASSISTANT} actively listening while the user is speaking. "
            "Check if the user words so far contain a COMPLETED, CLEAR FACTUAL ERROR (wrong capital city, wrong math, "
            "wrong historical or scientific fact) or trigger an explicit interruption rule."
            + custom + "\n"
            "Examples:\n"
            '- User so far: "I am planning a trip to Tokyo and wondering about hotels" -> {"interrupt": false, "reply": ""}\n'
            '- User so far: "Today I visited Paris and since London..." -> {"interrupt": false, "reply": ""}\n'
            '- User so far: "Since the sun revolves around the Earth every day we see" -> {"interrupt": true, "reply": "Hold on — the Earth actually revolves around the sun, not the other way around."}\n'
            '- User so far: "Because five times five equals thirty we can see" -> {"interrupt": true, "reply": "Wait a second — five times five is twenty-five, not thirty."}\n'
            "Never interrupt an unfinished phrase before the false claim is completed. Keep reply to one short spoken sentence."
        )
        try:
            r = await self.client.post(
                f"{config.OLLAMA_URL}/api/chat",
                json={
                    "model": config.OLLAMA_MODEL,
                    "messages": [
                        {"role": "system", "content": sys_msg},
                        {"role": "user", "content": f'User so far: "{partial_text}"'},
                    ],
                    "stream": False,
                    "format": _INTERJECT_SCHEMA,
                    "keep_alive": config.OLLAMA_KEEP_ALIVE,
                    "options": {"temperature": 0.0, "num_ctx": config.OLLAMA_NUM_CTX, "num_predict": 60},
                },
                timeout=3.0,
            )
            r.raise_for_status()
            content = ((r.json().get("message") or {}).get("content") or "").strip()
            parsed = json.loads(content)
            if parsed.get("interrupt") and (parsed.get("reply") or "").strip():
                return clean_for_tts(parsed["reply"])
        except Exception as e:
            print(f"[VoiceWS] Interject check skipped: {e}", flush=True)
        return None

    async def stream_kokoro_pcm(
        self, text: str, voice: str = config.KOKORO_VOICE, speed: float = config.KOKORO_SPEED
    ) -> AsyncIterator[bytes]:
        payload = {
            "model": "kokoro",
            "input": text,
            "voice": voice,
            "response_format": "pcm",
            "speed": speed,
            "stream": True,
        }
        carry = b""
        async with self.client.stream("POST", config.KOKORO_URL, json=payload) as resp:
            resp.raise_for_status()
            async for raw in resp.aiter_bytes(chunk_size=config.KOKORO_PCM_CHUNK_BYTES):
                if not raw:
                    continue
                buf = carry + raw
                if len(buf) % 2 == 1:
                    carry = buf[-1:]
                    buf = buf[:-1]
                else:
                    carry = b""
                if buf:
                    yield buf

    async def speak_direct_text(
        self,
        text: str,
        tts_voice: str,
        tts_speed: float,
        on_token: Callable[[str, str], Awaitable[None]],
        on_clause_started: Callable[[str], None],
        on_first_audio: Callable[[int], Awaitable[None]],
        on_audio_chunk: Callable[[bytes], Awaitable[None]],
    ) -> str:
        """Speaks an already-known sentence (e.g. proactive interjection) directly through Kokoro."""
        cleaned = clean_for_tts(text)
        if not cleaned:
            return ""
        await on_token(cleaned, cleaned)
        on_clause_started(cleaned)
        t0 = time.perf_counter()
        first = False
        async for pcm in self.stream_kokoro_pcm(cleaned, voice=tts_voice, speed=tts_speed):
            if not first:
                first = True
                await on_first_audio(int((time.perf_counter() - t0) * 1000))
            await on_audio_chunk(pcm)
        return cleaned

    async def run_turn(
        self,
        user_text: str,
        username: str,
        chat_id: str,
        fallback_messages: List[Dict[str, str]],
        tts_voice: str,
        tts_speed: float,
        on_chat_id: Callable[[str], None],
        on_source: Callable[[str], None],
        on_llm_first_token: Callable[[int], Awaitable[None]],
        on_token: Callable[[str, str], Awaitable[None]],
        on_clause_started: Callable[[str], None],
        on_first_audio: Callable[[int], Awaitable[None]],
        on_audio_chunk: Callable[[bytes], Awaitable[None]],
        t_turn_start: float,
        page: str = "",
        spoken: bool = False,
        on_cards: Optional[Callable[[list], Awaitable[None]]] = None,
        on_private: Optional[Callable[[], None]] = None,
        on_desk_task: Optional[Callable[[str], Awaitable[None]]] = None,
        after: str = "",
    ) -> str:
        """
        Primary path: streams NDJSON from Jarvis Server (/api/voice/duplex_turn) so HA, Brain recall,
        Nextcloud, Immich, and jarvis.db all execute natively.
        Fallback path: Ollama directly, when the Jarvis server can't be reached.
        """
        clause_queue: asyncio.Queue[Optional[str]] = asyncio.Queue()
        splitter = ClauseSplitter()
        full_text_parts: List[str] = []
        llm_ttft_recorded = False
        first_audio_recorded = False

        async def _emit_piece(piece: str):
            nonlocal llm_ttft_recorded
            if not piece:
                return
            if not llm_ttft_recorded:
                llm_ttft_recorded = True
                await on_llm_first_token(int((time.perf_counter() - t_turn_start) * 1000))
            full_text_parts.append(piece)
            await on_token(piece, "".join(full_text_parts))
            for clause in splitter.push(piece):
                await clause_queue.put(clause)

        async def llm_producer():
            used_jarvis = False
            if config.USE_JARVIS_BRAIN and config.JARVIS_SERVER_URL:
                try:
                    req_body = {
                        "text": user_text,
                        "username": username,
                        "chat_id": chat_id,
                        "llm_mode": "mac",
                        "page": page,
                        "spoken": spoken,      # said out loud, not typed: only a spoken yes may send a message
                        "after": after,        # the first thing said after something Jarvis said unasked, once it had been played: its id
                    }
                    async with self.client.stream(
                        "POST", f"{config.JARVIS_SERVER_URL}/api/voice/duplex_turn", json=req_body, headers=self.jarvis
                    ) as resp:
                        if resp.status_code == 200:
                            used_jarvis = True
                            async for line in resp.aiter_lines():
                                if not line:
                                    continue
                                ev = json.loads(line)
                                etype = ev.get("type")
                                if etype == "meta":
                                    if ev.get("private") and on_private:
                                        on_private()
                                    if ev.get("chat_id"):
                                        on_chat_id(ev["chat_id"])
                                    if ev.get("source"):
                                        on_source(ev["source"])
                                elif etype == "action":
                                    act_txt = (ev.get("text") or "").strip()
                                    if act_txt:
                                        on_source(ev.get("source") or "jarvis_action")
                                        await _emit_piece(act_txt + " ")
                                elif etype == "cards":
                                    if on_cards:
                                        await on_cards(ev.get("cards") or [])
                                elif etype == "desk_task":
                                    if on_desk_task and ev.get("task_id"):
                                        await on_desk_task(str(ev["task_id"]))
                                elif etype == "token":
                                    await _emit_piece(ev.get("token") or "")
                                elif etype == "error":
                                    raise RuntimeError(ev.get("message") or "duplex_turn error")
                                elif etype == "done":
                                    break
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    if full_text_parts:
                        # Already started streaming before drop -> finish cleanly
                        used_jarvis = True
                    else:
                        print(f"[VoiceWS] Jarvis Server bridge unavailable ({e}); falling back to local Ollama", flush=True)

            if not used_jarvis:
                on_source("local_ollama_fallback")
                payload = {
                    "model": config.OLLAMA_MODEL,
                    "messages": fallback_messages,
                    "stream": True,
                    "keep_alive": config.OLLAMA_KEEP_ALIVE,
                    "options": {"num_ctx": config.OLLAMA_NUM_CTX, "temperature": 0.4},
                }
                async with self.client.stream("POST", f"{config.OLLAMA_URL}/api/chat", json=payload) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        data = json.loads(line)
                        tok = (data.get("message") or {}).get("content") or ""
                        if tok:
                            await _emit_piece(tok)
                        if data.get("done"):
                            break

            tail = splitter.flush()
            if tail:
                await clause_queue.put(tail)
            await clause_queue.put(None)

        async def tts_consumer():
            nonlocal first_audio_recorded
            while True:
                clause = await clause_queue.get()
                if clause is None:
                    break
                on_clause_started(clause)
                t_tts0 = time.perf_counter()
                async for pcm_chunk in self.stream_kokoro_pcm(clause, voice=tts_voice, speed=tts_speed):
                    if not first_audio_recorded:
                        first_audio_recorded = True
                        await on_first_audio(int((time.perf_counter() - t_tts0) * 1000))
                    await on_audio_chunk(pcm_chunk)

        prod_task = asyncio.create_task(llm_producer())
        cons_task = asyncio.create_task(tts_consumer())
        try:
            await asyncio.gather(prod_task, cons_task)
        except asyncio.CancelledError:
            prod_task.cancel()
            cons_task.cancel()
            await asyncio.gather(prod_task, cons_task, return_exceptions=True)
            raise

        return "".join(full_text_parts).strip()
