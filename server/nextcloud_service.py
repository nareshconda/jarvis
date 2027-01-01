#!/usr/bin/env python3
"""
nextcloud_service.py — JARVIS <-> Nextcloud bridge (v9.0)

Talks to Nextcloud over its STANDARD protocols so nothing has to be hacked on
the Nextcloud side:
    Contacts  -> CardDAV   (/remote.php/dav/addressbooks/...)
    Calendar  -> CalDAV    (/remote.php/dav/calendars/...)   read + write
    Notes     -> Notes REST API (/index.php/apps/notes/api/v1/notes)
    Mail      -> IMAP directly to the underlying mail account

Everything is read-mostly and reaches personal data, so callers should keep it
on a LOCAL model tier. Passwords are intentionally NOT implemented.

Config (env; put in the JARVIS .env):
    NC_BASE_URL        e.g. https://cloud.example.com
    NC_USER            your Nextcloud username
    NC_APP_PASSWORD    Settings -> Security -> Create app password (NOT your login pw)

    # Mail (IMAP) — optional, only needed for the mail features
    NC_IMAP_HOST       e.g. imap.gmail.com
    NC_IMAP_PORT       993
    NC_IMAP_USER       full email address
    NC_IMAP_PASSWORD   an app password for that mailbox
"""

import os
import re
import json
import html
import uuid
import imaplib
import email
import datetime
from email.header import decode_header, make_header
import requests
from urllib.parse import quote, unquote, urlparse
from requests.auth import HTTPBasicAuth

# ----------------------------------------------------------------- config
# NC_BASE_URL  -> used for API CALLS (JARVIS -> Nextcloud, server-side). Point this
#                 at the LAN address so calls skip the Cloudflare round-trip and keep
#                 working if the internet is down.
# NC_PUBLIC_URL-> used for LINKS shown in chat (your browser -> Nextcloud). Must stay
#                 the public domain, or links break when you're away from home.
# Config is read from the environment. IMPORTANT: the server imports this module
# near the top of the file, which can happen BEFORE load_dotenv() runs — in that
# case every value would be empty and nc_configured() would wrongly report "not
# configured". The server therefore calls reload_config() right after loading
# .env, which re-reads everything below.
NC_BASE_URL     = ""
NC_PUBLIC_URL   = ""
NC_USER         = ""
NC_APP_PASSWORD = ""
NC_VERIFY_SSL   = True
NC_IMAP_HOST     = ""
NC_IMAP_PORT     = 993
NC_IMAP_USER     = ""
NC_IMAP_PASSWORD = ""
NC_TIMEOUT        = 45
NC_NOTES_TIMEOUT  = 90     # Notes list can be slow on big libraries
NC_NOTES_TITLES_ONLY = False
NC_REMINDER_CALENDAR = ""  # slug/displayname of the task list iPhone Reminders syncs


_MAX = 8   # max results returned to the chat


def reload_config():
    """(Re-)read every setting from os.environ. Safe to call repeatedly; the
    server calls it after load_dotenv() so import order can't break config."""
    global NC_BASE_URL, NC_PUBLIC_URL, NC_USER, NC_APP_PASSWORD, NC_VERIFY_SSL
    global NC_IMAP_HOST, NC_IMAP_PORT, NC_IMAP_USER, NC_IMAP_PASSWORD, NC_TIMEOUT
    global NC_NOTES_TIMEOUT, NC_NOTES_TITLES_ONLY, NC_REMINDER_CALENDAR

    def _s(name, default=""):
        return (os.getenv(name) or default).strip()

    NC_BASE_URL     = _s("NC_BASE_URL", "").rstrip("/")
    NC_PUBLIC_URL   = _s("NC_PUBLIC_URL").rstrip("/") or NC_BASE_URL
    NC_USER         = _s("NC_USER")
    NC_APP_PASSWORD = _s("NC_APP_PASSWORD")
    NC_VERIFY_SSL   = _s("NC_VERIFY_SSL", "1").lower() not in ("0", "false", "no", "off")
    if not NC_VERIFY_SSL:
        try:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        except Exception:
            pass

    NC_IMAP_HOST     = _s("NC_IMAP_HOST")
    NC_IMAP_PORT     = int(_s("NC_IMAP_PORT", "993") or 993)
    NC_IMAP_USER     = _s("NC_IMAP_USER")
    NC_IMAP_PASSWORD = _s("NC_IMAP_PASSWORD")
    NC_TIMEOUT       = int(_s("NC_TIMEOUT", "45") or 45)
    NC_NOTES_TIMEOUT = int(_s("NC_NOTES_TIMEOUT", str(max(90, NC_TIMEOUT * 2))) or 90)
    NC_NOTES_TITLES_ONLY = _s("NC_NOTES_TITLES_ONLY", "0").lower() in ("1", "true", "yes", "on")
    NC_REMINDER_CALENDAR = _s("NC_REMINDER_CALENDAR")
    return {"base": NC_BASE_URL, "public": NC_PUBLIC_URL,
            "user_set": bool(NC_USER and NC_APP_PASSWORD),
            "imap_set": bool(NC_IMAP_HOST and NC_IMAP_USER and NC_IMAP_PASSWORD)}


# read once at import (correct when .env is already loaded); the server calls
# reload_config() again afterwards to be certain.
reload_config()


def nc_configured() -> bool:
    return bool(NC_BASE_URL and NC_USER and NC_APP_PASSWORD)

def _auth():
    return HTTPBasicAuth(NC_USER, NC_APP_PASSWORD)

def _dav(path):
    return f"{NC_BASE_URL}/remote.php/dav/{path.lstrip('/')}"

def _score(query, text):
    """Simple relevance: word-overlap + substring, 0..1."""
    q = (query or "").lower(); t = (text or "").lower()
    if not q:
        return 0.0
    if q in t:
        return 1.0
    qw = {w for w in re.findall(r"[a-z0-9@.]+", q) if len(w) > 1}
    tw = {w for w in re.findall(r"[a-z0-9@.]+", t)}
    return (len(qw & tw) / len(qw)) if qw else 0.0


# ============================================================ CONTACTS (CardDAV)
def _carddav_report():
    """Pull all vCards from the user's default address book via a CardDAV REPORT."""
    url = _dav(f"addressbooks/users/{NC_USER}/contacts/")
    body = ('<?xml version="1.0" encoding="utf-8" ?>'
            '<c:addressbook-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav">'
            '<d:prop><d:getetag/><c:address-data/></d:prop></c:addressbook-query>')
    r = requests.request("REPORT", url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                         headers={"Depth": "1", "Content-Type": "application/xml"},
                         data=body)
    r.raise_for_status()
    # vCards are embedded in the multistatus XML; pull each BEGIN:VCARD..END:VCARD
    return re.findall(r"BEGIN:VCARD.*?END:VCARD", r.text, re.S)

def _clean(val):
    """vCards come out of the CardDAV XML with CRLF encoded as the literal entity
    &#13; (and &#10;), which otherwise shows verbatim in the UI and breaks deep
    links. Decode XML/HTML entities first, then strip the CR/LF and stray escapes."""
    val = html.unescape(val or "")        # &#13; -> \r, &amp; -> &, etc.
    return val.replace("\r", "").replace("\n", "").replace("\\,", ",").strip()

def _ics_escape(val):
    """Escape a TEXT value for iCalendar (VEVENT/VTODO). Unescaped commas,
    semicolons or newlines in an address/summary can make a CalDAV server
    mis-parse the component, so escape them per RFC 5545."""
    return (str(val or "")
            .replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", ""))

def _parse_vcard(v):
    def field(tag):
        m = re.search(rf"^{tag}[^:]*:(.+)$", v, re.M | re.I)
        return _clean(m.group(1)) if m else ""
    fn = field("FN")
    tels = [_clean(t) for t in re.findall(r"^TEL[^:]*:(.+)$", v, re.M | re.I)]
    emails = [_clean(e) for e in re.findall(r"^EMAIL[^:]*:(.+)$", v, re.M | re.I)]
    uid = field("UID")
    return {"name": fn, "tels": [t for t in tels if t],
            "emails": [e for e in emails if e], "uid": uid}

def search_contacts(query, limit=3):
    """Return the best-matching contacts, MERGED by person. Nextcloud often holds
    several vCards for one person (phone-only, email-only, synced copies); we
    merge them into one entry so the answer is 'the' contact, not five fragments."""
    cards = [_parse_vcard(v) for v in _carddav_report()]
    scored = []
    for c in cards:
        blob = " ".join([c["name"]] + c["tels"] + c["emails"])
        sc = _score(query, blob)
        # a direct name hit should outrank an incidental email/number match
        if _score(query, c["name"]) >= 0.9:
            sc += 0.5
        if sc > 0.1:
            scored.append((sc, c))
    scored.sort(key=lambda x: x[0], reverse=True)

    # If the query is a FULL name (>=2 words) and some contact's name contains
    # ALL of those words, restrict to those exact-person matches — don't also
    # dump every other 'Alex'. A single-word query ('alex') is unrestricted.
    qwords = {w for w in re.findall(r"[a-z0-9]+", (query or "").lower()) if len(w) > 1}
    if len(qwords) >= 2:
        def _covers_all(name):
            nw = {w for w in re.findall(r"[a-z0-9]+", (name or "").lower())}
            return qwords.issubset(nw)
        exact = [(sc, c) for sc, c in scored if _covers_all(c["name"])]
        if exact:
            scored = exact

    merged = {}      # name(lower) -> entry
    order = []
    for sc, c in scored:
        key = (c["name"] or "").lower().strip()
        if not key:
            continue
        if key not in merged:
            merged[key] = {"name": c["name"], "tels": [], "emails": [],
                           "uid": c["uid"], "score": sc}
            order.append(key)
        e = merged[key]
        for t in c["tels"]:
            if t not in e["tels"]:
                e["tels"].append(t)
        for m in c["emails"]:
            if m not in e["emails"]:
                e["emails"].append(m)
        if not e["uid"] and c["uid"]:
            e["uid"] = c["uid"]

    out = [merged[k] for k in order][:limit]
    for c in out:
        # confirmed-working format: /apps/contacts/All%20contacts[/<uid>]
        if c["uid"]:
            c["url"] = f"{NC_PUBLIC_URL}/apps/contacts/All%20contacts/{quote(c['uid'], safe='')}"
        else:
            c["url"] = f"{NC_PUBLIC_URL}/apps/contacts/All%20contacts"
    return out


def _carddav_cards():
    """Return [(href, vcard_text), ...] for every card — the href is needed to
    PUT an edited vCard back. (search_contacts drops hrefs; edits need them.)"""
    url = _dav(f"addressbooks/users/{NC_USER}/contacts/")
    body = ('<?xml version="1.0" encoding="utf-8" ?>'
            '<c:addressbook-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav">'
            '<d:prop><d:getetag/><c:address-data/></d:prop></c:addressbook-query>')
    r = requests.request("REPORT", url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                         headers={"Depth": "1", "Content-Type": "application/xml"}, data=body)
    r.raise_for_status()
    out = []
    # Split on <response> (namespace-agnostic); each block has one href + one vCard.
    for block in re.split(r"(?i)<(?:\w+:)?response[\s>]", r.text)[1:]:
        href_m = re.search(r"(?i)<(?:\w+:)?href>([^<]+)</(?:\w+:)?href>", block)
        vc_m = re.search(r"(BEGIN:VCARD.*?END:VCARD)", block, re.S)
        if href_m and vc_m:
            out.append((html.unescape(href_m.group(1).strip()),
                        html.unescape(vc_m.group(1)).replace("\r", "")))
    return out


def update_contact_add(name, email=None, tel=None):
    """Add an EMAIL and/or TEL to the best-matching contact's vCard and PUT it
    back via CardDAV. Returns (ok, message, contact_name)."""
    if not (email or tel):
        return False, "nothing to add", None
    cards = _carddav_cards()
    best, best_sc = None, 0.0
    for href, vc in cards:
        m = re.search(r"^FN[^:]*:(.+)$", vc, re.M | re.I)
        fn = _clean(m.group(1)) if m else ""
        if not fn:
            continue
        sc = _score(name, fn) + (0.5 if _score(name, fn) >= 0.9 else 0.0)
        if sc > best_sc:
            best_sc, best = sc, (href, vc, fn)
    if not best or best_sc < 0.5:
        return False, f"no contact matching '{name}'", None
    href, vc, fn = best

    new_lines, body_low = [], vc.lower()
    if email and email.lower() not in body_low:
        new_lines.append(f"EMAIL;TYPE=INTERNET:{email}")
    if tel and re.sub(r'[^0-9+]', '', tel) not in re.sub(r'[^0-9+]', '', body_low):
        new_lines.append(f"TEL;TYPE=CELL:{tel}")
    if not new_lines:
        return True, f"{fn} already has that detail", fn

    # Insert the new property line(s) just before END:VCARD, keep everything else
    # (UID/REV/etc.) so the server treats it as an edit of the same contact.
    out_lines = []
    for ln in vc.splitlines():
        if ln.strip().upper() == "END:VCARD":
            out_lines.extend(new_lines)
        out_lines.append(ln)
    new_vc = "\r\n".join(out_lines) + "\r\n"

    put_url = (NC_BASE_URL.rstrip("/") + href) if href.startswith("/") else href
    r = requests.put(put_url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                     headers={"Content-Type": "text/vcard; charset=utf-8"},
                     data=new_vc.encode("utf-8"))
    r.raise_for_status()
    added = []
    if email and email.lower() not in body_low: added.append(f"email {email}")
    if tel: added.append(f"number {tel}")
    return True, f"Added {' and '.join(added)} to {fn}", fn


# ============================================================ NOTES (REST API)
def _notes_all(titles_only=None):
    # Notes is a plain REST API (NOT an OCS app), so it does not need the
    # OCS-APIRequest header. Uses a longer timeout than the rest of Nextcloud
    # because listing a large note library can be slow. Pass titles_only=True to
    # omit note bodies (exclude=content) for a MUCH faster list; None uses the
    # NC_NOTES_TITLES_ONLY env default.
    if titles_only is None:
        titles_only = NC_NOTES_TITLES_ONLY
    url = f"{NC_BASE_URL}/index.php/apps/notes/api/v1/notes"
    params = {"exclude": "content"} if titles_only else None
    r = requests.get(url, auth=_auth(), timeout=NC_NOTES_TIMEOUT, verify=NC_VERIFY_SSL,
                     params=params, headers={"Accept": "application/json"})
    r.raise_for_status()
    return r.json()

def get_note(note_id):
    """Fetch a single note (with its full content) — used to lazy-load a note's
    body when it's opened, so the list feed can stay titles-only and fast."""
    url = f"{NC_BASE_URL}{_NOTES_API}/{note_id}"
    r = requests.get(url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                     headers={"Accept": "application/json"})
    r.raise_for_status()
    n = r.json()
    return {"id": n.get("id"), "title": _clean(n.get("title") or ""),
            "content": _clean(n.get("content") or ""),
            "favorite": bool(n.get("favorite")),
            "url": f"{NC_PUBLIC_URL}/apps/notes/note/{n.get('id')}"}

def search_notes(query):
    notes = _notes_all()
    scored = []
    for n in notes:
        s = max(_score(query, n.get("title", "")),
                _score(query, (n.get("content", "") or "")[:2000]),
                _score(query, n.get("category", "") or ""))
        if s > 0.1:
            scored.append((s, n))
    scored.sort(key=lambda x: x[0], reverse=True)
    out = []
    for _, n in scored[:_MAX]:
        content = (n.get("content") or "").strip()
        out.append({
            "title": n.get("title") or "(untitled)",
            "snippet": content[:220] + ("…" if len(content) > 220 else ""),
            "category": n.get("category") or "",
            "url": f"{NC_PUBLIC_URL}/apps/notes/note/{n.get('id')}",
        })
    return out

# ---- Notes CRUD for the Notes & Reminders UI --------------------------------
_NOTES_API = "/index.php/apps/notes/api/v1/notes"

def list_notes(limit=50, with_content=False):
    """Notes shaped for the UI: id/title/content/category/favorite/url.
    Favorites (Nextcloud 'starred' notes) come first, then newest-modified.
    Defaults to TITLES-ONLY (content=""), which is far faster for the polled
    list; the full body is lazy-loaded per note via get_note() when opened."""
    notes = _notes_all(titles_only=(not with_content))
    # (not favorite -> 1) sorts favorites first; then newest modified first.
    notes.sort(key=lambda n: (0 if n.get("favorite") else 1, -(n.get("modified") or 0)))
    out = []
    for n in notes[:limit]:
        out.append({
            "id": n.get("id"),
            "title": _clean(n.get("title") or "(untitled)"),
            "content": _clean(n.get("content") or "") if with_content else "",
            "category": n.get("category") or "",
            "favorite": bool(n.get("favorite")),
            "url": f"{NC_PUBLIC_URL}/apps/notes/note/{n.get('id')}",
        })
    return out

def add_note(title, content="", category=""):
    url = f"{NC_BASE_URL}{_NOTES_API}"
    body = {"title": (title or "New note").strip(), "content": content or "", "category": category or ""}
    r = requests.post(url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                      headers={"Accept": "application/json", "Content-Type": "application/json"},
                      data=json.dumps(body))
    r.raise_for_status()
    n = r.json()
    return {"id": n.get("id"), "title": n.get("title"), "content": n.get("content"),
            "url": f"{NC_PUBLIC_URL}/apps/notes/note/{n.get('id')}"}

def find_note_id(title):
    """Resolve a note by its (visible) title. Exact match first, then contains."""
    t = (title or "").strip().lower()
    notes = _notes_all()
    for n in notes:
        if (n.get("title") or "").strip().lower() == t:
            return n.get("id")
    for n in notes:
        if t and t in (n.get("title") or "").strip().lower():
            return n.get("id")
    return None

def update_note(note_id, title=None, content=None, category=None, favorite=None):
    url = f"{NC_BASE_URL}{_NOTES_API}/{note_id}"
    body = {}
    if title is not None:    body["title"] = title
    if content is not None:  body["content"] = content
    if category is not None: body["category"] = category
    if favorite is not None: body["favorite"] = bool(favorite)   # NC 'star'
    r = requests.put(url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                     headers={"Accept": "application/json", "Content-Type": "application/json"},
                     data=json.dumps(body))
    r.raise_for_status()
    return True

def delete_note(note_id):
    url = f"{NC_BASE_URL}{_NOTES_API}/{note_id}"
    r = requests.delete(url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                        headers={"Accept": "application/json"})
    r.raise_for_status()
    return True


# ============================================================ CALENDAR (CalDAV)
def _caldav_calendars():
    """Find the user's calendars (hrefs) via a PROPFIND."""
    url = _dav(f"calendars/{NC_USER}/")
    body = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:" '
            'xmlns:cs="http://calendarserver.org/ns/" xmlns:c="urn:ietf:params:xml:ns:caldav">'
            '<d:prop><d:resourcetype/><d:displayname/></d:prop></d:propfind>')
    r = requests.request("PROPFIND", url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                         headers={"Depth": "1", "Content-Type": "application/xml"}, data=body)
    r.raise_for_status()
    hrefs = re.findall(r"<d:href>(.*?)</d:href>", r.text, re.I)
    # keep collections that look like calendars (skip the parent and non-calendar ones)
    cals = [h for h in hrefs if h.rstrip("/").split("/")[-1] not in ("", NC_USER)]
    return cals

def _caldav_events(start, end):
    """REPORT VEVENTs in [start,end] across the user's calendars."""
    fmt = "%Y%m%dT%H%M%SZ"
    body = ('<?xml version="1.0"?><c:calendar-query xmlns:d="DAV:" '
            'xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-data/></d:prop>'
            '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">'
            f'<c:time-range start="{start.strftime(fmt)}" end="{end.strftime(fmt)}"/>'
            '</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>')
    events = []
    for cal in _caldav_calendars():
        url = NC_BASE_URL + cal if cal.startswith("/") else cal
        try:
            r = requests.request("REPORT", url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                                 headers={"Depth": "1", "Content-Type": "application/xml"}, data=body)
            if r.status_code >= 400:
                continue
            for block in re.findall(r"BEGIN:VEVENT.*?END:VEVENT", r.text, re.S):
                events.append(block)
        except Exception:
            continue
    return events

def _ev_field(block, tag):
    m = re.search(rf"^{tag}[^:]*:(.+)$", block, re.M | re.I)
    return m.group(1).strip() if m else ""

def _parse_ev_dt(val):
    val = val.strip()
    for f in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            return datetime.datetime.strptime(val, f)
        except ValueError:
            continue
    return None

def list_events(days_ahead=1):
    now = datetime.datetime.utcnow()
    end = now + datetime.timedelta(days=days_ahead)
    out = []
    for b in _caldav_events(now - datetime.timedelta(hours=1), end):
        dt = _parse_ev_dt(_ev_field(b, "DTSTART"))
        out.append({"summary": _ev_field(b, "SUMMARY") or "(no title)",
                    "start": dt, "location": _ev_field(b, "LOCATION")})
    out = [e for e in out if e["start"]]
    out.sort(key=lambda e: e["start"])
    return out[:_MAX]

def list_events_ui(days_ahead=90, limit=100):
    """Events shaped like the HA calendar feed the Notes UI expects:
    {summary, start(ISO), end(ISO), description}. start/end are ISO strings.
    The CalDAV time-range query is formatted with a 'Z' (UTC) suffix, so the
    bounds must be UTC — matching list_events()."""
    now = datetime.datetime.utcnow()
    end = now + datetime.timedelta(days=days_ahead)
    out = []
    for b in _caldav_events(now - datetime.timedelta(hours=12), end):
        sdt = _parse_ev_dt(_ev_field(b, "DTSTART"))
        if not sdt:
            continue
        edt = _parse_ev_dt(_ev_field(b, "DTEND")) or (sdt + datetime.timedelta(hours=1))
        out.append({
            "summary": _clean(_ev_field(b, "SUMMARY")) or "(no title)",
            "start": sdt.isoformat(),
            "end": edt.isoformat(),
            "description": _clean(_ev_field(b, "DESCRIPTION")),
        })
    out.sort(key=lambda e: e["start"])
    return out[:limit]

def add_event(summary, start_dt, duration_min=60, location=""):
    """Create a VEVENT in the user's first/default calendar."""
    cals = _caldav_calendars()
    if not cals:
        raise RuntimeError("no calendar found")
    cal = cals[0]
    base = NC_BASE_URL + cal if cal.startswith("/") else cal
    # Unique UID: second-resolution collided when several events were added in
    # the same second (same UID -> same URL -> each PUT overwrote the last).
    uid = f"jarvis-{int(datetime.datetime.utcnow().timestamp())}-{uuid.uuid4().hex[:8]}@jarvis"
    end_dt = start_dt + datetime.timedelta(minutes=duration_min)
    fmt = "%Y%m%dT%H%M%S"
    ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//JARVIS//EN\r\nBEGIN:VEVENT\r\n"
           f"UID:{uid}\r\nSUMMARY:{_ics_escape(summary)}\r\n"
           f"DTSTART:{start_dt.strftime(fmt)}\r\nDTEND:{end_dt.strftime(fmt)}\r\n"
           + (f"LOCATION:{_ics_escape(location)}\r\n" if location else "")
           + f"DTSTAMP:{datetime.datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}\r\n"
           "END:VEVENT\r\nEND:VCALENDAR\r\n")
    url = base.rstrip("/") + f"/{uid}.ics"
    r = requests.put(url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                     headers={"Content-Type": "text/calendar; charset=utf-8"}, data=ics)
    r.raise_for_status()
    return {"summary": summary, "start": start_dt,
            "url": f"{NC_PUBLIC_URL}/apps/calendar"}


# -------- REMINDERS as CalDAV tasks (VTODO) -> sync to iPhone Reminders -------
def _calendars_with_components():
    """PROPFIND each calendar's supported-calendar-component-set, so we can find
    one that accepts VTODO (tasks). Returns [(href, displayname, comps_set)]."""
    url = _dav(f"calendars/{NC_USER}/")
    body = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:" '
            'xmlns:c="urn:ietf:params:xml:ns:caldav">'
            '<d:prop><d:displayname/><c:supported-calendar-component-set/></d:prop>'
            '</d:propfind>')
    r = requests.request("PROPFIND", url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                         headers={"Depth": "1", "Content-Type": "application/xml"}, data=body)
    r.raise_for_status()
    out = []
    for resp in re.findall(r"<d:response>.*?</d:response>", r.text, re.S | re.I):
        hm = re.search(r"<d:href>(.*?)</d:href>", resp, re.I)
        if not hm:
            continue
        href = hm.group(1)
        if href.rstrip("/").split("/")[-1] in ("", NC_USER):
            continue
        dn = re.search(r"<d:displayname>(.*?)</d:displayname>", resp, re.I)
        name = (dn.group(1).strip() if dn else "")
        comps = set(c.lower() for c in re.findall(r'name="(VEVENT|VTODO)"', resp, re.I))
        out.append((href, name, comps))
    return out

def _pick_task_calendar():
    """Choose the calendar/list to put VTODO reminders in. Prefers (1) the list
    named by NC_REMINDER_CALENDAR, (2) any VTODO-capable list, (3) first list."""
    cals = _calendars_with_components()
    if not cals:
        raise RuntimeError("no calendar found")
    want = (NC_REMINDER_CALENDAR or "").strip().lower()
    if want:
        for href, name, comps in cals:
            slug = href.rstrip("/").split("/")[-1].lower()
            if want in (slug, name.lower()):
                return href
    for href, name, comps in cals:          # first that accepts tasks
        if "vtodo" in comps:
            return href
    return cals[0][0]                        # last resort

def add_reminder(summary, due_dt, priority=0):
    """Create a VTODO (task) with a DUE time + alarm in a Nextcloud task list.
    iOS Reminders syncs VTODO over CalDAV, so this lands in the iPhone Reminders
    app on the next sync. due_dt is a naive LOCAL datetime (floating time)."""
    cal = _pick_task_calendar()
    base = NC_BASE_URL + cal if cal.startswith("/") else cal
    uid = f"jarvis-rem-{int(datetime.datetime.utcnow().timestamp())}-{uuid.uuid4().hex[:8]}@jarvis"
    due = due_dt.strftime("%Y%m%dT%H%M%S")                 # floating local time
    stamp = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    summary = _ics_escape(_clean(summary).replace("\n", " "))
    ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//JARVIS//EN\r\n"
           "BEGIN:VTODO\r\n"
           f"UID:{uid}\r\nDTSTAMP:{stamp}\r\n"
           f"SUMMARY:{summary}\r\n"
           f"DUE:{due}\r\n"
           "STATUS:NEEDS-ACTION\r\n"
           + (f"PRIORITY:{priority}\r\n" if priority else "")
           + "BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER;VALUE=DURATION:PT0S\r\n"
           f"DESCRIPTION:{summary}\r\nEND:VALARM\r\n"
           "END:VTODO\r\nEND:VCALENDAR\r\n")
    url = base.rstrip("/") + f"/{uid}.ics"
    r = requests.put(url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                     headers={"Content-Type": "text/calendar; charset=utf-8"}, data=ics)
    r.raise_for_status()
    return {"summary": summary, "due": due_dt,
            "url": f"{NC_PUBLIC_URL}/apps/tasks"}


# ============================================================ FILES (WebDAV + OCS search)
_JUNK_PATH_PARTS = (
    "/files_versions/", "/files_trashbin/", "/appdata_", "/__macosx/",
    "/site-packages/", "/node_modules/", "/.git/", "/.venv/", "/venv/",
    "/.cache", "/program files/", "/lib/zi/",
)
_SEARCH_STOPWORDS = {
    "a", "an", "the", "my", "any", "some", "all", "for", "of", "in", "on", "at",
    "to", "from", "into", "with", "by", "or", "and", "is", "are", "was", "that",
    "this", "which", "named", "called", "titled", "file", "files", "folder",
    "folders", "directory", "document", "documents", "pdf", "pdfs", "doc", "docx",
    "xls", "xlsx", "ppt", "pptx", "nextcloud", "cloud", "hdd", "drive", "storage",
    "local", "server",
}


def _public_file_url(link: str, file_id: str = "") -> str:
    """Ensure file links always use NC_PUBLIC_URL (e.g. https://cloud.example.com)
    instead of a raw LAN IP like https://192.168.1.20:8081 that fails TLS or remote access."""
    pub = (NC_PUBLIC_URL or NC_BASE_URL).rstrip("/")
    if file_id:
        return f"{pub}/f/{quote(str(file_id), safe='')}"
    link = (link or "").strip()
    if not link:
        return f"{pub}/apps/files"
    if link.startswith("/"):
        return pub + link
    try:
        pu = urlparse(link)
        bu = urlparse(NC_BASE_URL)
        if pu.hostname and bu.hostname and pu.hostname == bu.hostname:
            tail = pu.path + (f"?{pu.query}" if pu.query else "") + (f"#{pu.fragment}" if pu.fragment else "")
            return pub + tail
        if re.match(r"^/f/\d+", pu.path or ""):
            return pub + pu.path
    except Exception:
        pass
    return link


def _is_junk_nc_entry(name: str, path: str) -> bool:
    nm = (name or "").strip()
    if not nm or nm.startswith("._") or nm == ".DS_Store" or nm == "__MACOSX":
        return True
    pl = ("/" + (path or "").lower().strip("/") + "/")
    return any(jp in pl for jp in _JUNK_PATH_PARTS)


def _strip_storage_tail(query: str) -> str:
    """Strip trailing 'in my nextcloud files / in HDD / on my drive' phrases."""
    q = (query or "").strip(" ?.!\"'")
    pat = re.compile(
        r"\s+\b(?:in|on|from|inside|within|under|across)\s+"
        r"(?:my\s+|the\s+)?(?:nextcloud|cloud|hdd|hard\s*drive|drive|storage|local)"
        r"(?:\s+(?:files?|folders?|documents?|storage|drive))?\s*$"
        r"|\s+\b(?:in|on|from|inside|within|under|across)\s+"
        r"(?:my\s+|the\s+)?(?:files?|folders?|documents?|storage|drive)\s*$",
        re.I,
    )
    prev = None
    while prev != q:
        prev = q
        q = pat.sub("", q).strip(" ?.!\"'")
    return q


def _dav_search_files(patterns: list, ext: str = "", kind: str = "file", nresults: int = 120) -> list:
    """Query Nextcloud's oc_filecache directly via WebDAV SEARCH (/remote.php/dav/).
    Unlike the OCS search box API (which caps at 25 total rows before extension
    filtering), WebDAV SEARCH filters by extension/folder in SQL and returns file IDs."""
    pats = [p.strip() for p in patterns if p and p.strip()]
    if not pats:
        return []

    def _xml_esc(s: str) -> str:
        return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                 .replace('"', "&quot;").replace("'", "&apos;"))

    like_clauses = [
        f"<d:like><d:prop><d:displayname/></d:prop><d:literal>%{_xml_esc(p)}%</d:literal></d:like>"
        for p in pats[:8]
    ]
    where_inner = like_clauses[0] if len(like_clauses) == 1 else ("<d:or>" + "".join(like_clauses) + "</d:or>")

    and_parts = [where_inner]
    clean_ext = re.sub(r"[^a-z0-9]", "", (ext or "").lower().lstrip("."))
    if clean_ext and kind != "folder":
        if clean_ext == "pdf":
            and_parts.append(
                "<d:or>"
                "<d:eq><d:prop><d:getcontenttype/></d:prop><d:literal>application/pdf</d:literal></d:eq>"
                f"<d:like><d:prop><d:displayname/></d:prop><d:literal>%.pdf</d:literal></d:like>"
                f"<d:like><d:prop><d:displayname/></d:prop><d:literal>%.PDF</d:literal></d:like>"
                "</d:or>"
            )
        else:
            and_parts.append(
                "<d:or>"
                f"<d:like><d:prop><d:displayname/></d:prop><d:literal>%.{_xml_esc(clean_ext)}</d:literal></d:like>"
                f"<d:like><d:prop><d:displayname/></d:prop><d:literal>%.{_xml_esc(clean_ext.upper())}</d:literal></d:like>"
                "</d:or>"
            )
    elif kind == "folder":
        and_parts.append("<d:is-collection/>")

    where_xml = and_parts[0] if len(and_parts) == 1 else ("<d:and>" + "".join(and_parts) + "</d:and>")
    xml_body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<d:searchrequest xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
        '<d:basicsearch>'
        '<d:select><d:prop><oc:fileid/><d:displayname/><d:getcontenttype/><d:resourcetype/></d:prop></d:select>'
        f'<d:from><d:scope><d:href>/files/{_xml_esc(NC_USER)}</d:href><d:depth>infinity</d:depth></d:scope></d:from>'
        f'<d:where>{where_xml}</d:where>'
        f'<d:limit><d:nresults>{int(nresults)}</d:nresults></d:limit>'
        '</d:basicsearch></d:searchrequest>'
    )
    r = requests.request(
        "SEARCH", f"{NC_BASE_URL}/remote.php/dav/", auth=_auth(),
        timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
        headers={"Content-Type": "text/xml; charset=utf-8"},
        data=xml_body.encode("utf-8"),
    )
    if r.status_code >= 400:
        return []

    prefix = f"/remote.php/dav/files/{NC_USER}/"
    hits = []
    for block in re.split(r"(?i)<(?:\w+:)?response[\s>]", r.text)[1:]:
        hm = re.search(r"(?i)<(?:\w+:)?href>([^<]+)</(?:\w+:)?href>", block)
        fm = re.search(r"(?i)<(?:\w+:)?fileid>([^<]+)</(?:\w+:)?fileid>", block)
        dm = re.search(r"(?i)<(?:\w+:)?displayname>([^<]*)</(?:\w+:)?displayname>", block)
        is_col = bool(re.search(r"(?i)<(?:\w+:)?collection\s*/?>", block))
        if kind == "folder" and not is_col:
            continue
        if kind in ("file", "document") and is_col:
            continue
        raw_href = unquote(html.unescape(hm.group(1).strip())) if hm else ""
        rel_path = raw_href[len(prefix):] if raw_href.startswith(prefix) else raw_href.lstrip("/")
        rel_clean = rel_path.rstrip("/")
        name = _clean(dm.group(1)) if (dm and dm.group(1).strip()) else (rel_clean.rsplit("/", 1)[-1] if rel_clean else "")
        parent = rel_clean.rsplit("/", 1)[0] if "/" in rel_clean else ""
        fid = _clean(fm.group(1)) if fm else ""
        if _is_junk_nc_entry(name, parent):
            continue
        hits.append({
            "name": name,
            "path": parent,
            "url": _public_file_url("", file_id=fid),
            "fileid": fid,
        })
    return hits


def _ocs_search_files_single(term: str, limit: int = 25) -> list:
    url = f"{NC_BASE_URL}/ocs/v2.php/search/providers/files/search"
    r = requests.get(url, auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                     headers={"OCS-APIRequest": "true", "Accept": "application/json"},
                     params={"term": term, "limit": limit})
    r.raise_for_status()
    data = r.json()
    entries = (((data or {}).get("ocs") or {}).get("data") or {}).get("entries") or []
    out = []
    for e in entries[:limit]:
        name = _clean(e.get("title") or "")
        sub = _clean(e.get("subline") or "")
        if sub.lower().startswith("in "):
            sub = sub[3:].strip()
        if _is_junk_nc_entry(name, sub):
            continue
        raw_link = e.get("resourceUrl") or ""
        fid_m = re.search(r"/f/(\d+)", raw_link)
        fid = fid_m.group(1) if fid_m else ""
        out.append({
            "name": name,
            "path": sub,
            "url": _public_file_url(raw_link, file_id=fid),
            "fileid": fid,
        })
    return out


def search_files(query, limit=10, ext="", kind="file"):
    """Search Nextcloud files using WebDAV SEARCH (for accurate extension/folder
    filtering and multi-term queries) plus the OCS unified search provider."""
    cleaned_q = _strip_storage_tail(query) or (query or "").strip()
    if not cleaned_q:
        return []

    clean_ext = re.sub(r"[^a-z0-9]", "", (ext or "").lower().lstrip("."))

    # Split "A or B" alternatives (e.g. "COI or certificate of insurance")
    alts = [a.strip(" ?.!\"'") for a in re.split(r"\s+\bor\b\s+|,\s*", cleaned_q, flags=re.I) if a.strip(" ?.!\"'")]
    if not alts:
        alts = [cleaned_q]

    # Meaningful content words (>=2 chars for uppercase acronyms like COS, else >=3 chars)
    raw_words = re.findall(r"[A-Za-z0-9]+", cleaned_q)
    keywords = []
    short_acronyms = set()
    for w in raw_words:
        wl = w.lower()
        if wl in _SEARCH_STOPWORDS:
            continue
        if len(w) <= 3:
            if w.isupper() and len(w) >= 2:
                short_acronyms.add(wl)
                keywords.append(wl)
            elif len(w) == 3 and len(alts) == 1 and len(raw_words) == 1:
                short_acronyms.add(wl)
                keywords.append(wl)
        else:
            keywords.append(wl)
    # Preserve order, deduplicate
    seen_kw = set()
    keywords = [k for k in keywords if not (k in seen_kw or seen_kw.add(k))]

    candidates = []
    dav_ok = False
    # Run exact-phrase + per-keyword WebDAV queries IN PARALLEL (~6s total instead
    # of N*6s serial), while giving each keyword its own SQL LIMIT so a frequent
    # word ('certificate') cannot crowd out a specific word ('insurance').
    phrase_pats = []
    for a in alts:
        if a.lower() not in [p.lower() for p in phrase_pats]:
            phrase_pats.append(a)
        if " " in a:
            u = re.sub(r"\s+", "_", a)
            if u.lower() not in [p.lower() for p in phrase_pats]:
                phrase_pats.append(u)

    dav_batches = [(phrase_pats, 100)]
    for kw in keywords[:4]:
        if kw in [p.lower() for p in phrase_pats] and len(phrase_pats) == 1:
            continue
        pats = [f"{kw}.", f"_{kw}", f"-{kw}", f"{kw} "] if kw in short_acronyms else [kw]
        dav_batches.append((pats, 80))

    import concurrent.futures as _cf
    with _cf.ThreadPoolExecutor(max_workers=min(4, len(dav_batches))) as pool:
        futs = [pool.submit(_dav_search_files, b_pats, clean_ext, kind, b_lim)
                for b_pats, b_lim in dav_batches if b_pats]
        for fut in futs:
            try:
                candidates.extend(fut.result())
                dav_ok = True
            except Exception:
                continue

    # 3) Fall back to OCS unified search ONLY when WebDAV returned nothing or failed
    #    (OCS search scans providers serially and takes ~8-10s per call on large HDDs)
    if not candidates or not dav_ok:
        ocs_terms = alts[:2] + [k for k in keywords if k not in [a.lower() for a in alts[:2]]][:1]
        for term in ocs_terms[:2]:
            try:
                ocs_hits = _ocs_search_files_single(term, limit=25)
                if clean_ext and kind != "folder":
                    ocs_hits = [h for h in ocs_hits if h["name"].lower().endswith("." + clean_ext)]
                candidates.extend(ocs_hits)
            except Exception:
                continue

    # Deduplicate and IDF-score hits so rare/specific terms ('insurance') outrank generic ones ('certificate')
    import math as _math
    merged = {}
    for h in candidates:
        key = h.get("fileid") or f"{h['name'].lower()}::{h['path'].lower()}"
        if key not in merged:
            merged[key] = h

    all_items = list(merged.values())
    n_docs = max(1, len(all_items))
    kw_df = {}
    for kw in keywords:
        cnt = 0
        for h in all_items:
            sl = (h["name"].rsplit(".", 1)[0] if "." in h["name"] else h["name"]).lower()
            if kw in short_acronyms:
                if re.search(rf"(?:^|[\s_.\-()\[\]]){re.escape(kw)}(?:$|[\s_.\-()\[\]])", sl):
                    cnt += 1
            elif kw in sl or kw in (h.get("path") or "").lower():
                cnt += 1
        kw_df[kw] = max(1, cnt)

    scored = []
    non_acronym_kws = [k for k in keywords if k not in short_acronyms]
    for h in all_items:
        nm_low = h["name"].lower()
        stem_low = nm_low.rsplit(".", 1)[0] if "." in nm_low else nm_low
        path_low = (h.get("path") or "").lower()
        sc = 0.0

        # Exact alternative phrase match in filename
        for a in alts:
            al = a.lower()
            if not al:
                continue
            if al in short_acronyms:
                if re.search(rf"(?:^|[\s_.\-()\[\]]){re.escape(al)}(?:$|[\s_.\-()\[\]])", stem_low):
                    sc += 5.0
            else:
                norm_al = re.sub(r"[\s_\-]+", " ", al)
                norm_nm = re.sub(r"[\s_\-]+", " ", stem_low)
                if norm_al in norm_nm:
                    sc += 5.0

        # Individual keyword hits weighted by IDF (rare words score higher)
        kw_hits = 0
        for kw in keywords:
            idf = 1.0 + _math.log((n_docs + 1) / (kw_df.get(kw, 1) + 0.5))
            if kw in short_acronyms:
                if re.search(rf"(?:^|[\s_.\-()\[\]]){re.escape(kw)}(?:$|[\s_.\-()\[\]])", stem_low):
                    sc += 2.0 * idf
                    kw_hits += 1
            else:
                if kw in stem_low:
                    sc += 1.5 * idf
                    kw_hits += 1
                elif kw in path_low:
                    sc += 0.35 * idf

        if sc <= 0.0:
            continue
        if non_acronym_kws and kw_hits == 0 and sc < 1.0:
            continue

        if any(b and b in path_low for b in (os.getenv("NC_LESS_LIKELY") or "backup").lower().split(",")):          # folders whose files are seldom meant
            sc -= 0.25
        if any(g in path_low for g in ("document", "passport")):
            sc += 0.15

        scored.append((sc, h))

    scored.sort(key=lambda x: (-x[0], len(x[1].get("path") or ""), x[1]["name"].lower()))
    return [{k: v for k, v in h.items() if k != "fileid"} for _, h in scored[:limit]]


def files_configured() -> bool:
    return nc_configured()


# ====================================================== FILE CONTENT SEARCH
# Search INSIDE documents (PDF / DOCX / TXT ...) stored in Nextcloud. Nextcloud's
# own search only indexes filenames unless the fulltextsearch app + Elasticsearch
# is installed, so we list candidate files via WebDAV SEARCH, download them,
# extract their text and grep it. Extracted text is cached in SQLite keyed by
# fileid + etag, so only new/changed files are downloaded on later searches.
#
# Env knobs:
#   NC_CONTENT_CACHE_PATH      sqlite cache file (default <tmp>/nc_content_cache.sqlite)
#   NC_CONTENT_MAX_FILES       max files scanned per search (default 3000, newest first)
#   NC_CONTENT_MAX_MB          skip files bigger than this (default 40)
#   NC_CONTENT_TIME_BUDGET     seconds before returning partial results (default 150)
#   NC_CONTENT_WORKERS         parallel downloads (default 6)
#   NC_CONTENT_OCR             auto (default: OCR scanned PDFs when tesseract is installed) | 1 | 0
#   NC_CONTENT_OCR_MAX_PAGES   pages OCR'd per scanned PDF (default 6)

import sqlite3 as _sqlite3
import tempfile as _tempfile
import threading as _threading
import time as _time
import io as _io

_CONTENT_DB_LOCK = _threading.Lock()

# MuPDF prints non-fatal parser warnings for slightly malformed PDFs (e.g.
# "No default Layer config", "cmsOpenProfileFromMem failed" for a broken ICC
# colour profile) straight to stderr. Text extraction still succeeds, so keep
# them out of the server log.
try:
    import fitz as _fitz
    _fitz.TOOLS.mupdf_display_errors(False)
    _fitz.TOOLS.mupdf_display_warnings(False)
except Exception:
    pass
_CONTENT_TEXT_EXTS = ("txt", "md", "csv", "log", "json", "xml", "html", "htm", "rtf")
CONTENT_SEARCHABLE_EXTS = ("pdf", "docx", "xlsx", "pptx", "odt") + _CONTENT_TEXT_EXTS


def _content_cfg(name, default):
    try:
        return type(default)(os.getenv(name) or default)
    except Exception:
        return default


def _content_db():
    path = os.getenv("NC_CONTENT_CACHE_PATH") or os.path.join(_tempfile.gettempdir(), "nc_content_cache.sqlite")
    con = _sqlite3.connect(path, timeout=30)
    con.execute("CREATE TABLE IF NOT EXISTS content (fileid TEXT PRIMARY KEY, etag TEXT, "
                "path TEXT, text TEXT, ts REAL)")
    return con


def ocr_enabled() -> bool:
    """NC_CONTENT_OCR: 'auto' (default) = on when tesseract + pytesseract exist; 1/0 force."""
    mode = (os.getenv("NC_CONTENT_OCR") or "auto").strip().lower()
    if mode in ("0", "false", "no", "off"):
        return False
    try:
        import shutil
        import pytesseract  # noqa: F401
        import fitz          # noqa: F401
        return bool(shutil.which("tesseract"))
    except Exception:
        return False


def _content_cache_get(fileid, etag):
    """Cached text, or None on a miss. Cache rows store etag, or etag+'|ocr' when
    OCR was attempted — so files cached EMPTY before OCR existed get re-processed
    once OCR becomes available, but are never re-OCR'd on every search."""
    if not fileid:
        return None
    with _CONTENT_DB_LOCK:
        con = _content_db()
        try:
            row = con.execute("SELECT etag, text FROM content WHERE fileid=?", (fileid,)).fetchone()
        finally:
            con.close()
    if not row:
        return None
    stored, text = (row[0] or ""), (row[1] or "")
    base = stored[:-4] if stored.endswith("|ocr") else stored
    if base != (etag or ""):
        return None
    if not text.strip() and not stored.endswith("|ocr") and ocr_enabled():
        return None
    return text


def _content_cache_put(fileid, etag, path, text):
    if not fileid:
        return
    with _CONTENT_DB_LOCK:
        con = _content_db()
        try:
            con.execute("INSERT OR REPLACE INTO content (fileid, etag, path, text, ts) VALUES (?,?,?,?,?)",
                        (fileid, etag or "", path, text or "", _time.time()))
            con.commit()
        finally:
            con.close()


def _xml_escape(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def list_files_for_content(exts=("pdf",), name_query: str = "", folder: str = "", nresults: int = 5000) -> list:
    """List files of the given extensions (newest first) via WebDAV SEARCH.
    One query PER extension: a single OR'd query across several extensions was
    observed to return an incomplete set from Nextcloud. Results are merged,
    de-duplicated by fileid and sorted newest-first."""
    exts = [re.sub(r"[^a-z0-9]", "", (e or "").lower()) for e in (exts or [])]
    exts = list(dict.fromkeys(e for e in exts if e)) or ["pdf"]
    merged = {}
    for e in exts:
        for f in _list_files_one_ext(e, name_query, folder, nresults):
            merged.setdefault(f["fileid"] or f["rel"], f)
    return sorted(merged.values(), key=lambda f: -f.get("mtime", 0))


def _list_files_one_ext(ext: str, name_query: str, folder: str, nresults: int) -> list:
    exts = [ext]
    ext_clauses = []
    for e in exts:
        if e == "pdf":
            ext_clauses.append("<d:eq><d:prop><d:getcontenttype/></d:prop>"
                               "<d:literal>application/pdf</d:literal></d:eq>")
        for v in {e, e.upper()}:
            ext_clauses.append(f"<d:like><d:prop><d:displayname/></d:prop>"
                               f"<d:literal>%.{_xml_escape(v)}</d:literal></d:like>")
    where = ext_clauses[0] if len(ext_clauses) == 1 else "<d:or>" + "".join(ext_clauses) + "</d:or>"
    nq = (name_query or "").strip()
    if nq:
        where = (f"<d:and>{where}<d:like><d:prop><d:displayname/></d:prop>"
                 f"<d:literal>%{_xml_escape(nq)}%</d:literal></d:like></d:and>")
    scope = f"/files/{NC_USER}"
    fold = (folder or "").strip().strip("/")
    if fold:
        scope += "/" + fold
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<d:searchrequest xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
        '<d:basicsearch>'
        '<d:select><d:prop><oc:fileid/><d:displayname/><d:getetag/><d:getcontentlength/>'
        '<d:getlastmodified/><d:resourcetype/></d:prop></d:select>'
        f'<d:from><d:scope><d:href>{_xml_escape(scope)}</d:href><d:depth>infinity</d:depth></d:scope></d:from>'
        f'<d:where>{where}</d:where>'
        '<d:orderby><d:order><d:prop><d:getlastmodified/></d:prop><d:descending/></d:order></d:orderby>'
        f'<d:limit><d:nresults>{int(nresults)}</d:nresults></d:limit>'
        '</d:basicsearch></d:searchrequest>'
    )
    r = requests.request("SEARCH", f"{NC_BASE_URL}/remote.php/dav/", auth=_auth(),
                         timeout=max(NC_TIMEOUT, 60), verify=NC_VERIFY_SSL,
                         headers={"Content-Type": "text/xml; charset=utf-8"},
                         data=body.encode("utf-8"))
    r.raise_for_status()
    prefix = f"/remote.php/dav/files/{NC_USER}/"
    out = []
    for block in re.split(r"(?i)<(?:\w+:)?response[\s>]", r.text)[1:]:
        if re.search(r"(?i)<(?:\w+:)?collection\s*/?>", block):
            continue
        def _tag(t):
            m = re.search(rf"(?i)<(?:\w+:)?{t}>([^<]*)</(?:\w+:)?{t}>", block)
            return html.unescape(m.group(1).strip()) if m else ""
        href = unquote(_tag("href"))
        rel = href[len(prefix):] if href.startswith(prefix) else href.lstrip("/")
        name = _clean(_tag("displayname")) or rel.rsplit("/", 1)[-1]
        parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
        if _is_junk_nc_entry(name, parent):
            continue
        if rel.startswith((os.getenv("NC_MEETINGS_DIR") or "Jarvis meetings").strip("/") + "/"):
            continue                          # meeting transcripts stay out of content search: a cloud chat could quote them
        if re.search(r"(?i)(^|/)(\.trash[^/]*|\$recycle\.bin|\.recycle)(/|$)", rel):
            continue
        if not name.lower().endswith(tuple("." + e for e in exts)):
            continue
        try:
            size = int(_tag("getcontentlength") or 0)
        except ValueError:
            size = 0
        fid = _clean(_tag("fileid"))
        try:
            from email.utils import parsedate_to_datetime
            mtime = parsedate_to_datetime(_tag("getlastmodified")).timestamp()
        except Exception:
            mtime = 0
        out.append({"name": name, "path": parent, "rel": rel, "fileid": fid,
                    "etag": _tag("getetag").strip('"'), "size": size, "mtime": mtime,
                    "url": _public_file_url("", file_id=fid)})
    return out


def download_file(rel_path: str, retries: int = 3) -> bytes:
    url = f"{NC_BASE_URL}/remote.php/dav/files/{quote(NC_USER, safe='')}/{quote(rel_path.lstrip('/'))}"
    last = None
    for attempt in range(retries):
        try:
            r = requests.get(url, auth=_auth(), timeout=max(NC_TIMEOUT, 120), verify=NC_VERIFY_SSL)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r.content
        except Exception as e:
            last = e
            _time.sleep(1.5 * (attempt + 1))
    raise last


def _ocr_pdf(raw: bytes, max_pages: int = None) -> str:
    """Best-effort OCR for scanned PDFs (needs PyMuPDF + pytesseract + tesseract binary)."""
    try:
        import fitz
        import pytesseract
        from PIL import Image
    except Exception:
        return ""
    max_pages = max_pages or int(_content_cfg("NC_CONTENT_OCR_MAX_PAGES", 6))
    out = []
    try:
        doc = fitz.open(stream=raw, filetype="pdf")
        for i in range(min(len(doc), max_pages)):
            pix = doc.load_page(i).get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            img = Image.open(_io.BytesIO(pix.tobytes("png")))
            out.append(pytesseract.image_to_string(img) or "")
    except Exception:
        return ""
    return "\n".join(out)


def extract_text_from_bytes(raw: bytes, name: str) -> str:
    """Plain-text extraction for common document types. Returns '' when unsupported."""
    ext = (name.rsplit(".", 1)[-1] if "." in name else "").lower()
    try:
        if ext == "pdf":
            txt = ""
            try:
                import fitz                    # PyMuPDF: faster + better layout than pypdf
                doc = fitz.open(stream=raw, filetype="pdf")
                txt = "\n".join(p.get_text() or "" for p in doc)
            except Exception:
                from pypdf import PdfReader
                rd = PdfReader(_io.BytesIO(raw))
                txt = "\n".join((p.extract_text() or "") for p in rd.pages)
            if not txt.strip() and ocr_enabled():
                txt = _ocr_pdf(raw)
            return txt
        if ext == "docx":
            import docx as _docx
            d = _docx.Document(_io.BytesIO(raw))
            parts = [p.text for p in d.paragraphs]
            for t in d.tables:
                for row in t.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            return "\n".join(parts)
        if ext == "xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(_io.BytesIO(raw), read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    vals = [str(v) for v in row if v is not None]
                    if vals:
                        parts.append(" | ".join(vals))
            return "\n".join(parts)
        if ext in ("pptx", "odt"):
            import zipfile
            z = zipfile.ZipFile(_io.BytesIO(raw))
            xml_names = ([n for n in z.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")]
                         if ext == "pptx" else ["content.xml"])
            parts = []
            for n in xml_names:
                try:
                    parts.append(re.sub(r"<[^>]+>", " ", z.read(n).decode("utf-8", "ignore")))
                except KeyError:
                    pass
            return html.unescape("\n".join(parts))
        if ext in _CONTENT_TEXT_EXTS:
            return raw.decode("utf-8", errors="ignore")
    except Exception:
        return ""
    return ""


def _norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _term_regex(term: str):
    """Whitespace/hyphen-tolerant, case-insensitive regex for a search term
    ('tax code' also matches 'tax\\ncode' or 'tax-code' as PDFs often split lines)."""
    words = [re.escape(w) for w in re.split(r"[\s\-_]+", term.strip()) if w]
    if not words:
        return None
    pat = r"[\s\-_:]*".join(words)
    # word boundaries for alphanumeric edges so '1234' doesn't hit '512340'
    if re.match(r"\w", term.strip()):
        pat = r"(?<![A-Za-z0-9])" + pat
    if re.search(r"\w$", term.strip()):
        pat = pat + r"(?![A-Za-z0-9])"
    return re.compile(pat, re.I)


def _snippet(text: str, m, width: int = 90) -> str:
    a = max(0, m.start() - width)
    b = min(len(text), m.end() + width)
    return ("…" if a > 0 else "") + _norm_space(text[a:b]) + ("…" if b < len(text) else "")


_INDEX_STATE = {"running": False, "done": 0, "total": 0, "started": 0.0, "finished": 0.0}


def index_status() -> dict:
    return dict(_INDEX_STATE)


def warm_content_index(exts=("pdf", "docx", "txt", "md"), delay: float = 60.0):
    """Background pre-indexer: extract (and OCR) every searchable document once so
    later content searches are served from the cache. Safe to call repeatedly."""
    if _INDEX_STATE["running"] or not nc_configured():
        return
    _INDEX_STATE.update(running=True, done=0, total=0, started=_time.time(), finished=0.0)
    try:
        _time.sleep(delay)                    # let the server finish booting first
        files = list_files_for_content(exts, nresults=int(_content_cfg("NC_CONTENT_MAX_FILES", 3000)))
        max_bytes = int(_content_cfg("NC_CONTENT_MAX_MB", 40)) * 1024 * 1024
        todo = [f for f in files if (not f["size"] or f["size"] <= max_bytes)
                and _content_cache_get(f["fileid"], f["etag"]) is None]
        _INDEX_STATE["total"] = len(todo)
        print(f"[ContentIndex] {len(todo)} of {len(files)} document(s) need indexing "
              f"(OCR {'on' if ocr_enabled() else 'off'})")
        for f in todo:                        # one at a time: keep CPU free for chat
            for _ in range(20):               # wait (10 min at most) while the server is busy
                if os.getloadavg()[0] < (os.cpu_count() or 4):
                    break
                _time.sleep(30)
            _t0 = _time.time()
            try:
                raw = download_file(f["rel"])
                txt = extract_text_from_bytes(raw, f["name"])
                ocr_tried = f["name"].lower().endswith(".pdf") and ocr_enabled()
                _content_cache_put(f["fileid"], (f["etag"] or "") + ("|ocr" if ocr_tried else ""), f["rel"], txt)
            except Exception as e:
                print(f"[ContentIndex] {f['name']}: {str(e)[:100]}")
            _INDEX_STATE["done"] += 1
            _time.sleep(min(120, max(4, 4 * (_time.time() - _t0))))   # rest: work at most 1/5 of the time
        print(f"[ContentIndex] finished in {_time.time() - _INDEX_STATE['started']:.0f}s")
    except Exception as e:
        print(f"[ContentIndex] failed: {e}")
    finally:
        _INDEX_STATE.update(running=False, finished=_time.time())


def search_file_contents(terms, exts=("pdf",), match: str = "all", name_query: str = "",
                         folder: str = "", max_files: int = None, progress=None) -> dict:
    """Find documents whose TEXT contains the given terms.

    terms: list of strings (phrases). match: 'all' (every term) or 'any'.
    Returns {"hits": [{name, path, url, snippets:[...], matched:[...]}],
             "scanned": n, "candidates": n, "skipped": n, "truncated": bool,
             "no_text": [names of files with no extractable text]}"""
    terms = [t.strip() for t in (terms or []) if t and t.strip()]
    regs = [(t, _term_regex(t)) for t in terms]
    regs = [(t, r) for t, r in regs if r is not None]
    if not regs:
        return {"hits": [], "scanned": 0, "candidates": 0, "skipped": 0, "truncated": False, "no_text": []}

    max_files = int(max_files or _content_cfg("NC_CONTENT_MAX_FILES", 3000))
    max_bytes = int(_content_cfg("NC_CONTENT_MAX_MB", 40)) * 1024 * 1024
    budget = float(_content_cfg("NC_CONTENT_TIME_BUDGET", 150))
    workers = int(_content_cfg("NC_CONTENT_WORKERS", 6))

    files = list_files_for_content(exts, name_query=name_query, folder=folder)
    truncated = len(files) > max_files          # counted AFTER junk/trash filtering
    files = files[:max_files]
    t0 = _time.time()

    def _text_for(f):
        """Returns (file, text, skip_reason) — skip_reason is None when read."""
        cached = _content_cache_get(f["fileid"], f["etag"])
        if cached is not None:
            return f, cached, None
        if f["size"] and f["size"] > max_bytes:
            return f, None, "too_large"
        if _time.time() - t0 > budget:
            return f, None, "time_limit"
        try:
            raw = download_file(f["rel"])
        except Exception:
            return f, None, "download_error"
        txt = extract_text_from_bytes(raw, f["name"])
        ocr_tried = f["name"].lower().endswith(".pdf") and ocr_enabled()
        _content_cache_put(f["fileid"], (f["etag"] or "") + ("|ocr" if ocr_tried else ""), f["rel"], txt)
        return f, txt, None

    hits, no_text = [], []
    scanned = skipped = 0
    skip_reasons = {"too_large": 0, "time_limit": 0, "download_error": 0}
    import concurrent.futures as _cf
    with _cf.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(_text_for, f) for f in files]
        for i, fut in enumerate(_cf.as_completed(futs), 1):
            try:
                f, txt, reason = fut.result()
            except Exception:
                f, txt, reason = None, None, "download_error"
            if reason or txt is None:
                skipped += 1
                skip_reasons[reason or "download_error"] += 1
                continue
            scanned += 1
            if progress:
                try:
                    progress(i, len(files))
                except Exception:
                    pass
            if not txt.strip():
                no_text.append(f["name"])
                continue
            found = []
            for t, rx in regs:
                m = rx.search(txt)
                if m:
                    found.append((t, m))
            ok = (len(found) == len(regs)) if match == "all" else bool(found)
            if ok:
                hits.append({"name": f["name"], "path": f["path"], "url": f["url"],
                             "matched": [t for t, _ in found],
                             "snippets": [_snippet(txt, m) for _, m in found[:3]]})

    hits.sort(key=lambda h: (-len(h["matched"]), h["name"].lower()))
    return {"hits": hits, "scanned": scanned, "candidates": len(files), "skipped": skipped,
            "skip_reasons": skip_reasons, "max_mb": max_bytes // (1024 * 1024),
            "truncated": truncated, "no_text": no_text}


# ====================================================== AI BRIDGE (TaskProcessing)
# Nextcloud 30+ exposes an OCS TaskProcessing API. Scheduling a task here runs it
# INSIDE Nextcloud with Nextcloud's own AI providers and its own file index — so
# JARVIS can borrow Eva/Assistant/Context-Chat capabilities (RAG over your files,
# the context agent that can act on Nextcloud) instead of duplicating them.
#   GET  /ocs/v2.php/taskprocessing/tasktypes   -> what this server can do
#   POST /ocs/v2.php/taskprocessing/schedule    -> start a task
#   GET  /ocs/v2.php/taskprocessing/task/{id}   -> poll until finished
_TP = "/ocs/v2.php/taskprocessing"
_OCS_HEADERS = {"OCS-APIRequest": "true", "Accept": "application/json"}

# Preference order: an agent that can ACT on Nextcloud, then RAG over files,
# then plain chat, then generic text-to-text.
_TASK_PREFERENCE = [
    "core:contextagent:interaction",
    "core:multimodal:contextagent:interaction",
    "context_chat:context_chat",
    "core:text2text:chat",
    "core:text2text",
]

def task_types():
    """Map of task-type id -> name, as this Nextcloud actually supports."""
    r = requests.get(f"{NC_BASE_URL}{_TP}/tasktypes", auth=_auth(),
                     timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL, headers=_OCS_HEADERS)
    r.raise_for_status()
    types = (((r.json() or {}).get("ocs") or {}).get("data") or {}).get("types") or {}
    out = {}
    for k, v in (types.items() if isinstance(types, dict) else []):
        out[k] = (v or {}).get("name") if isinstance(v, dict) else str(v)
    return out

def pick_task_type(available=None, prefer=None):
    """Choose the most capable available task type."""
    avail = available if available is not None else task_types()
    if prefer and prefer in avail:
        return prefer
    for t in _TASK_PREFERENCE:
        if t in avail:
            return t
    # fall back to anything that looks like text-to-text
    for k in avail:
        if "text2text" in k:
            return k
    return None

def _input_shape(task_type, prompt):
    """Different task types take different input shapes."""
    if "contextagent" in task_type:
        return {"input": prompt, "confirmation": 0, "conversation_token": ""}
    if task_type.endswith(":chat") or "context_chat" in task_type:
        return {"input": prompt, "system_prompt": "", "history": []}
    return {"input": prompt}

def _extract_output(task):
    out = (task or {}).get("output") or {}
    if isinstance(out, dict):
        for key in ("output", "message", "text", "answer"):
            v = out.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
        # some agents return a list of messages
        for v in out.values():
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""

def ask(prompt, prefer=None, timeout=180, poll=2.0):
    """Ask Nextcloud's AI (Eva / Assistant / Context Chat) and wait for the answer.
    Returns (answer:str, task_type:str). Raises on hard failure."""
    import time as _t
    avail = task_types()
    if not avail:
        raise RuntimeError("Nextcloud reports no AI task types (is an AI provider configured?)")
    ttype = pick_task_type(avail, prefer)
    if not ttype:
        raise RuntimeError(f"no usable task type; available: {list(avail)[:8]}")

    payload = {"input": _input_shape(ttype, prompt), "type": ttype,
               "appId": "jarvis", "customId": f"jarvis-{int(_t.time())}"}
    r = requests.post(f"{NC_BASE_URL}{_TP}/schedule", auth=_auth(), timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL,
                      headers={**_OCS_HEADERS, "Content-Type": "application/json"},
                      data=json.dumps(payload))
    if r.status_code >= 400:
        raise RuntimeError(f"schedule failed HTTP {r.status_code}: {r.text[:200]}")
    task = (((r.json() or {}).get("ocs") or {}).get("data") or {}).get("task") or {}
    tid = task.get("id")
    if not tid:
        raise RuntimeError(f"no task id returned: {str(task)[:200]}")

    # poll — status: 1 scheduled, 2 running, 3 successful, 4 failed, 5 cancelled
    deadline = _t.time() + timeout
    while _t.time() < deadline:
        _t.sleep(poll)
        g = requests.get(f"{NC_BASE_URL}{_TP}/task/{tid}", auth=_auth(),
                         timeout=NC_TIMEOUT, verify=NC_VERIFY_SSL, headers=_OCS_HEADERS)
        if g.status_code >= 400:
            continue
        t = (((g.json() or {}).get("ocs") or {}).get("data") or {}).get("task") or {}
        status = t.get("status")
        ans = _extract_output(t)
        if ans:
            return ans, ttype
        if status in (4, 5, "STATUS_FAILED", "STATUS_CANCELLED"):
            raise RuntimeError(f"task {tid} ended with status {status}: {str(t.get('errorMessage'))[:160]}")
    raise TimeoutError(f"Nextcloud AI task {tid} did not finish within {timeout}s")


# ============================================================ MAIL (IMAP)
def mail_configured() -> bool:
    return bool(NC_IMAP_HOST and NC_IMAP_USER and NC_IMAP_PASSWORD)

def _imap():
    m = imaplib.IMAP4_SSL(NC_IMAP_HOST, NC_IMAP_PORT)
    m.login(NC_IMAP_USER, NC_IMAP_PASSWORD)
    return m

def _decode(s):
    try:
        return str(make_header(decode_header(s or "")))
    except Exception:
        return s or ""

def search_mail(query, limit=5):
    """Search INBOX by sender/subject/body for the query; newest first."""
    m = _imap()
    try:
        m.select("INBOX")
        # try FROM, then SUBJECT, then TEXT, union the results
        ids = set()
        for crit in ("FROM", "SUBJECT", "TEXT"):
            try:
                typ, data = m.search(None, crit, f'"{query}"')
                if typ == "OK":
                    ids.update(data[0].split())
            except Exception:
                continue
        ids = sorted(ids, key=lambda b: int(b), reverse=True)[:limit]
        out = []
        for i in ids:
            typ, msg_data = m.fetch(i, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if typ != "OK":
                continue
            hdr = email.message_from_bytes(msg_data[0][1])
            out.append({"from": _decode(hdr.get("From")),
                        "subject": _decode(hdr.get("Subject")) or "(no subject)",
                        "date": _decode(hdr.get("Date"))})
        return out
    finally:
        try: m.logout()
        except Exception: pass