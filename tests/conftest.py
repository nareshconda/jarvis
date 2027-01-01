"""A pretend home: an Ollama, a Home Assistant and a PC helper that only remember what they were asked. Nothing leaves this computer."""
import json
import os
import re
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(HERE), "server")


class World:
    asked, services, runs, answer = [], [], [], "Hello from the model."
    route = {"intents": [{"action": "chat"}], "chat_followup": None}


class Pretend(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _say(self, body, code=200, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        p = self.path
        if p.startswith("/api/states"):
            self._say([{"entity_id": "light.desk", "state": "off", "attributes": {"friendly_name": "Desk lamp"}},
                       {"entity_id": "switch.pc", "state": "on", "attributes": {"friendly_name": "PC power"}}])
        elif p.startswith("/api/tags"):
            self._say({"models": [{"name": "qwen3.5:9b"}]})
        elif p == "/tools":
            self._say({"apps": ["firefox", "visual studio code", "steam"], "tools": {}})
        else:
            self._say({})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        p = self.path
        if p == "/api/chat":
            World.asked.append(body)
            text = json.dumps(World.route) if body.get("format") else World.answer
            if body.get("stream"):
                lines = [{"message": {"content": w}, "done": False} for w in re.findall(r"\S+\s*", text)] + [{"message": {"content": ""}, "done": True}]
                self._say("\n".join(json.dumps(x) for x in lines).encode(), kind="application/x-ndjson")
            else:
                self._say({"message": {"content": text}, "done": True})
        elif p == "/api/show":
            self._say({"capabilities": ["completion", "vision"]})
        elif p.startswith("/api/services/"):
            World.services.append((p[len("/api/services/"):], body))
            self._say([])
        elif p == "/run":
            World.runs.append((self.headers.get("Authorization"), body))
            self._say({"ok": True, "stdout": ""})
        else:
            self._say({})


@pytest.fixture(scope="session")
def home():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Pretend)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port, folder = srv.server_address[1], tempfile.mkdtemp(prefix="jarvis-test-")
    os.makedirs(folder + "/config")
    with open(folder + "/config/home_assistant.json", "w") as f:
        json.dump({"_comment": "x", "action_aliases": {"turn_on|reading corner": "light.desk"}}, f)
    from werkzeug.security import generate_password_hash
    url = f"http://127.0.0.1:{port}"
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR", "VIRTUAL_ENV")}
    os.environ.clear()
    os.environ.update(keep, JARVIS_ENV_FILE=folder + "/none", JARVIS_DATA_DIR=folder + "/data", JARVIS_CONFIG_DIR=folder + "/config",
                      JARVIS_USERS=f"alice:{generate_password_hash('correct horse', 'pbkdf2:sha256:1000')},bob:plainpin99", JARVIS_USER_NAMES="alice:Alice,bob:Bob",
                      JARVIS_SECRET_KEY="a test key", JARVIS_API_TOKEN="api-token-123", JARVIS_VOICE_TOKEN="voice-token-123", JARVIS_CAMERA_TOKEN="camera-token-123",
                      HOME_ASSISTANT_URL=url, HOME_ASSISTANT_TOKEN="ha", AGENT_TOKEN="agent-token", AGENT_PORT=str(port), NC_CONTENT_PREINDEX="0",
                      DEVICE1_NAME="The Beast", DEVICE1_IP="127.0.0.1", DEVICE1_OLLAMA_URL=url, DEVICE1_POWER_HA_SWITCH="switch.pc", DEVICE1_REBOOT_HA_BUTTON="button.pc_reboot", DEVICE1_ALIASES="beast,gaming rig",
                      CF_ACCESS_TEAM="team.cloudflareaccess.com", CF_ACCESS_AUD="aud-1", JARVIS_CF_EMAILS="alice@example.com:alice,eve@example.com:nobody", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
    sys.path.insert(0, SERVER)
    cwd = os.getcwd()
    os.chdir(SERVER)
    import jarvis_server as js
    js.init_db()
    js.uploads_store.start()
    js.mem_init()
    js.fetch_home_assistant_entities()
    yield js
    os.chdir(cwd)


@pytest.fixture
def world():
    World.asked.clear(), World.services.clear(), World.runs.clear()
    World.answer, World.route = "Hello from the model.", {"intents": [{"action": "chat"}], "chat_followup": None}
    return World


@pytest.fixture
def who(home):
    """who("alice") is a browser signed in as Alice; who() is a stranger."""
    def make(name=None, password=None):
        home._LOGIN_FAILURES.clear()
        c = home.app.test_client()
        if name:
            r = c.post("/login", data={"username": name, "password": password or {"alice": "correct horse", "bob": "plainpin99"}[name]})
            assert r.status_code == 302, r.data[:200]
        return c
    return make
