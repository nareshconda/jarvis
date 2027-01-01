"""Who gets in, and how far."""
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

PRIVATE = ["/api/chats", "/api/auth/me", "/api/home/states", "/api/notes/data", "/api/pc_status", "/api/voice/session", "/api/devices"]


@pytest.mark.parametrize("path", PRIVATE)
def test_a_stranger_gets_nothing(who, path):
    assert who().get(path).status_code == 401


def test_pages_send_a_stranger_to_the_login(who):
    for path in ("/", "/notes", "/voice-duplex", "/ha", "/kiosk", "/files/x.png"):
        r = who().get(path)
        assert r.status_code == 401 or r.headers["Location"].endswith("/login"), path


def test_every_route_needs_a_login(home, who):
    """New routes are private unless they are added to this list on purpose."""
    open_ones = {"/health", "/login", "/api/logout", "/api/auth/me", "/manifest.webmanifest", "/sw.js"}
    c = who()
    for rule in home.app.url_map.iter_rules():
        if rule.rule in open_ones or rule.rule.startswith("/static/"):
            continue
        path = rule.rule
        for a in rule.arguments:
            path = path.replace(f"<path:{a}>", "x").replace(f"<{a}>", "x")
        r = c.open(path, method="POST" if "POST" in rule.methods else next(m for m in rule.methods if m not in ("HEAD", "OPTIONS")))
        assert r.status_code == 401 or (r.status_code == 302 and r.headers["Location"].endswith("/login")), (rule.rule, r.status_code)


def test_hashed_and_plain_passwords(who):
    assert who("alice").get("/api/auth/me").json == {"username": "alice"}
    assert who("bob").get("/api/auth/me").json == {"username": "bob"}


def test_wrong_passwords_are_slowed_down(home, who):
    c = who()
    codes = [c.post("/login", data={"username": "alice", "password": f"wrong{i}"}).status_code for i in range(8)]
    assert codes[:6] == [200] * 6 and codes[6:] == [429, 429]
    home._LOGIN_FAILURES.clear()


@pytest.mark.parametrize("user,pw", [("alice", ""), ("", ""), ("nobody", "x"), ("alice", "pbkdf2:sha256:1000$x$y"), ("owner", "")])
def test_no_way_in_without_the_password(home, user, pw):
    assert home.check_auth(user, pw) is False


@pytest.mark.parametrize("headers", [
    {"Cf-Access-Authenticated-User-Email": "alice@example.com"}, {"X-Ingress-Path": "/api/hassio_ingress/abc"}, {"X-Ingress-Path": "/api/ingress/x"},
    {"X-Forwarded-For": "127.0.0.1"}, {"X-Jarvis-Token": ""}, {"X-Jarvis-Token": "wrong"}, {"X-Voice-Token": "voice-token-123"}, {"CF-Access-Client-Id": "x", "CF-Access-Client-Secret": "y"}])
def test_made_up_headers_open_nothing(who, headers):
    """These come from 127.0.0.1, as they would through a tunnel or a proxy on the same machine."""
    assert who().get("/api/chats", headers=headers).status_code == 401


def test_the_api_token_is_the_owner(who):
    assert who().get("/api/auth/me", headers={"X-Jarvis-Token": "api-token-123"}).json == {"username": "alice"}


def test_cloudflare_counts_only_with_its_signature(home, who, monkeypatch):
    good, other = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))

    class Keys:
        def get_signing_key_from_jwt(self, token): return type("K", (), {"key": good.public_key()})
    monkeypatch.setattr(home, "_cf_keys", Keys())
    claims = {"iss": "https://team.cloudflareaccess.com", "aud": "aud-1", "exp": time.time() + 60, "email": "Alice@example.com"}
    ask = lambda c, key=good, alg="RS256": who().get("/api/auth/me", headers={"Cf-Access-Jwt-Assertion": jwt.encode(c, key, algorithm=alg)})
    assert ask(claims).json == {"username": "alice"}
    for bad in ({"exp": time.time() - 60}, {"aud": "aud-2"}, {"iss": "https://evil.example"}, {"email": "mallory@example.com"}, {"email": "eve@example.com"}):
        assert ask({**claims, **bad}).status_code == 401, bad
    assert ask(claims, other).status_code == 401
    assert ask(claims, "x" * 40, "HS256").status_code == 401


def test_chats_are_kept_apart(home, who):
    a, b = who("alice"), who("bob")
    cid = a.post("/api/chats", json={"title": "Private"}).json["chat_id"]
    home.add_message(cid, "user", "a secret")
    assert b"a secret" in a.get(f"/api/chats/{cid}/messages").data
    for r in (b.get(f"/api/chats/{cid}/messages"), b.delete(f"/api/chats/{cid}"), b.patch(f"/api/chats/{cid}", json={"title": "x"}), b.post(f"/api/chats/{cid}/export", json={})):
        assert b"a secret" not in r.data
    assert b"a secret" in a.get(f"/api/chats/{cid}/messages").data
    assert not any(c["id"] == cid for c in b.get("/api/chats").json["chats"])


def test_restart_is_for_the_owner(who):
    assert who("bob").post("/api/system/rebuild").status_code == 403
    assert who("alice").post("/api/system/rebuild").status_code == 400          # nothing set up


@pytest.mark.parametrize("action", [{"action": "nc_mail", "query": "bank"}, {"action": "file_search", "kind": "file", "query": "passport"}, {"action": "launch_app", "name": "steam"},
                                    {"action": "screen_look", "question": "what is open"}, {"action": "agent_task", "goal": "x"}, {"action": "k3s", "operation": "restart", "target": "jarvis"}])
def test_guests_cant_reach_private_things(home, world, action):
    with home.app.test_request_context("/"):
        home.g.as_user = "bob"
        ok, reply, _ = home.dispatch_intents({"intents": [action], "chat_followup": None}, "x")
    assert "Only the owner" in reply and not world.runs


def test_guests_may_use_lights(home, world):
    with home.app.test_request_context("/"):
        home.g.as_user = "bob"
        home.dispatch_intents({"intents": [{"action": "ha_control", "operation": "turn_on", "device": "desk lamp"}], "chat_followup": None}, "x")
    assert world.services == [("light/turn_on", {"entity_id": "light.desk"})]


def test_whatsapp_answers_nobody_by_default(home, monkeypatch):
    monkeypatch.setattr(home, "validate_twilio_request", lambda r: True)
    asked = []
    monkeypatch.setattr(home, "route_and_handle", lambda *a, **k: asked.append(a) or (True, "ok", {}))
    c = home.wa_app.test_client()
    assert b"Not authorized" in c.post("/", data={"From": "whatsapp:+10000000000", "Body": "hi"}).data and not asked
    monkeypatch.setattr(home, "WHATSAPP_ALLOWED_FROM", "whatsapp:+10000000000")
    assert b"ok" in c.post("/", data={"From": "whatsapp:+10000000000", "Body": "hi"}).data and asked


def test_nothing_private_in_the_pages(who):
    """The pages get names and links. Never a token, a key or an address of a device."""
    for path in ("/", "/notes", "/kiosk", "/voice-duplex", "/voice", "/ha"):
        r = who("alice").get(path)
        assert r.status_code == 200, path
        for secret in (b"voice-token", b"api-token", b"agent-token", b"camera-token", b"a test key", b"pbkdf2"):
            assert secret not in r.data, (path, secret)
        assert b"frame-ancestors 'self'" in r.headers["Content-Security-Policy"].encode()
    got = json.dumps(who("alice").get("/api/devices").json)
    assert "The Beast" in got and "agent-token" not in got
