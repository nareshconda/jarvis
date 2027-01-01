"""Which app on the phone did the user mean? Matches a spoken or typed name to the names the phone app sent.

Plain code, no model. The list lives in memory only, for one user and one open page. It never goes to a log, to disk or into a
prompt. The names come from the phone, so they are only ever compared and shown as text."""
import os
import re
import threading
import time
import unicodedata
from difflib import SequenceMatcher

MOST, LONGEST, MOST_PAGES, KEEP_S = 500, 60, 20, 12 * 3600
CLOSE, CLEAR = 0.74, 0.08                                   # how alike a sound-alike must be, and how far ahead of the next one
_MAKER = re.compile(r"^(?:google|microsoft|ms) ")

_pages, _lock = {}, threading.Lock()


def clean(name):
    """The name as it may be shown: one line, without control or direction characters."""
    return " ".join("".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in name if unicodedata.category(c) not in ("Cf", "Cs", "Co", "Cn")).split())


def _words(t):
    t = unicodedata.normalize("NFKD", t.casefold().replace("&", " and "))
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("'", "").replace("\u2019", "")
    return re.sub(r"[\W_]+", " ", t).strip()


def _sound(t):
    """Roughly how it sounds: letters that are easily mixed up become one, and only the first vowel counts."""
    for a, b in (("tch", "ch"), ("sch", "sk"), ("ph", "f"), ("ck", "k"), ("wh", "w"), ("th", "t"), ("dg", "g"), ("qu", "kv"), ("x", "ks"), ("q", "k"), ("w", "v"), ("z", "s"), ("j", "g")):
        t = t.replace(a, b)
    t = re.sub(r"c(?=[eiy])", "s", t).replace("ch", "C").replace("c", "k").replace("y", "i")
    t = re.sub(r"(.)\1+", r"\1", t)
    return re.sub(r"[aeiou]+", "a", t[:1]) + re.sub(r"[aeiou]", "", t[1:]) if t else ""


class Apps:
    """What one page sent: the names, and whether every app is allowed."""
    def __init__(self, names, everything):
        self.all, self.items, seen = everything, [], set()
        for n in names:
            shown = clean(n)[:LONGEST] if isinstance(n, str) and len(n) <= 4 * LONGEST else ""
            words = _words(shown)
            if shown and shown not in seen:
                seen.add(shown)
                self.items.append((n, shown, words, words.replace(" ", "")))
            if len(self.items) >= MOST:
                break

    def __len__(self):
        return len(self.items)

    def exact(self, said):
        """The app with this very name, whatever its case, spaces and punctuation. (name for the phone, name to show) or None."""
        for i in self.items:
            if said == i[0] or said == i[1]:
                return i[:2]
        flat = _words(said).replace(" ", "")
        return next((i[:2] for i in self.items if flat and i[3] == flat), None)

    def find(self, *said):
        """[(name for the phone, name to show)]: one means that is it, several means ask, none means nothing is close. said: the same app in other words, the user's own first."""
        said = [s for s in dict.fromkeys(said) if s]
        for s in said:
            if hit := self.exact(s):
                return [hit]
        for s in said:                                      # "Google Chrome" for Chrome
            short = _MAKER.sub("", _words(s))
            if short and short != _words(s) and (hit := self.exact(short)):
                return [hit]
        for s in said:
            w = _words(s)
            if len(w) >= 3 and (hits := [i for i in self.items if i[2].startswith(w) or f" {w} " in f" {i[2]} "]):
                whole = [i for i in hits if f" {w} " in f" {i[2]} "]           # "photo editor" before "photography"
                return [i[:2] for i in (whole or hits)]
        best = {}
        for s in said:
            for i in self.items:
                n = _alike(_words(s), i[2])
                if n >= CLOSE - CLEAR and n > best.get(i, 0):
                    best[i] = n
        order = sorted(best, key=best.get, reverse=True)
        if not order or best[order[0]] < CLOSE:
            return []
        return [i[:2] for i in order if best[order[0]] - best[i] < CLEAR]


def _alike(a, b):
    """0 to 1: do two names look and sound alike?"""
    top, many = 0, len(a.split())
    parts = b.split()
    forms = [(b, 0)] + ([(" ".join(parts[k:k + many]), 0.06) for k in range(len(parts) - many + 1)] if len(parts) > many else [])
    short = _MAKER.sub("", a)
    for x in {a, short}:
        x = x.replace(" ", "")
        if len(x) < 4:                                      # too short to guess at
            continue
        for y, less in forms:
            y = y.replace(" ", "")
            if len(y) < 4 or min(len(x), len(y)) / max(len(x), len(y)) < 0.55:
                continue
            m = SequenceMatcher(None, x, y, autojunk=False)
            if m.quick_ratio() < 0.45:
                continue
            look, p, q = m.ratio(), _sound(x), _sound(y)
            heard = SequenceMatcher(None, p, q, autojunk=False).ratio()
            n = max((look + heard) / 2, 0.9 if p == q and look >= 0.6 else 0) - (0.12 if p[:1] != q[:1] else 0) - less
            if (x.startswith(y) or y.startswith(x)) and abs(len(x) - len(y)) > 2:       # Photoshop isn't a misheard Photos
                n = min(n, 0.6)
            top = max(top, n)
    return top


def read(body):
    """The list out of what a page sent, or None when it has none (an older phone app)."""
    if os.getenv("JARVIS_PHONE_APPS", "1").strip() == "0":  # the switch to turn all of this off
        return None
    names = body.get("apps") if isinstance(body, dict) else None
    return Apps(names[:4 * MOST], body.get("all") if isinstance(body.get("all"), bool) else None) if isinstance(names, list) else None


# ---- the chat page's lists; the voice page's hangs on its own connection ------------------------------------------
def keep(user, body):
    """POST /api/phone/apps: {page, apps, all} -> (status, answer)."""
    page = body.get("page") if isinstance(body, dict) else None
    if not user or not isinstance(page, str) or not re.fullmatch(r"[\w-]{8,64}", page):
        return 400, {"error": "No page"}
    got, now = read(body), time.monotonic()
    with _lock:
        _pages.pop((user, page), None)
        if got is not None:
            _pages[(user, page)] = (got, now)
        for k in [k for k, (_, t) in _pages.items() if now - t > KEEP_S] + list(_pages)[:-MOST_PAGES]:
            _pages.pop(k, None)
    return 200, {"ok": True}


def of(user, page):
    got = _pages.get((user, page)) if isinstance(page, str) else None
    return got[0] if got else None
