"""Controls the Google TV Streamer: apps, playback keys, power and Stremio titles.

parse() turns a sentence into TV intents and touches nothing. handle() carries one out through Home Assistant.
Android TV Remote can't tell whether something is playing, so replies say "Sent pause", and an app is only called open
once the Streamer reports it on screen."""
from jarvis_settings import SIR
import jarvis_settings as cfg
import json
import os
import re
import threading
import time
import unicodedata
import urllib.parse
from difflib import SequenceMatcher

import requests

REMOTE = os.getenv("TV_REMOTE_ENTITY", "remote.tv")
TITLE = "input_text.tv_title"      # shown as "now playing" on the TV dashboard; Home Assistant clears it once Stremio is left
SAMSUNG = os.getenv("TV_POWER_ENTITY") or "media_player.tv"        # only read, and used as a fallback for power
CINEMETA = "https://v3-cinemeta.strem.io/catalog/{kind}/top/search={title}.json"
STATE_FILE = cfg.data_file("tv_state.json")
RECENT = 300                       # seconds a TV command makes "pause" or "open YouTube" mean the TV
MAX_ITEMS = 12                     # how far along Stremio's list of streams to look

# link = what opened the app when tested on 29 Dec 2026. tv_only: the name always means the TV.
APPS = {
    "stremio":    {"name": "Stremio", "id": "com.stremio.one", "link": "stremio:///", "tv_only": True,
                   "also": ["streamio", "stream io", "stremeo", "strimio", "stremio app"]},
    "youtube":    {"name": "YouTube", "id": "com.google.android.youtube.tv", "link": "https://www.youtube.com", "tv_only": False,
                   "also": ["you tube"]},
    "hotstar":    {"name": "Hotstar", "id": "in.startv.hotstar", "link": "https://www.hotstar.com", "tv_only": True,
                   "also": ["hot star", "disney hotstar", "disney plus hotstar", "jiohotstar", "jio hotstar"]},
    "steam link": {"name": "Steam Link", "id": "com.valvesoftware.steamlink", "link": "steamlink://", "tv_only": False,
                   "also": ["steamlink"]},
    "moonlight":  {"name": "Moonlight", "id": "com.limelight", "link": None, "tv_only": False,      # no link, app ID or market link opens it
                   "also": ["moon light"]},
}
KEYS = {"play": ("MEDIA_PLAY", "play"), "pause": ("MEDIA_PAUSE", "pause"), "stop": ("MEDIA_STOP", "stop"),
        "next": ("MEDIA_NEXT", "next"), "rewind": ("MEDIA_REWIND", "rewind"), "forward": ("MEDIA_FAST_FORWARD", "fast forward"),
        "back": ("BACK", "back"), "select": ("DPAD_CENTER", "OK"), "mute": ("VOLUME_MUTE", "mute"),
        "volume_up": ("VOLUME_UP", "volume up"), "volume_down": ("VOLUME_DOWN", "volume down")}

_service = _state = _old_power = None
_last = 0.0                        # when the last TV command ran; 0 after a command for something else
_choices = []                      # titles offered to the user
_job = 0                           # goes up with every TV command, which stops an older background job
_lock = threading.Lock()


def init(service, state, old_power):
    """service(domain, name, data), state(entity_id), old_power(operation, "tv") -> (ok, message)."""
    global _service, _state, _old_power
    _service, _state, _old_power = service, state, old_power


def recent():
    return time.time() - _last < RECENT


def forget():
    """The user's last command was for something other than the TV."""
    global _last
    _last = 0.0


# ---- understanding -----------------------------------------------------------------------------------------------
_TV = r"(?:the |my )?(?:living room |google )?(?:tv|t\.v\.|telly|television|tv streamer|streamer)"
_ON_TV = re.compile(rf"\s+(?:on|in|to) {_TV}(?: screen)?$")
_LEAD = re.compile(r"^(?:(?:hey |ok |okay )?jarvis[, ]+|please |can you |could you |would you |will you |i want to |i'd like to |let's |lets |now )+")
_PC = re.compile(r"\b(?:pc|computer|rig|laptop|desktop|mac|phone|browser|kiosk)\b")
_KEY_RE = [
    ("pause", r"pause(?: (?:it|this|that|the (?:film|movie|show|episode|video)))?"),
    ("play", r"(?:play|resume|unpause)(?: (?:it|playing|the (?:film|movie|show|episode|video)))?"),
    ("stop", r"stop(?: (?:it|playing|the (?:film|movie|show|episode|video)))?"),
    ("next", r"(?:next|skip)(?: (?:one|video|track))?"),
    ("rewind", r"(?:rewind|skip back)(?: (?:it|a bit))?"),
    ("forward", r"(?:fast[ -]?forward|skip (?:ahead|forward))(?: (?:it|a bit))?"),
    ("back", r"(?:go |press )?back"),
    ("select", r"(?:select|press ok|press select)"),
    ("mute", r"(?:mute|unmute)(?: (?:it|the (?:sound|volume)))?"),
    ("home", r"(?:(?:go |press |take me )?(?:to )?(?:the )?home(?: screen)?|(?:exit|close|quit)(?: (?:it|the app|this app|app|the (?:film|movie|show|video)))?)"),
]
_KEY_RE = [(k, re.compile(p)) for k, p in _KEY_RE]
_VOL = re.compile(r"(?:turn |put )?(?:the |tv )*(?:volume|sound) (up|down)(?: (?:by )?(\d{1,2}))?|turn (?:it|the (?:volume|sound)|the tv) (up|down)(?: (?:by )?(\d{1,2}))?"
                  r"|(louder|quieter)|turn (up|down) (?:the )?(?:tv )?(?:volume|sound)|(?:increase|raise|(lower|decrease|reduce)) (?:the )?(?:tv )?(?:volume|sound)(?: by (\d{1,2}))?")
_ON = re.compile(rf"(?:turn|switch|power) on {_TV}|(?:turn|switch|power) {_TV} on|{_TV} on|wake (?:up )?{_TV}|start {_TV}")
_OFF = re.compile(rf"(?:turn|switch|power|shut) (?:off|down) {_TV}|shutdown {_TV}|(?:turn|switch|power|shut) {_TV} (?:off|down)|{_TV} off")
_OPEN = re.compile(r"(?:open|launch|start|run|go to|switch to|put on|show)(?: up)? (?:the )?(.+?)(?: app)?")
_CLOSE = re.compile(r"(?:close|exit|quit|leave|kill|stop) (?:the )?(.+?)(?: app)?")
_PLAY = re.compile(r"(?:play|watch|stream|put on|start|start playing)(?: me)? (.+)")
_MUSIC = re.compile(r"(?:some |the |my |a )*(?:music|songs?|playlist|radio|spotify)\b.*")
_SE = [re.compile(p) for p in (r"[, ]*(?:season|series) (\d{1,2})[, ]*(?:and )?episode (\d{1,3})", r"[, ]*\bs(\d{1,2}) ?e(\d{1,3})\b", r"[, ]*\b(\d{1,2})x(\d{1,3})\b")]
_ES = re.compile(r"^episode (\d{1,3}) (?:of|from) season (\d{1,2}) (?:of|from) (.+)$")
_NUM = {w: i + 1 for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split())}
_PICK = {"1": 0, "one": 0, "first": 0, "2": 1, "two": 1, "second": 1, "3": 2, "three": 2, "third": 2}
_CHOICE = re.compile(r"(?:(?:play|pick|open|the|number|option|from|one) )*((?:19|20)\d\d|" + "|".join(_PICK) + r")(?: (?:one|film|movie|show|version))?")


def app_named(text):
    t = " ".join((text or "").lower().split())
    return next((k for k, a in APPS.items() if t == k or t in a["also"]), None)


def is_tv(device):
    return bool(re.fullmatch(_TV, (device or "").strip().lower()))


def tv_app(name):
    """The app if this name always means the TV (or says so), for commands that came from the LLM router."""
    t = (name or "").strip().lower()
    said = _ON_TV.search(t)
    k = app_named(_ON_TV.sub("", t))
    return k if k and (said or APPS[k]["tv_only"]) else None


def _title(text):
    """'breaking bad season 2 episode 3' -> name, season, episode."""
    t = re.sub(r"\b(season|series|episode) (" + "|".join(_NUM) + r")\b", lambda m: f"{m[1]} {_NUM[m[2]]}", text)
    if m := _ES.match(t):
        return m[3], int(m[2]), int(m[1])
    for r in _SE:
        if m := r.search(t):
            return re.sub(r"\s*\b(?:of|from)$", "", (t[:m.start()] + t[m.end():]).strip(" ,")), int(m[1]), int(m[2])
    return t, None, None


def _one(t, tv):
    """One command, already lower case. tv: the TV is what is being talked about."""
    if _ON.fullmatch(t):
        return {"op": "on"}
    if _OFF.fullmatch(t):
        return {"op": "off"}
    if _choices and recent():
        if m := _CHOICE.fullmatch(t):
            hit = [i for i, c in enumerate(_choices) if c["year"] == m[1]] if len(m[1]) == 4 and m[1].isdigit() else [_PICK[m[1]]]
            if hit and hit[0] < len(_choices):
                return {"op": "choose", "n": hit[0]}

    bare = _ON_TV.sub("", t)
    said = bare != t
    if _PC.search(bare) and not said:
        return None

    if m := re.fullmatch(_VOL, bare):
        if said or tv or re.search(rf"\b(?:tv|telly)\b", bare):
            down = "down" in (m[1], m[3], m[6]) or m[5] == "quieter" or bool(m[7])
            return {"op": "key", "key": "volume_down" if down else "volume_up", "times": min(int(m[2] or m[4] or m[8] or 3), 30)}
    if said or tv:
        for k, r in _KEY_RE:
            if r.fullmatch(bare):
                return {"op": "home"} if k == "home" else {"op": "key", "key": k}
        if m := re.fullmatch(r"(?:play |start |go to )?(?:the )?next episode(?: of (.+))?", bare):
            return {"op": "title", "title": m[1] or "", "season": None, "episode": None, "next": True}

    for r, op in ((_OPEN, "open"), (_CLOSE, "home")):
        if (m := r.fullmatch(bare)) and (k := app_named(m[1])) and (said or tv or APPS[k]["tv_only"]):
            return {"op": op, "app": k}

    if m := _PLAY.fullmatch(bare):
        what, where = m[1], None
        while (n := re.fullmatch(r"(.+)\s+(?:on|in|from|with|using) (?:the )?([a-z ]+?)(?: app)?", what)) and (k := app_named(n[2])):
            what, where = n[1], k
            if (w := _ON_TV.sub("", what)) != what:                       # "... on the TV on YouTube"
                what, said = w, True
        if re.search(r"\b(?:turn|switch|power)$", what) or _MUSIC.fullmatch(what):
            return None
        if where == "youtube" and (said or tv):
            return {"op": "youtube", "query": what}
        if where == "stremio" or (said and where is None):
            if k := app_named(what):
                return {"op": "open", "app": k}
            name, s, e = _title(what)
            return {"op": "title", "title": name, "season": s, "episode": e} if name else None
    return None


def parse(text, other=None):
    """TV intents for this message, or None if it isn't about the TV. `other(text)` parses the parts that aren't."""
    if not text or len(text) > 200 or "\n" in text.strip():
        return None
    t = " ".join(text.lower().replace("\u2019", "'").split()).strip(" .!?,")
    t = re.sub(r"(?:,? (?:please|now|for me|sir|jarvis))+$", "", _LEAD.sub("", t)).strip(" .!?,")
    if one := _one(t, recent()):
        return [{"action": "tv", **one}]
    parts = [p for p in re.split(r"\s*(?:,|;|\band then\b|\bthen\b|\band\b)\s*", t) if p]
    if not 2 <= len(parts) <= 5:
        return None
    out, tv = [], recent()
    for p in parts:
        if one := _one(p, tv):
            tv = True
            if tv and one["op"] == "open" and out and out[-1].get("op") == "on":
                out.pop()                                                 # opening an app turns the TV on anyway
            out.append({"action": "tv", **one})
            continue
        if out and out[-1].get("app") == "stremio" and (m := _PLAY.fullmatch(p)):      # "open Stremio and play X"
            name, s, e = _title(m[1])
            out[-1] = {"action": "tv", "op": "title", "title": name, "season": s, "episode": e}
            continue
        rest = other(p) if other else None
        if not rest or any(i.get("action") == "chat" for i in rest):
            return None
        out += rest
        tv = False
    return out if any(i["action"] == "tv" for i in out) else None


# ---- the Streamer ------------------------------------------------------------------------------------------------
def _is_on():
    return (_state(REMOTE) or {}).get("state")


def _screen():
    return ((_state(REMOTE) or {}).get("attributes") or {}).get("current_activity") or ""


def _press(key, times=1):
    data = {"entity_id": REMOTE, "command": key}
    if times > 1:
        data["num_repeats"] = times
    return _service("remote", "send_command", data) is not None


def _wait(check, secs, step=0.4):
    end = time.time() + secs
    while time.time() < end:
        if check():
            return True
        time.sleep(step)
    return False


def _samsung_is(value):
    return (_state(SAMSUNG) or {}).get("state") == value


def _home():
    _press("HOME")
    return _wait(lambda: "launcher" in _screen(), 6)


def _wake():
    """Turn the Streamer on and wait until it answers. True if it is ready."""
    if _is_on() == "on":
        return True
    if _service("remote", "turn_on", {"entity_id": REMOTE}) is None or not _wait(lambda: _is_on() == "on", 25, 0.7):
        return False
    time.sleep(4)                                                         # it reports on before it takes links
    return True


def _launch(link, app_id, secs=12):
    _service("remote", "turn_on", {"entity_id": REMOTE, "activity": link})
    return _wait(lambda: _screen() == app_id, secs)


NOT_THERE = f"The TV Streamer isn't answering{SIR}. Check that it's plugged in and on the network."


def _power_on():
    was = _is_on()
    if not _wake():
        return NOT_THERE
    if was == "on" and not _samsung_is("on"):
        _press("HOME")                                                    # asks the Samsung to wake and show the Streamer
    if _wait(lambda: _samsung_is("on"), 15, 1):
        return f"The TV is on{SIR}."
    ok, _ = _old_power("turn_on", "tv")
    return "The Streamer is on, but the TV hasn't reported on, so I've asked it directly." if ok else "The Streamer is on, but the TV hasn't responded."


def _power_off(job):
    if _is_on() == "on":
        if _service("remote", "turn_off", {"entity_id": REMOTE}) is None or not _wait(lambda: _is_on() == "off", 10):
            return f"I couldn't turn the TV Streamer off{SIR}."
    elif not _samsung_is("on"):
        return f"The TV is already off{SIR}."

    def check():                                                          # the Samsung is slow to report off: about 70 seconds when tested
        if not _wait(lambda: job != _job or _samsung_is("off"), 120, 5) and job == _job:
            print("[TV] the TV is still on, turning it off directly")
            _old_power("turn_off", "tv")
    threading.Thread(target=check, daemon=True).start()
    return f"Turning the TV off{SIR}."


def _open(key):
    app = APPS[key]
    if not _wake():
        return NOT_THERE
    if not app["link"]:
        _home()
        return f"I can't open {app['name']} from here{SIR}: it has no link the Streamer accepts. I've put the home screen up so you can pick it."
    if _screen() == app["id"] or _launch(app["link"], app["id"]):
        return f"Opened {app['name']} on the TV."
    return f"I sent the command, but {app['name']} didn't open on the TV."


# ---- Stremio -----------------------------------------------------------------------------------------------------
def _plain(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s.replace("'", "")).split())


def find_titles(title, series_only=False):
    """Best matches first: one if it is clear, up to three if several are close."""
    year = re.search(r"\s*\(?\b((?:19|20)\d\d)\)?$", title)
    name = title[:year.start()] if year and year.start() else title
    found = []
    for kind in (("series",) if series_only else ("movie", "series")):
        r = requests.get(CINEMETA.format(kind=kind, title=urllib.parse.quote(name, safe="")), timeout=8)
        r.raise_for_status()
        for place, m in enumerate((r.json().get("metas") or [])[:12]):
            if re.fullmatch(r"tt\d+", m.get("id") or "") and m.get("releaseInfo"):
                a, b = _plain(name), _plain(m.get("name"))
                score = max(SequenceMatcher(None, a, b).ratio(), SequenceMatcher(None, re.sub(r"^the ", "", a), re.sub(r"^the ", "", b)).ratio())
                found.append({"id": m["id"], "kind": kind, "name": m["name"], "year": str(m.get("releaseInfo") or "")[:4], "score": score, "place": place})
    if year and year.start() and (same := [f for f in found if f["year"] == year[1]]):
        found = same
    found.sort(key=lambda f: (-round(f["score"], 2), f["place"]))
    if not found or found[0]["score"] < 0.5:
        return []
    top = [f for f in found if found[0]["score"] - f["score"] < 0.06]
    return top[:3]


def _load():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d):
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(d, f, indent=1)
    except OSError as e:
        print(f"[TV] couldn't save the last episode: {e}")


def _server_warning():
    url = os.getenv("STREMIO_SERVER_URL") or ""
    if not url:
        return ""
    try:
        if requests.get(f"{url}/settings", timeout=3).ok:
            return ""
    except requests.RequestException:
        pass
    return " The Stremio server isn't answering, so it may not play."


def _pick_stream(link, job, label):
    """Press OK on the first item that is a real stream. Web links raise an "Open with" menu and some items open another app;
    both show up as something other than Stremio on screen, so go back and try the next one to the right."""
    app, n, fresh = APPS["stremio"]["id"], 0, False
    live = lambda: job == _job and _screen() == app
    time.sleep(12)                                                        # let the add-ons answer
    while n < MAX_ITEMS:
        if fresh:                                                         # another app took over: open the list again, move along to where we were
            if job != _job or not _home() or not _launch(link, app):
                return
            time.sleep(9)
            for _ in range(n):
                if not live():
                    return
                _press("DPAD_RIGHT")
                time.sleep(0.5)
            fresh = False
        if not live():
            return
        _press("DPAD_CENTER")
        if not _wait(lambda: job != _job or _screen() != app, 8):
            print(f"[TV] item {n + 1} stayed in Stremio")
            if live():
                _service("input_text", "set_value", {"entity_id": TITLE, "value": label[:200]})
            return
        if job != _job:
            return
        n += 1
        if _screen() == "android":
            _press("BACK")
            time.sleep(1.5)
            if live():
                _press("DPAD_RIGHT")
                time.sleep(0.8)
                continue
        fresh = True
    if job == _job and _home():
        _launch(link, app)
    print("[TV] no stream found, the list is open")


def _start(item, season, episode, job, step=0):
    """Open a film, an episode or a show's page. step=1 goes to the episode after the last one."""
    state = _load()
    label = item["name"]
    if item["kind"] == "series":
        last = state.get("shows", {}).get(item["id"])
        if episode is None and last:
            season, episode = last["season"], last["episode"] + step
        if episode is None:
            link = f"stremio:///detail/series/{item['id']}"
        else:
            season = season if season is not None else 1
            link = f"stremio:///detail/series/{item['id']}/{item['id']}:{season}:{episode}"
            label += f" season {season} episode {episode}"
    else:
        link = f"stremio:///detail/movie/{item['id']}/{item['id']}"
        label += f" ({item['year']})" if item["year"] else ""
    warning = _server_warning()
    _service("input_text", "set_value", {"entity_id": TITLE, "value": ""})
    if not _wake():
        return NOT_THERE
    _home()
    if not _launch(link, APPS["stremio"]["id"]):
        return "I sent the title, but Stremio didn't open on the TV." + warning
    if item["kind"] == "series" and episode is None:
        return f"Opened {label} in Stremio. Pick an episode, or tell me the season and episode." + warning
    if item["kind"] == "series":
        state.setdefault("shows", {})[item["id"]] = {"name": item["name"], "season": season, "episode": episode}
        state["last_show"] = item["id"]
        _save(state)
    threading.Thread(target=_pick_stream, args=(link, job, label), daemon=True).start()
    return f"Opened {label} in Stremio. I'll pick the first stream, which can take up to a minute." + warning


def _play_title(intent, job):
    global _choices
    title, season, episode, step = intent["title"], intent.get("season"), intent.get("episode"), 1 if intent.get("next") else 0
    if not title:
        state = _load()
        last = state.get("shows", {}).get(state.get("last_show"))
        if not last:
            return f"I haven't started a show yet{SIR}. Tell me which one."
        return _start({"id": state["last_show"], "kind": "series", "name": last["name"], "year": ""}, None, None, job, step)
    try:
        found = find_titles(title, series_only=episode is not None or bool(step))
    except (requests.RequestException, ValueError):
        return f"I couldn't reach Stremio's catalogue to look that up{SIR}."
    if not found:
        return f"I couldn't find {title} in Stremio's catalogue{SIR}."
    if len(found) > 1:
        _choices = [{**f, "season": season, "episode": episode, "step": step} for f in found]
        names = [f"{i + 1}: {f['name']}, {f['year']} {'film' if f['kind'] == 'movie' else 'show'}" for i, f in enumerate(found)]
        return f"I found a few{SIR}. " + "; ".join(names) + ". Tell me which one."
    return _start(found[0], season, episode, job, step)


def handle(intent):
    """Carry out one intent. Returns the reply."""
    global _last, _choices, _job
    with _lock:
        _job += 1
        job = _job
    op, picked = intent["op"], None
    if op == "choose" and intent["n"] < len(_choices):
        picked = _choices[intent["n"]]
    _choices = []
    try:
        if op == "on":
            return _power_on()
        if op == "off":
            return _power_off(job)
        if op == "open":
            return _open(intent["app"])
        if op == "title":
            return _play_title(intent, job)
        if op == "choose":
            return _start(picked, picked["season"], picked["episode"], job, picked["step"]) if picked else f"That choice has expired{SIR}. Tell me the title again."
        if _is_on() != "on" and op in ("key", "home"):
            return f"The TV is off{SIR}."
        if op == "youtube":
            if not _wake():
                return NOT_THERE
            app = APPS["youtube"]
            link = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(intent["query"])
            return f"Opened YouTube and searched for {intent['query']}." if _launch(link, app["id"]) else "I sent the search, but YouTube didn't open on the TV."
        if op == "home":
            return "Back on the home screen. The app may still be running in the background." if _home() else "I sent Home, but the TV hasn't shown the home screen."
        if op == "key":
            key, said = KEYS[intent["key"]]
            return f"Sent {said}." if _press(key, intent.get("times", 1)) else f"I couldn't send {said} to the TV{SIR}."
        return f"I don't know that TV command{SIR}."
    finally:
        _last = time.time()
