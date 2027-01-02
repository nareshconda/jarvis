"""Pictures under an answer that used web search. The web is pretend."""
import io
import os
import re

import pytest
from PIL import Image


def picture(colour, size=(640, 480)):
    im = Image.linear_gradient("L").rotate(270).resize(size).convert("RGB") if colour == "grey" else Image.new("RGB", size, colour)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def hit(n, title, **more):
    return {"title": title, "image": f"https://pics{n}.example.com/a.png", "thumbnail": "", "url": f"https://site{n}.example.com/page?a=1&b='x'", "width": 640, "height": 480, **more}


@pytest.fixture
def web(home, monkeypatch, tmp_path):
    import web_pictures as w
    monkeypatch.setattr(w, "MOST", 3)
    hits = [hit(1, "Red panda in a tree"), hit(2, "A red <b>panda</b> 'eating'"), hit(3, "Garden furniture sale"), hit(4, "Red panda", width=90, height=90)]
    monkeypatch.setattr(w, "_find", lambda search: hits)
    looks = {"https://pics1.example.com/a.png": "grey", "https://pics2.example.com/a.png": "red"}
    monkeypatch.setattr(w, "_fetch", lambda url, safe: Image.open(io.BytesIO(picture(looks[url]))).convert("RGB") if url in looks else None)
    return w


def test_only_when_seeing_it_helps(home):
    import web_pictures as w
    for q in ("what does a red panda look like", "best hiking boots", "who is the king of Spain", "recipe for pancakes"):
        assert w._judge(q, q, "", "", 0)[0], q
    for q in ("minimum wage 2026", "fix error 0x80070005", "bank of england base rate", "symptoms of flu", "what is a monad"):
        assert not w._judge(q, q, "", "", 0)[0], q


def test_fitting_pictures_and_safe_html(web, tmp_path):
    p = web.start("what does a red panda look like", "red panda", str(tmp_path), lambda u: True, "", "", 0)
    page = p.html()
    names = re.findall(r"src='/files/(web_[0-9a-f]{20}\.jpg)'", page)
    assert len(names) == 2 and sorted(names) == sorted(os.listdir(tmp_path))
    assert "furniture" not in page and "<b>" not in page and "a=1&amp;b=&#x27;x&#x27;" in page
    assert not re.search(r"src='https?:", page)                                # nothing is loaded from elsewhere
    assert "can't show pictures" in p.note()


def test_off_means_off(web, tmp_path, monkeypatch):
    monkeypatch.setattr(web, "MOST", 0)
    monkeypatch.setattr(web, "_find", lambda s: pytest.fail("searched although it is off"))
    p = web.start("what does a red panda look like", "red panda", str(tmp_path), lambda u: True, "", "", 0)
    assert p.html() == "" and p.note() == ""


def test_an_iphone_17_is_no_iphone_18(home):
    import web_pictures as w
    assert not w._match({"title": "Apple iPhone 17 in blue"}, w._words("iPhone 18"))
    assert w._match({"title": "The new Fiat 500e"}, w._words("Fiat 500"))


def test_a_picture_at_home_is_never_fetched(home, monkeypatch):
    import web_pictures as w

    def sent_home(url, **k):
        assert url.startswith("https://93.184.215.14/"), "asked an address at home"
        r = type("R", (), {"is_redirect": True, "headers": {"Location": "http://127.0.0.1:5006/files/x.png"}, "__enter__": lambda s: s, "__exit__": lambda s, *a: None})
        return r()
    monkeypatch.setattr(w.requests, "get", sent_home)
    for url in ("http://127.0.0.1/a.png", "http://192.168.1.1/a.png", "file:///etc/passwd", "https://93.184.215.14/a.png"):
        assert w._fetch(url, home._is_safe_public_http_url) is None


@pytest.mark.parametrize("web_mode,pictures", [("online", 2), ("offline", 0)])
def test_in_a_chat(home, world, who, web, monkeypatch, web_mode, pictures):
    found = [{"title": "Red pandas", "body": "They live in trees.", "href": "https://example.com/pandas"}]
    monkeypatch.setattr(home, "web_search", lambda *a, **k: [dict(x) for x in found])
    monkeypatch.setattr(home, "fetch_page_text", lambda *a, **k: "")
    monkeypatch.setattr(home, "ping_check", lambda ip: ("Online", ""))
    c = who("alice")
    chat = c.post("/api/chats", json={"title": "New chat"}).json["chat_id"]
    r = c.post("/api/query", data={"text": "what does a red panda look like", "chat_id": chat, "llm_mode": "heavy_better", "web_mode": web_mode, "mode": "chat"}, content_type="multipart/form-data")
    assert r.status_code == 200, r.json
    page = r.json["html_reply"]
    assert page.count("<figure") == pictures and ("Sources" in page) == (web_mode == "online")
    names = re.findall(r"/files/(web_\w+\.jpg)", page)
    assert all(c.get(f"/files/{n}").mimetype == "image/jpeg" and who().get(f"/files/{n}").status_code == 401 for n in names)
    r = c.post("/api/chat_stream", data={"text": "what does a red panda look like", "chat_id": chat, "llm_mode": "heavy_better", "web_mode": web_mode, "mode": "chat"}, content_type="multipart/form-data")
    assert r.data.decode().count("<figure") == pictures
