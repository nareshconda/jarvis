"""The decisions that don't need a window, so they can be tested by themselves."""
import ipaddress
import re
from urllib.parse import urlsplit

VERSION = "11.0.0"
WIDTH, HEIGHT, MOST = 460, 196, 240          # the small window, and how much it may grow for cards
GAP = 10


def clean_address(text):
    """What was typed, as a full address of the voice page. Raises ValueError with words for the owner."""
    t = (text or "").strip()
    if not t:
        raise ValueError("Type the address you open Jarvis with, such as https://192.168.1.20:5446")
    if "://" not in t:
        t = "https://" + t
    u = urlsplit(t)
    try:
        port = u.port
    except ValueError:
        raise ValueError("The number after the colon isn't right.") from None
    if not u.hostname or u.username or u.password:
        raise ValueError("That doesn't look like an address.")
    if u.scheme != "https" and u.hostname not in ("localhost", "127.0.0.1"):
        raise ValueError("Use the https address. The microphone only works on a secure page.")
    path = u.path.rstrip("/")
    if not path.endswith("/voice-duplex"):
        path += "/voice-duplex"
    host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    return f"{u.scheme}://{host}{':%d' % port if port else ''}{path}"


def origin(url):
    u = urlsplit(url or "")
    try:
        port = u.port
    except ValueError:
        return ""
    return f"{u.scheme}://{u.hostname}:{port or (443 if u.scheme == 'https' else 80)}" if u.hostname else ""


def mine(url, home):
    return bool(home) and origin(url) == origin(home)


def home_page(home):
    """The page with all the apps. It has its own address in Jarvis: the chat's, with #home behind it."""
    return home[:-len("voice-duplex")] + "#home" if home.endswith("/voice-duplex") else home


def family(url, home):
    """Jarvis itself or another of your own servers: the same machine, the home network, or the same domain name."""
    if mine(url, home):
        return True
    u, h = urlsplit(url or ""), urlsplit(home or "").hostname
    if u.scheme != "https" or not u.hostname or not h:
        return False
    if u.hostname == h:
        return True
    try:
        a = ipaddress.ip_address(u.hostname)
        return a.is_private and not a.is_link_local and not a.is_unspecified
    except ValueError:
        pass
    try:
        ipaddress.ip_address(h)
        return False
    except ValueError:
        base = ".".join(h.split(".")[-3 if re.search(r"\.(co|com|org|net|ac|gov)\.[a-z]{2}$", h) else -2:])
        return "." in base and u.hostname.endswith("." + base)


def is_voice(url, home):
    return mine(url, home) and urlsplit(url).path.rstrip("/") == urlsplit(home).path.rstrip("/")


def is_login(url, home):
    return mine(url, home) and urlsplit(url).path.rstrip("/").endswith("/login")


def place(whole, free, size, top_space, moved=None):
    """Where the small window goes: top right, under the taskbar. All in (x, y, width, height).

    Not every desktop tells an app where its taskbar is. Then top_space is kept free instead.
    moved = (distance from the right edge, distance from the top), when the owner has dragged it."""
    wx, wy, ww, wh = whole
    fx, fy, fw, fh = free
    w, h = size
    if moved:
        x, y = wx + ww - moved[0] - w, wy + moved[1]
    else:
        x = fx + fw - w - GAP
        y = (fy if fy > wy else wy + top_space) + GAP
    return max(wx, min(x, wx + ww - w)), max(wy, min(y, wy + wh - h))


def heard(line):
    """A console line from the page that is meant for this app: (what, number) or None."""
    m = re.fullmatch(r"jd:(size|work|aside) (\d{1,4})", line or "")
    if not m:
        return None
    what, n = m.group(1), int(m.group(2))
    return what, min(n, {"size": MOST, "work": 400, "aside": 4000}[what])


def busy(pulse):
    """Jarvis is hearing you, thinking or speaking."""
    return any(s in (pulse or "") for s in ("|user_speaking", "|thinking", "|speaking"))


def quiet_too_long(now, since, limit, small, working, pulse):
    return bool(small and limit > 0 and not working and not busy(pulse) and now - since > limit)
