"""The voice program with a pretend Jarvis and a pretend Kokoro. The speech detector is the real one; Whisper is a stand-in."""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEN = []


class Pretend(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        SEEN.append((self.path, self.headers.get("X-Voice-Token"), body))
        if self.path.endswith("/duplex_turn"):
            out = b"".join(json.dumps(e).encode() + b"\n" for e in ({"type": "meta", "chat_id": "c1"}, {"type": "token", "token": "The lamp is on. "}, {"type": "done", "text": "The lamp is on."}))
        elif self.path.endswith("/audio/speech"):
            out = b"\x10\x00" * 4800
        else:
            out = b"{}"
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Pretend)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    os.environ.update(JARVIS_ENV_FILE="/nonexistent", JARVIS_VOICE_TOKEN="voice-token-123", JARVIS_USERS="alice:x", VOICE_JARVIS_URL=url, VOICE_KOKORO_URL=url + "/v1/audio/speech", VOICE_OLLAMA_URL=url,
                      NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
    os.environ.pop("JARVIS_DEFAULT_USER", None)
    sys.path.insert(0, HERE)
    import server as voice

    class Whisper:
        def __init__(self, *a): pass
        def warmup(self): pass
        async def transcribe(self, audio, fast_partial=False): return "turn on the lamp", 1
    voice.LocalSTT = Whisper
    with TestClient(voice.app) as c:
        yield voice, c


def scope(client="192.168.1.9", **headers):
    return {"type": "websocket", "client": (client, 1), "headers": [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]}


@pytest.mark.parametrize("who,ok", [
    (scope(), False), (scope(x_voice_token="wrong"), False), (scope(x_voice_token="voice-token-123"), True),
    (scope("127.0.0.1", host="127.0.0.1:8770"), True), (scope("127.0.0.1", host="127.0.0.1:8770", origin="http://127.0.0.1:8770"), True),
    (scope("127.0.0.1", host="127.0.0.1:8770", origin="https://evil.example"), False),          # a web page in this computer's browser
    (scope("127.0.0.1", host="evil.example:8770", origin="http://evil.example:8770"), False),   # the same, with a name that points here
    (scope("127.0.0.1", host="127.0.0.1:8770", x_forwarded_for="8.8.8.8"), False), (scope("127.0.0.1"), False)])
def test_the_door(server, who, ok):
    assert server[0].Door.may(who) is ok


def test_nothing_without_the_token(server):
    _, c = server
    assert c.get("/health").json()["status"] == "ok"
    for path in ("/", "/api/desk/state", "/static/pcm-worklet.js"):
        assert c.get(path).status_code == 401
    assert c.post("/api/desk/mute").status_code == 401
    for path in ("/ws/voice", "/ws/remote"):
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect(path):
                pass


def test_health_says_nothing_about_the_home(server):
    assert "url" not in json.dumps(server[1].get("/health").json())


def test_a_typed_turn_comes_back_as_sound(server):
    _, c = server
    SEEN.clear()
    with c.websocket_connect("/ws/voice?user=alice", headers={"X-Voice-Token": "voice-token-123"}) as ws:
        ws.send_text(json.dumps({"type": "text_input", "text": "turn on the lamp"}))
        sound, done = 0, None
        while not done:
            m = ws.receive()
            if m.get("bytes"):
                sound += len(m["bytes"])
            elif m.get("text"):
                e = json.loads(m["text"])
                done = e if e.get("type") == "assistant_done" else None
    turn = next(x for x in SEEN if x[0].endswith("/duplex_turn"))
    assert turn[1] == "voice-token-123" and turn[2]["username"] == "alice" and turn[2]["text"] == "turn on the lamp"
    assert sound > 4000 and "lamp is on" in done["text"]
    assert all(t is None for p, t, _ in SEEN if not p.startswith("/api/voice"))               # the token goes to Jarvis only
