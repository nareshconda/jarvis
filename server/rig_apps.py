"""Finds a program on the main PC by its spoken name and starts it.
The PC's helper (pc_agent) says what is installed. What was said never becomes part of a command: the helper gets a name from its own list."""
import re, threading, time
from difflib import SequenceMatcher

KEEP_S, CLOSE = 900, 0.82

_list, _start, _online, _lock = lambda: [], lambda app: False, lambda: False, threading.Lock()
_kept = {"at": -1e9, "tried": -1e9, "apps": []}


def init(names, start, online):
    """names() gives the names of the installed programs, start(name) opens one of them, online() says whether the PC is on."""
    global _list, _start, _online
    _list, _start, _online = names, start, online
    threading.Thread(target=_read_list, daemon=True).start()      # read the list now, so nobody waits for it later


def _read_list():
    if not _lock.acquire(blocking=False):                   # someone is already asking
        with _lock:
            return
    try:
        if _online():
            got = [[a, a] for a in _list() if isinstance(a, str) and a]
            if got:
                _kept["apps"], _kept["at"] = got, time.monotonic()
    except Exception as e:
        print(f"[PC] couldn't read the list of apps ({type(e).__name__})", flush=True)
    finally:
        _kept["tried"] = time.monotonic()
        _lock.release()


def installed(newer_than=None):
    """[[id, name]] from the PC, kept in memory. An old list is good enough, and is renewed in the background; newer_than waits for one that new."""
    now = time.monotonic()
    if now - _kept["tried"] > 20:                           # not again for every sentence while the PC is off
        if newer_than is not None and now - _kept["at"] > newer_than:
            _read_list()
        elif now - _kept["at"] > KEEP_S:
            threading.Thread(target=_read_list, daemon=True).start()
    return _kept["apps"]


def words(t):
    return re.findall(r"[^\W_]+", re.sub(r"['\u2019]", "", (t or "").lower()))


_EXTRA = {"app", "application", "program", "game", "browser", "the", "my"}


def _score(said, name):
    """1 for the same name, 0.9 when every word said is in it, else how alike they look."""
    a, b = words(said), words(name)
    if not a or not b:
        return 0
    if "".join(a) == "".join(b):
        return 1
    if set(a) <= set(b) and (len("".join(a)) > 2 or len(b) < 3):
        return 0.9
    return min(0.89, SequenceMatcher(None, "".join(a), "".join(b)).ratio())


def _best(said, options):
    """The options that fit best: several when they are equally close."""
    bare = " ".join(w for w in words(said) if w not in _EXTRA) or said
    scored = [(max(_score(said, o[1]), _score(bare, o[1])), o) for o in options]
    top = max((s for s, _ in scored), default=0)
    if top < CLOSE:
        return 0, []
    out, had = [], set()
    for s, o in scored:
        if s >= top - (0 if top == 1 else 0.02) and o[2] not in had and " ".join(words(o[1])) not in had:
            had |= {o[2], " ".join(words(o[1]))}
            out.append(o)
    first = min(out, key=lambda o: len(o[1]))               # "VLC media player" rather than "VLC media player (Audio CD)"
    if top < 1 and all(o[1].lower().startswith(first[1].lower()) for o in out):
        out = [first]
    return top, out


def _shown(n):
    return n if n != n.lower() else n.title()               # the helper lists some names in small letters


def find(name):
    """[(kind, name, what to start)]: one when it is clear, several when they are equally close, none when nothing is like it."""
    for age in (None, 60):                                  # not there: it may have been installed since
        top, hits = _best(name, [("desktop", _shown(n), id) for id, n in installed(age)])
        if top == 1:
            return hits[:1]
        if hits:
            return hits
    return []


def known(name):
    """Is this the exact name of an app (not of a settings page)?"""
    n = "".join(w for w in words(name) if w not in _EXTRA)
    if not n:
        return False
    return any("".join(words(x)) == n or n in words(x) and len(n) > 3 for _, x in installed())


def start(name):
    """Open one of the programs from the list."""
    try:
        return bool(_start(name))
    except Exception as e:
        print(f"[PC] couldn't start a program ({type(e).__name__})", flush=True)
        return False
