"""Which of this computer's screens Jarvis may look at.

The choice is kept in ~/.config/jarvis-desk/screens.json as {"screens": ["main", "HDMI-A-1"]}. Jarvis's helper on this computer
reads it each time it takes a picture. "main" is whichever screen is the main one at that moment. No file means the main screen only."""
import json
import os
import subprocess

from PySide6.QtGui import QGuiApplication

from .system import clean_env, config

MAIN = "main"


def from_kde(text):
    """The screens in what "kscreen-doctor -j" printed: the main one first, then from left to right."""
    found = []
    for o in json.loads(text)["outputs"]:
        if not (o.get("connected") and o.get("enabled") and o.get("name")) or o.get("replicationSource"):
            continue                                            # off, unplugged, or showing the same as another one
        size = next((m.get("size") for m in o.get("modes", []) if m.get("id") == o.get("currentModeId")), None) or o.get("size") or {}
        pos = o.get("pos") or {}
        found.append({"name": o["name"], "w": size.get("width", 0), "h": size.get("height", 0), "x": pos.get("x", 0), "y": pos.get("y", 0), "rank": o.get("priority") or 99})
    return _sorted(found)


def _sorted(found):
    if found:
        first = min(found, key=lambda s: (s["rank"], s["x"], s["y"]))
        for s in found:
            s["main"] = s is first
    return sorted(found, key=lambda s: (not s["main"], s["x"], s["y"]))


def available():
    try:
        r = subprocess.run(["kscreen-doctor", "-j"], env=clean_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=4)
        found = from_kde(r.stdout)
        if found:
            return found
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        pass
    main = QGuiApplication.primaryScreen()                      # not KDE: what this app can see itself
    return _sorted([{"name": s.name(), "w": round(s.geometry().width() * s.devicePixelRatio()), "h": round(s.geometry().height() * s.devicePixelRatio()),
                     "x": s.geometry().x(), "y": s.geometry().y(), "rank": 1 if s is main else 2} for s in QGuiApplication.screens()])


def label(s, main):
    if s["main"]:
        what = "Main screen"
    elif s["x"] != main["x"]:
        what = "Screen on the left" if s["x"] < main["x"] else "Screen on the right"
    else:
        what = "Screen above" if s["y"] < main["y"] else "Screen below" if s["y"] > main["y"] else "Other screen"
    return f"{what}, {s['w']} \u00d7 {s['h']} ({s['name']})" if s["w"] else f"{what} ({s['name']})"


def _path(): return os.path.join(config(), "screens.json")


def chosen():
    try:
        with open(_path(), encoding="utf-8") as f:
            names = json.load(f)["screens"]
        return [n for n in names if isinstance(n, str) and n] or [MAIN]
    except (OSError, ValueError, KeyError, TypeError):
        return [MAIN]


def choose(names):
    tmp = _path() + ".new"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump({"screens": list(names) or [MAIN]}, f)
    os.replace(tmp, _path())


def choices():
    """For the settings: (what to keep, words, ticked) for each screen, and for a chosen one that isn't connected now."""
    here, want = available(), chosen()
    rows = [(MAIN if s["main"] else s["name"], label(s, here[0]), s["name"] in want or (s["main"] and MAIN in want)) for s in here]
    names = [s["name"] for s in here] + [MAIN]
    return rows + [(n, f"{n}, not connected now", True) for n in want if n not in names]
