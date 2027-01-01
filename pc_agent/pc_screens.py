"""Keeps only the screens the owner allows in a picture of the whole desktop.

Runs on the PC itself, so the other screens never leave it. The choice comes from the Jarvis desktop app:
~/.config/jarvis-desk/screens.json, {"screens": ["main", "HDMI-A-1"]}. No file means the main screen only."""
import json
import os
import subprocess

from PIL import Image

TURNED = (2, 8, 32, 128)                                        # KDE's numbers for a screen that stands on its side


class NoScreen(Exception):
    """Its text is meant for the owner."""


def allowed():
    path = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "jarvis-desk", "screens.json")
    try:
        with open(path, encoding="utf-8") as f:
            return [n for n in json.load(f)["screens"] if isinstance(n, str) and n] or ["main"]
    except (OSError, ValueError, KeyError, TypeError):
        return ["main"]


def layout(text=None):
    """The screens that are on, as KDE has them: name, main or not, and place on the desktop. The main one comes first."""
    if text is None:
        text = subprocess.run(["kscreen-doctor", "-j"], capture_output=True, text=True, timeout=5).stdout
    found = []
    for o in json.loads(text)["outputs"]:
        if not (o.get("connected") and o.get("enabled")) or o.get("replicationSource"):
            continue
        size = next(m["size"] for m in o["modes"] if m["id"] == o["currentModeId"])
        w, h, scale = size["width"], size["height"], o.get("scale") or 1
        if o.get("rotation") in TURNED:
            w, h = h, w
        found.append({"name": o["name"], "x": o["pos"]["x"], "y": o["pos"]["y"], "w": w / scale, "h": h / scale, "rank": o.get("priority") or 99})
    found.sort(key=lambda s: (s["rank"], s["x"], s["y"]))
    return found


def pick(screens, want, ask=None):
    """want: what the settings allow. ask: main, other, left, right, all or a name, if the question named a screen."""
    main = screens[0]
    ok = [s for s in screens if s["name"] in want or (s is main and "main" in want)] or [main]
    ask = (ask or "").strip().lower()
    if ask in ("", "all", "both"):
        return ok
    if ask == "main":
        named = [main]
    elif ask in ("other", "second"):
        named = screens[1:]
    elif ask in ("left", "right"):
        named = [min(screens, key=lambda s: s["x"]) if ask == "left" else max(screens, key=lambda s: s["x"])] if len(screens) > 1 else []
    else:
        named = [s for s in screens if s["name"].lower() == ask]
    if not named:
        raise NoScreen("I can't find that screen. It may be off or unplugged.")
    both = [s for s in named if s in ok]
    if not both:
        raise NoScreen("You haven't allowed me to look at that screen. You can tick it in the Jarvis app's settings on that PC.")
    return both


def cut(picture, screens, keep):
    """The allowed part of a picture of the whole desktop. Anything else inside that part is black."""
    left, top = min(s["x"] for s in screens), min(s["y"] for s in screens)
    wide, high = max(s["x"] + s["w"] for s in screens) - left, max(s["y"] + s["h"] for s in screens) - top
    fx, fy = picture.width / wide, picture.height / high        # the picture can be larger than the desktop's own measure, when screens are scaled
    if abs(fx - fy) > 0.02 * fx:
        raise NoScreen("The picture doesn't match your screens, so I didn't look.")     # never send the whole desktop instead
    boxes = [(round((s["x"] - left) * fx), round((s["y"] - top) * fy), round((s["x"] + s["w"] - left) * fx), round((s["y"] + s["h"] - top) * fy)) for s in keep]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    out = Image.new("RGB", (max(b[2] for b in boxes) - x0, max(b[3] for b in boxes) - y0))
    for b in boxes:
        out.paste(picture.crop(b).convert("RGB"), (b[0] - x0, b[1] - y0))
    return out


def only_allowed(picture, ask=None):
    """picture: a PIL image of the whole desktop. Returns the part Jarvis may see, or raises NoScreen."""
    try:
        screens = layout()
    except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.SubprocessError):
        screens = []
    if not screens:
        raise NoScreen("I can't tell your screens apart right now, so I didn't look.")
    return cut(picture, screens, pick(screens, allowed(), ask))
