"""What Jarvis does with a sentence, in the pretend home."""
import json

import pytest


def turn(c, text, user="alice", token="voice-token-123", **more):
    r = c.post("/api/voice/duplex_turn", json={"text": text, "username": user, **more}, headers={"X-Voice-Token": token} if token else {})
    return r.status_code, [json.loads(x) for x in r.data.decode().splitlines() if x.startswith("{")] if r.status_code == 200 else r.data


def said(events):
    return "".join(e.get("token") or "" for e in events if e.get("type") == "token") or next((e["text"] for e in events if e.get("type") == "action"), "")


def test_the_voice_program_needs_its_token(who):
    assert turn(who(), "hello", token=None)[0] == 401
    assert turn(who(), "hello", token="wrong")[0] == 401
    assert turn(who(), "hello", user="mallory")[0] == 403


def test_lights_by_name_and_by_alias(home, world):
    for words in ("turn on the desk lamp", "turn on reading corner"):
        world.services.clear()
        home.route_and_handle(words, log=False)
        assert world.services == [("light/turn_on", {"entity_id": "light.desk"})], words


@pytest.mark.parametrize("words,entity", [("reboot the beast", "button.pc_reboot"), ("turn off my gaming rig", "switch.pc"), ("turn off the computer", "switch.pc")])
def test_a_pc_has_the_name_you_gave_it(home, words, entity):
    import rig_hands
    kind, op = rig_hands.sort(words)
    assert kind == "power"
    used = []
    assert home.execute_ha_action(op, "rig", used)[0] and used == [entity]


def test_switching_the_pc_off_by_voice_is_asked_first(home, world, who):
    code, events = turn(who(), "shut down the beast", spoken=True)
    assert code == 200 and "Shut down The Beast now?" in said(events) and not world.services
    code, events = turn(who(), "yes", spoken=True)
    assert [s for s, _ in world.services] == ["switch/turn_off"]


def test_programs_come_from_the_pc(home, world, monkeypatch):
    import rig_apps
    rig_apps._kept.update(at=-1e9, tried=-1e9)
    monkeypatch.setattr(home, "ping_check", lambda ip: ("Online", ""))
    hits = home._rig_find("vs code") or home._rig_find("visual studio code")
    assert hits[0][2] == "visual studio code"
    assert "Launching Firefox on The Beast" in home.execute_desktop_launch("firefox")
    assert world.runs[-1] == ("Bearer agent-token", {"action": "launch_app", "args": {"app": "firefox"}})
    assert "couldn't find" in home.execute_desktop_launch("rm -rf slash")
    assert "Closed Steam" in home.close_desktop_app("steam")


def test_the_prompt_is_about_this_home(home):
    ctx = home.build_context_for_chat(home.create_chat("alice", "t"), username="alice", query="hi")
    text = ctx[0]["content"]
    assert "Alice" in text and "The Beast" in text
    for other in ("Iron Man", "Raspberry Pi", "4070", "2060"):
        assert other not in text


def test_the_start_of_the_prompt_stays_the_same(home):
    """A model can only reuse what it has read when the prompt begins the same way each time: time, weather and remembered facts stand beside the question."""
    cid = home.create_chat("alice", "t")
    for i in range(6):
        home.add_message(cid, "user", f"question {i}")
        home.add_message(cid, "assistant", f"answer {i}")
    def prompt(q, t):
        ctx = home.build_context_for_chat(cid, username="alice", query=q)
        return home.coalesce_system_messages(ctx + [home.beside(f"The time is {t}."), {"role": "user", "content": q}])
    a, b = prompt("one", "14:01"), prompt("two", "14:02")
    assert a[:-1] == b[:-1] and "14:01" in a[-1]["content"]


def test_a_chat_goes_to_the_model_and_is_saved(home, world, who):
    c = who("alice")
    cid = c.post("/api/chats", json={"title": "New chat"}).json["chat_id"]
    r = c.post("/api/query", data={"text": "why is the sky blue", "chat_id": cid, "llm_mode": "heavy_fast", "web_mode": "offline"}, content_type="multipart/form-data")
    assert r.status_code == 200 and "Hello from the model" in json.dumps(r.json)
    assert any(m["content"].startswith("why is the sky blue") or "why is the sky blue" in m["content"] for a in world.asked for m in a["messages"])
    assert "Hello from the model" in json.dumps(c.get(f"/api/chats/{cid}/messages").json)


def test_old_chats_get_an_owner(home):
    import sqlite3
    with sqlite3.connect(home.cfg.DB_PATH) as db:
        db.execute("INSERT INTO chats(id,title,created_at,updated_at) VALUES('old','Old',1,1)")
    home.init_db()
    assert home.get_chat_name("old", "alice")


def test_screens_never_go_to_a_cloud_model(home):
    import inspect
    text = inspect.getsource(home._see_pc_screen) + inspect.getsource(home._watch_vision)
    for cloud in ("genai", "nvidia", "groq", "openai", "gemini"):
        assert cloud not in text.lower().replace("never a cloud", "")
