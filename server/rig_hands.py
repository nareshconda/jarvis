"""Who does what on the main PC ("the rig" in these rules, whatever you call yours), and handing work to Freefall by voice and from the chat.
Jarvis starts apps, uses Home Assistant and looks at the screen itself. Anything that clicks, types or takes several steps on the main PC is a task
for Freefall. Which is which is decided here with plain rules, never by a model; when it isn't clear, Jarvis asks.
A yes only counts as the user's very next turn after the question, and that is checked here. A page saying it is the desktop app only decides what
"my screen" and "here" mean. Freefall's answers and questions are words to pass on: nothing in them is ever carried out."""
from jarvis_settings import SIR
import json, re, threading, time, uuid

import jarvis_settings as cfg

BUSY = "Freefall is still busy with the first one."
ON_IT = f"Freefall is on it{SIR}."
PC = cfg.pc("heavy")                                        # its name, for talking about it
SURE = f"Shall I do that on {PC}?"
NOTE = ("\n\n(The small Jarvis box at the top right of the screen isn't part of this task: never click it. "
        "Never restart, sleep, shut down or log out of this PC.)")
NOT_POWER = f"Freefall doesn't restart, sleep or switch off {PC}{SIR}. Ask me for that on its own."
LIFE_S = 90

io = None                                                   # what the server gives us, see init()


def init(given):
    """given: online() wake() cancelled(id) run(goal, id) show(id, text) done(id, answer) asks(id) answer(id, ask, yes) stop(id)
    power(op) find(name) launch(hit) known(name) other(text) may(user)"""
    global io
    io = given


# ---- what a sentence asks for ------------------------------------------------------------------------------------
_rx = lambda *p: re.compile("|".join(f"(?:{x})" for x in p), re.I)
_LEAD = re.compile(r"^(?:(?:hey|hi|ok|okay|so|and|now|well|um|uh|please|jarvis|sir|then|right|quickly|just|go ahead and|i want you to|i need you to|i'd like you to|"
                   r"can you|could you|would you|will you|i want to|i'd like to|let's|on (?:the |my )?(?:rig|pc|computer))\b[\s,]*)+", re.I)
_TAIL = re.compile(r"(?:[\s,]*\b(?:please|jarvis|now|right now|for me|sir|quickly|thanks|thank you))+$", re.I)
_CAN = re.compile(r"^(?:(?:hey|ok|okay|jarvis)\b[\s,]*)*(?:can|could|would|will) you\b", re.I)
_ASKS = re.compile(r"^(?:what|who|whose|why|how|when|where|which|whether|is|are|am|does|do|did|don't|never|not|was|were|has|have|had|should|can|could|would|will|may|if|because|i|i'm|i've|we|you|he|she|it|they|there|"
                   r"tell|explain|describe|remind|wake|suggest|recommend|imagine|say|thanks|thank|no|yes|yeah)\b", re.I)
_OTHER = r"(?:(?:old|light|second|work|other)\s+(?:pc|computer)|mac|macbook|mac mini|imac|laptop|ipad|tablet|tv|telly|television|phone|mobile|server|raspberry pi|pi|kiosk|ps5|playstation)"
_ELSEWHERE = re.compile(rf"\b(?:on|to|from|in|using)\s+(?:(?:the|my|your|our)\s+)?{_OTHER}\b", re.I)
_THE = r"(?:(?:the|my|this|your|our)\s+)?(?:(?:heavy|gaming|main|big)\s+)?"
_RIG = rf"{_THE}(?:rig|pc|computer|machine)"
_ON_RIG = re.compile(rf"[\s,]*\b(?:on|using|over on|from)\s+{_RIG}\b(?!'?s\b)", re.I)
_HERE = re.compile(r"[\s,]+(?:(?:on|over|in) )?here$", re.I)

_IT = r"(?:this|it|this thing|this one|yourself)"
_POWER = {
    "reboot": lambda o: rf"(?:restart|reboot|re-boot)(?:\s+{o})?|(?:do|give {o})\s+a\s+(?:restart|reboot)",
    "suspend": lambda o: rf"(?:suspend|hibernate|sleep)(?:\s+{o})?|(?:put|send)\s+{o}\s+(?:to|in|into)\s+(?:sleep|sleep mode|standby)|go to sleep",
    "turn_off": lambda o: rf"(?:shut ?down|power (?:down|off)|turn off|switch off|shut off)(?:\s+{o})?|(?:shut|power|turn|switch)\s+{o}\s+(?:down|off)"}
_ASK_POWER = {"reboot": f"Restart {PC} now?", "suspend": f"Put {PC} to sleep now?", "turn_off": f"Shut down {PC} now?"}
_POWERISH = re.compile(rf"\b(?:(?:restart|reboot|suspend|hibernate|shut ?down|power (?:down|off)|turn off|switch off|sleep)\s+(?:{_RIG}|windows|linux|{_IT})\b|(?:shut|turn|switch|power|put)\s+(?:{_RIG}|{_IT})\s+(?:down|off|to sleep)\b)"
                       r"|\b(?:and|then)\s+(?:restart|reboot|shut ?down|go to sleep|log out)\s*[.!]*$", re.I)

_NOUN = r"(?:files?|folders?|photos?|pictures?|images?|screenshots?|downloads?|documents?|pdfs?|videos?|spreadsheets?|desktop|recycle bin|trash)"
_GUI = _rx(r"^(?:double[ -]|right[ -])?click\b", r"^type\s+(?!of\b)\S", r"^press\s+(?:the\s|enter|return|escape|esc|space|tab|ctrl|control|alt|shift|super|f\d|ok|play|send|save|delete|next|back)\b", r"^scroll\s+(?:up|down|to|left|right|through)\b",
           r"^(?:select|highlight|tick|untick|drag)\s+(?:the|all|this|that|everything|my)\b", r"^paste\b", r"^(?:maximi[sz]e|minimi[sz]e|resize)\s+(?:the|this|that|all|it|every)\b", r"^(?:fill (?:in|out)|submit)\s+(?:the|this|that|my)\b",
           r"^(?:sign|log)\s*(?:in|into|out of)\b", r"^(?:open|close|switch to|go to)\s+(?:a |the |this |that |my |all |every )*(?:new |other |next |previous |last |old |current )?(?:tabs?|windows)\b", r"^close (?:this|that|the current) window\b")
_FILES = re.compile(rf"^(?:rename|move|copy|delete|sort|organi[sz]e|tidy(?: up)?|clean up|zip|unzip|extract|compress|convert|merge|empty)\b.*\b{_NOUN}\b", re.I)
_PLACE = re.compile(rf"\b(?:in|on|from|into)\s+(?:this|that|the|my)\s+(?:[\w'-]+\s+){{0,3}}(?:folder|directory|desktop|downloads?|documents|pictures|drive)\b|\bin (?:downloads|documents|pictures)\b|^(?:empty|tidy up|clean up|organi[sz]e|sort)\s+(?:my|the)\s+(?:desktop|downloads|recycle bin|trash)\b|\bthis folder\b", re.I)
_MAIL = re.compile(r"^(?:reply|respond|answer|forward|archive|star|mark|flag|delete|open)\b.*\b(?:top|last|latest|first|newest|this|that|second|unread|the)\s+(?:[\w'-]+\s+){0,2}(?:e-?mails?|mail|thread)\b", re.I)
_WEB = re.compile(r"^(?:go to|visit|browse(?: to)?|navigate to|open|search)\s+(?:the\s+)?(?:\S*\w\.(?:com|co|uk|org|net|io|dev|tv|ai|gov|eu|app)\b|[\w ]+\s+(?:website|web ?site|web ?page)\b)", re.I)
_SOFT = _rx(r"^(?:install|uninstall|update|upgrade)\s+(?!me\b)\S", r"^(?:download|buy|order|book)\s+\S", r"^add\b.*\bto (?:my |the )?(?:basket|cart)\b", r"^(?:open|show(?: me)?)\s+(?:the |my |this |that |a |an )?(?:[\w'-]+\s+){0,3}(?:folder|file|document|website|page|link|e-?mail|inbox|downloads)$",
            r"^(?:reply|respond)\s+to\b", r"^(?:go to|visit)\s+(?!sleep\b|bed\b|hell\b|the (?:shop|gym|doctor)\b)\S")
_OPEN = r"(?:open|launch|start|run|load|fire up|bring up|boot up|start up|open up|load up|switch to|go to|use)"
_DO = (r"(?:open|launch|play|send|search|find|look|turn|set|take|show|scroll|type|post|like|follow|book|order|check|read|navigate|start|close|pause|resume|skip|go|add|create|get|buy|compare|"
       r"reply|download|install|uninstall|update|share|save|put|shuffle|queue|message|tell|write|switch|clear|mark|archive|edit|crop|log|sign|use|make|click|press|select|pick|choose|copy|paste|draft|delete|rename|move|sort|print|export|join|record|watch|give|see|list|change|fill|enter)")
_THEN = re.compile(rf"^{_OPEN}\s+(?:my |the |up )*(.+?)(?:\s*,\s*(?:and |then )*|\s+(?:and then|and|then|to(?! go\b))\s+)(.+)$", re.I)
_HOUSE = re.compile(r"\b(?:lights?|lamps?|heating|thermostat|fan|plug|socket|doors?|garage|gates?|curtains?|blinds?|shutters?|locks?|alarm|valve|vacuum|washing|dishwasher|oven|kettle|tv|telly)\b", re.I)
_NOT_THERE = re.compile(r"^(?:remind\b|set (?:a|an|the|my) (?:timer|alarm|reminder)|add (?:a |an )?(?:note|reminder|event)|note\b|(?:turn|switch|dim)\s+(?:on|off|up|down|the|my)\b|(?:play|pause|stop) (?:the |some )?music$)", re.I)
_BARE = re.compile(rf"^(?:open|launch|start|run|load|fire up|bring up|boot up|start up|open up|load up)(?:\s+up)?\s+(?:my |the )?(.+?)$", re.I)
_IN = re.compile(rf"^{_DO}\b.*\b(?:in|on|with|using|through|inside)\s+(?:my |the )?((?:[\w.+'&-]+\s+){{0,2}}?[\w.+'&-]+?)(?:\s+app)?$", re.I)
_PROGRAM = re.compile(r"^(?:web )?browser$|^file manager$|^terminal$", re.I)
_SENDS = re.compile(r"^(?:send|post|message|share|buy|order|book|tell)\b", re.I)
_MAKES = re.compile(r"^(?:create|make|write|generate|draft|draw|give|build)\b.*\b(?:document|spreadsheet|word|excel|sheet|presentation|script|code|function|programme?|poem|story|essay|image|picture|e-?mail|message|summary|note|list)\b", re.I)
_DOES = re.compile(r"^(?:play|search|write|create|make|edit|save|download|install|uninstall|update|upgrade|go|open|type|book|order|buy|rename|move|copy|delete|sort|record|print|find|add|reply|post|send|export|join|change|clean|empty)\b", re.I)


def plain(t):
    t = cfg.common_words(t)
    t = (t or "").replace("\u2019", "'").replace("\u2018", "'").strip()
    t = _LEAD.sub("", t).strip(" \t\n,.!?")
    return _TAIL.sub("", t).strip(" ,.!?")


def named(text):
    """Was the main PC named as the place to do it?"""
    text = cfg.common_words(text)
    return bool(_ON_RIG.search(text or "") or re.match(r"^\W*(?:(?:hey|jarvis|ok|okay|please)\W+)*on (?:the |my )?(?:rig|pc|computer)\b", text or "", re.I))


def power(s, desk):
    """'reboot', 'suspend' or 'turn_off' when the whole sentence asks that of the main PC."""
    for op, rule in _POWER.items():
        if re.fullmatch(rule(f"(?:{_RIG}|{_IT})" if desk else _RIG), s, re.I):
            if desk or re.search(r"\b(?:rig|pc|computer|machine)\b", s, re.I):
                return op
    return None


def sort(text, desk=False):
    text = cfg.common_words(text)
    """(kind, detail) for a sentence that is about the main PC, else None. Kinds: power, no_power, launch, task, maybe."""
    if not text or len(text) > 1500 or "```" in text or "\n" in text.strip():
        return None
    s = plain(text)
    if not s:
        return None
    if op := power(s, desk):
        return "power", op
    if _ASKS.match(s) or len(s.split()) < 2:
        return None
    if _ELSEWHERE.search(s) and not re.search(r"\b(?:saying|that says)\b", s[:_ELSEWHERE.search(s).start()], re.I):
        return None
    on_rig = named(text)
    goal = plain(_ON_RIG.sub("", s))
    if desk and _HERE.search(goal):
        goal, on_rig = _HERE.sub("", goal).strip(" ,"), True
    if on_rig and (op := power(goal, True)):
        return "power", op
    ours = desk or on_rig
    what = _which(goal, ours, on_rig, bool(_CAN.match(text.strip())))
    if what and what[0] in ("task", "maybe"):
        if not ours:
            return None
        if _POWERISH.search(goal):
            return "no_power", goal
    return what


def _which(s, ours, on_rig, can):
    if io.other(s):
        return None
    if m := _THEN.match(s):
        first, rest = m[1].strip(), m[2].strip()
        if _NOT_THERE.match(rest) or _HOUSE.search(first) or re.match(r"(?:(?:open|launch)\s+)?(?:the |my )?(?:\w+ )?(?:lights?|blinds?|curtains?|garage)\b", rest, re.I):
            return None
        app = io.known(first) or bool(_PROGRAM.match(first))
        others = [re.sub(r"^(?:open|launch|start)\s+(?:up\s+)?(?:my |the )?", "", x, flags=re.I) for x in re.split(r"\s*(?:,|\band\b|\bthen\b)\s*", rest) if x]
        if app and others and all(io.known(o) for o in others):
            return "launch", [first] + others
        if re.match(r"tell me (?:a|the|about)\b|(?:what|who|how|when|why)\b", rest, re.I):
            return ("maybe", s) if app and ours else None
        if re.match(rf"{_DO}\b", rest, re.I):
            return ("task", s) if app or _WEB.match(s) or _GUI.search(s) or _MAIL.match(s) or on_rig else ("maybe", s)
        if app:
            return "maybe", s
    if ours:
        if _MAKES.match(s) and not on_rig and not ((m := _IN.match(s)) and (io.known(m[1]) or _PROGRAM.match(m[1]))):
            return None
        if _GUI.search(s) or _WEB.match(s) or _MAIL.match(s):
            return "task", s
        if _FILES.match(s):
            return ("task", s) if (_PLACE.search(s) or on_rig) and not (can and not re.search(r"\b(?:this|that|the|my)\b", s, re.I)) else ("maybe", s)
    if (m := _BARE.match(s)) and not _HOUSE.search(m[1]) and not re.match(r"(?:a|an|it|this|that|them|these|those|something|some)\b", m[1], re.I):
        name = re.sub(r"\s+(?:app|game|program)$", "", m[1], flags=re.I)
        if len(name.split()) <= 6 and io.find(name):
            return "launch", [name]
    if not ours:
        return None
    if (m := _IN.match(s)) and (io.known(m[1]) or _PROGRAM.match(m[1])):
        return ("maybe", s) if _SENDS.match(s) or can and not re.search(r"\b(?:this|that|the|my|a|an)\b", s, re.I) else ("task", s)
    if _SOFT.search(s):
        return "task" if on_rig and not re.match(r"(?:buy|order|book)\b", s, re.I) else "maybe", s
    if on_rig and not _HOUSE.search(s) and not re.match(r"(?:play|turn|switch|wake|close|quit|kill|look|watch|monitor|suspend|restart|reboot)\b", s, re.I):
        if _MAKES.match(s):
            return None                                     # Jarvis makes those itself
        if re.match(rf"{_DO}\b", s, re.I) or _DOES.match(s):
            return "task" if _DOES.match(s) else "maybe", s
    return None


def rig_power(intent):
    """The operation, when an intent from the router would switch off, sleep or restart the main PC."""
    d, op = cfg.common_words(str(intent.get("device") or "").lower()), intent.get("operation")
    for word, real in (("reboot|restart", "reboot"), ("suspend|sleep", "suspend"), ("shut ?down|power off", "turn_off")):
        if re.search(rf"\b(?:{word})\b", d):                # "turn on rig restart" would press that button
            op = real
    if intent.get("action") == "ha_control" and op in _ASK_POWER and re.search(r"\b(?:rig|pc|computer)\b", d) and not re.search(r"\b(?:old|light|lights|lamp|side|mac|speakers?|screen|monitor)\b", d):
        return op
    return None


# ---- open pages --------------------------------------------------------------------------------------------------
_pages, _lock = {}, threading.RLock()


class _Page:
    def __init__(self, user, send, up):
        self.user, self.send, self.up, self.app, self.mini, self.id, self.gone = user, send, up, False, False, uuid.uuid4().hex, threading.Event()


def opened(page, user, send, up):
    """send(text): to the browser. up(text): to the voice engine."""
    _pages[page] = _Page(user, send, up)


def closed(page):
    _pages.pop(page, None)


def from_page(page, text):
    """A text frame from the browser. True when it was meant for here."""
    p = _pages.get(page)
    try:
        m = json.loads(text) if p and ("desk" in text or "say" in text or "\\u" in text) else None
    except ValueError:
        return False
    if not isinstance(m, dict):
        return False
    if m.get("type") in ("say", "unsay"):                   # only the server may make Jarvis speak
        return True
    if m.get("type") == "desk":
        p.app, p.mini = m.get("app") is True, m.get("mini") is True
        if re.fullmatch(r"[0-9a-f]{16,64}", str(m.get("id") or "")):
            p.id = m["id"]                                  # the same after a reconnect, so Jarvis can still tell it how a task ended
        return True
    if m.get("type") == "desk_gone":
        p.gone.set()
        return True
    return False


def page_of(page, user):
    p = _pages.get(page or "")
    return p if p and p.user == user else None


def ask_in_voice(user, text, wait=15):
    """Put a question into the desktop app's small voice window, as if it was typed there: Jarvis answers it out loud.
    Waits for the window to connect. False when it didn't."""
    end = time.time() + wait
    while True:
        for p in reversed(list(_pages.values())):
            if p.app and p.mini and p.user == user:
                try:
                    p.up(json.dumps({"type": "text_input", "text": text}))
                    return True
                except Exception:
                    pass
        if time.time() > end:
            return False
        time.sleep(0.4)


def is_desk(page):
    p = _pages.get(page or "")
    return bool(p and p.app)


def step_aside(page):
    """Ask the desktop app to take its window off the screen for a picture. Never holds the picture up for long."""
    p = _pages.get(page or "")
    if not (p and p.app):
        return
    p.gone.clear()
    try:
        p.send(json.dumps({"type": "desk_aside", "ms": 1500}))
    except Exception:
        return
    if p.gone.wait(0.8):
        time.sleep(0.3)


# ---- one task at a time ------------------------------------------------------------------------------------------
_tasks, _pending = {}, {}
_YES = re.compile(r"^(?:yes|yeah|yep|yup|yes please|do it|go ahead|confirm)(?:[\s,.!]+(?:yes|yeah|please|sir|jarvis|do it|go ahead|now|restart it|shut it down))*[\s,.!]*$", re.I)
_SURE = re.compile(r"^(?:yes|yeah|yep|yup|sure|ok|okay|please|please do|do it|go ahead|do that|on the rig)(?:[\s,.!]+(?:yes|yeah|please|sir|jarvis|do (?:it|that|so)|go ahead|now|thanks|thank you|on (?:the|my) rig))*[\s,.!]*$", re.I)
_NO = re.compile(r"^(?:no|nope|nah|don't|do not|never mind|leave it|cancel|stop|not now)(?:[\s,.!]+(?:no|thanks|thank you|sir|jarvis|don't|leave it|not now|do(?: that| it)?|it|that|please))*[\s,.!]*$", re.I)
_ALLOW = re.compile(r"^(?:(?:yes|yeah|yep|yup|allow|allow it|allow that)[\s,.!]*)(?:(?:yes|please|sir|jarvis|allow|allow it|allow that)[\s,.!]*)*$", re.I)
_REFUSE = re.compile(r"^(?:(?:no|nope|nah|refuse|refuse it|refuse that|don't|do not|don't allow it|deny|deny it)[\s,.!]*)(?:(?:no|please|sir|jarvis|thanks|thank you|refuse|refuse it|don't|do that|don't do that|allow it|allow that)[\s,.!]*)*$", re.I)
_STOP = re.compile(r"^(?:(?:hey|ok|okay|please|jarvis|no)[\s,]+)*(?:stop|cancel|abort)(?:[\s,]+(?:it|that|this|now|please|sir|jarvis|freefall|the task|the job|doing that|right now|working))*[\s.!]*$", re.I)


class Task:
    def __init__(self, user, chat_id, client, goal, save, wake):
        self.id, self.user, self.chat_id, self.client, self.goal, self.save, self.wake = uuid.uuid4().hex, user, chat_id, client, goal, save, wake
        self.over, self.answer, self.quiet = threading.Event(), "", False
        self.ask = self.again = None                        # the open question's id; the one that may be answered in the next turn after "once more"


def owner(task_id):
    t = _tasks.get(task_id)
    return t.user if t else None


def running(user=None):
    return next((t for t in list(_tasks.values()) if not t.over.is_set() and user in (None, t.user)), None)


def _tell(t, kind, what, text=""):
    """Have the voice engine say something on the page the task came from, once nobody is talking. False when that page is closed."""
    for p in list(_pages.values()):
        if t.client and p.id == t.client and p.user == t.user:
            try:
                p.up(json.dumps({"type": kind, "id": f"{t.id}:{what}", "text": text}))
                return True
            except Exception:
                pass
    return False


def short(text, most=320):
    """One or two sentences of an answer, for saying out loud."""
    t = " ".join(re.sub(r"[*_`#]+", "", text or "").split())
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", t)
    out = parts[0]
    if len(parts) > 1 and re.fullmatch(r"(?:yes|no|done|ok|okay|finished|all done|stopped)[^.!?]{0,8}[.!?]", out, re.I) or len(parts) > 1 and len(out) + len(parts[1]) < most:
        out += " " + parts[1]
    return out if len(out) <= most else out[:most].rsplit(" ", 1)[0] + "..."


def _work(t):
    try:
        if t.wake:
            io.show(t.id, f"Waking {PC}\u2026")
            if not io.wake(t.id):
                t.answer = f"Stopped{SIR}. Nothing was started." if io.cancelled(t.id) else f"I couldn't wake {PC}{SIR}, so nothing was started."
        if not t.answer:
            t.answer = str(io.run(t.goal + NOTE, t.id) or "").strip() or f"Freefall finished without saying anything{SIR}. Please check the screen."
    except Exception as e:
        print(f"[PC] a task ended with {type(e).__name__}", flush=True)
        t.answer = f"Something went wrong while Freefall was working{SIR}. Please check the screen of that PC."
    io.done(t.id, t.answer)
    try:
        t.save(t.answer)
    except Exception as e:
        print(f"[PC] couldn't save the answer ({type(e).__name__})", flush=True)
    with _lock:
        t.ask, quiet = None, t.quiet
        t.over.set()
    if quiet:
        return                                              # the turn that said "stop" speaks it, and logs it
    said = _tell(t, "say", "end", short(t.answer))
    print(f"[Jarvis Voice] {t.answer}" if said else f"[Jarvis] {t.answer}", flush=True)


def _watch(t):
    """Says Freefall's question once, and takes it back if it was answered before Jarvis got to say it."""
    while not t.over.wait(0.3):
        q = io.asks(t.id)
        now = q["id"] if q else None
        if now == t.ask:
            continue
        if t.ask:
            _tell(t, "unsay", t.ask)
        t.ask, t.again = now, None
        if now:
            what = " ".join(str(q.get("summary") or "May I do the next step?").split())[:300]
            if _tell(t, "say", now, f"Freefall asks: {what}{'' if what[-1] in '.!?' else '.'} Say allow or refuse, or use the buttons."):
                print("[Jarvis Voice] (Freefall asks before its next step)", flush=True)


def begin(user, chat_id, client, goal, save, wake=False):
    """The new task, or None while another one runs."""
    with _lock:
        if running():
            return None
        for k in [k for k, t in _tasks.items() if t.over.is_set()][:-8]:
            _tasks.pop(k)
        t = Task(user, chat_id, client, goal, save, wake)
        _tasks[t.id] = t
    io.show(t.id, "Handing it to Freefall\u2026")
    threading.Thread(target=_work, args=(t,), daemon=True).start()
    threading.Thread(target=_watch, args=(t,), daemon=True).start()
    return t


# ---- one turn ----------------------------------------------------------------------------------------------------
def _take(user, key):
    with _lock:
        q = _pending.pop((user, key), None)                 # a question only counts for the very next turn
    return q if q and q["until"] > time.monotonic() else None


def ask(user, key, kind, detail, question):
    with _lock:
        _pending[(user, key)] = {"kind": kind, "detail": detail, "until": time.monotonic() + LIFE_S}
    return {"say": question, "keep": True}


def ask_power(user, key, op):
    return ask(user, key, "power", op, _ASK_POWER[op])


def _pick(options, said):
    s = plain(said).lower()
    s = re.sub(r"^(?:(?:open|launch|the|i mean|number|option)\s+)+|\s+(?:one|please)$", "", s)
    order = {"first": 0, "one": 0, "1": 0, "second": 1, "two": 1, "2": 1, "third": 2, "three": 2, "3": 2, "last": -1, "fourth": 3}
    if s in order and order[s] < len(options):
        return options[order[s]]
    hit = [o for o in options if o[1].lower() == s] or [o for o in options if s and set(s.split()) <= set(re.findall(r"\w+", o[1].lower()))]
    return hit[0] if len(hit) == 1 else None


def unsure(text, desk):
    """The router took this for a job on a computer and the rules here didn't: may Jarvis ask about it?"""
    return bool((desk or named(text)) and not _ASKS.match(plain(text)))


def wants(user, key, text, desk):
    """Would answer() or fresh() take this sentence? Changes nothing."""
    q = _pending.get((user, key))
    if q and q["until"] > time.monotonic():
        return True
    t = running(user)
    return bool(t and (_STOP.match(text.strip()) or t.ask and (_ALLOW.match(text.strip()) or _REFUSE.match(text.strip()))) or sort(text, desk))


def answer(user, key, text, *, chat_id, client="", voice=False, spoken=False, after="", save=None, note=None):
    """What to do when this turn stops the running task or answers an open question: {"say", "keep": put it in the chat, "task": id}, else None.
    key: the page or chat whose questions these are. spoken: said out loud. after: from the engine, the id of what Jarvis said unasked, when this is the
    next thing said after it and it began once that had been played to the end. note(): puts the user's sentence in the chat, before an answer can get there."""
    said, q = text.strip(), _take(user, key)
    t = running(user)
    if t:
        again, t.again = t.again, None
        if _STOP.match(said):
            t.quiet = True
            if note:
                note()
            io.stop(t.id)
            if t.over.wait(4):
                return {"say": t.answer, "keep": False}
            with _lock:
                if t.over.is_set():
                    return {"say": t.answer, "keep": False}
                t.quiet = False
            return {"say": f"Stopping it{SIR}.", "keep": False}
        now = t.ask
        if now and voice and _ALLOW.match(said) and not (q and not re.search(r"\ballow\b", said, re.I)):
            if not spoken:
                return {"say": f"Say it out loud{SIR}, or use the buttons.", "keep": True}
            if after == f"{t.id}:{now}" or again == now:
                return {"say": "Allowed." if io.answer(t.id, now, True) else f"That question has already closed{SIR}.", "keep": True}
            t.again = now
            return {"say": f"Once more please{SIR}?", "keep": True}
        if now and voice and _REFUSE.match(said) and not (q and not re.search(r"\b(?:refuse|deny)\b", said, re.I)):
            if after == f"{t.id}:{now}" or again == now or re.search(r"\b(?:refuse|deny)\b", said, re.I):
                return {"say": "Refused." if io.answer(t.id, now, False) else f"That question has already closed{SIR}.", "keep": True}

    if q:
        kind, d = q["kind"], q["detail"]
        if kind == "power":
            if _YES.match(said):
                if voice and not spoken:
                    return {"say": f"I need to hear that yes out loud{SIR}, so I've left it.", "keep": True}
                return {"say": io.power(d), "keep": True}
            if _NO.match(said):
                return {"say": f"All right{SIR}, I'll leave it.", "keep": True}
        elif kind in ("task", "wake"):
            if _SURE.match(said):
                return _hand_over(user, key, chat_id, client, d, save, voice, note, wake=kind == "wake")
            if _NO.match(said):
                return {"say": f"All right{SIR}.", "keep": True}
        elif kind == "which" and (hit := _pick(d, said)):
            return {"say": io.launch(hit), "keep": True}
    return None


def fresh(user, key, text, *, chat_id, client="", desk=False, voice=False, save=None, note=None):
    """The same for a new request about the main PC, or None for an ordinary turn."""
    what = sort(text, desk)
    if not what or not io.may(user):
        return None
    kind, d = what
    if kind == "power":
        return ask_power(user, key, d) if voice else {"say": io.power(d), "keep": True}
    if kind == "no_power":
        return {"say": NOT_POWER, "keep": True}
    if kind == "launch":
        out = []
        for name in d:
            hits = io.find(name)
            if len(hits) == 1:
                out.append(io.launch(hits[0]))
            elif len(hits) > 1:
                names = [h[1] for h in hits[:4]]
                if len(d) == 1:
                    return ask(user, key, "which", hits[:4], f"Which one{SIR}: {', '.join(names[:-1])} or {names[-1]}?")
                out.append(f"I know more than one {name}.")
            else:
                out.append(f"I couldn't find {name}.")
        return {"say": " ".join(out), "keep": True}
    if running():
        return {"say": BUSY, "keep": True}
    if kind == "maybe":
        return ask(user, key, "task", d, SURE)
    return _hand_over(user, key, chat_id, client, d, save, voice, note)


def _hand_over(user, key, chat_id, client, goal, save, voice, note, wake=False):
    if running():
        return {"say": BUSY, "keep": True}
    if not wake and not io.online():
        return ask(user, key, "wake", goal, f"{PC} is off or asleep{SIR}. Shall I wake it and then do that?")
    if note:
        note()
    t = begin(user, chat_id, client, goal, save, wake)
    if not t:
        return {"say": BUSY, "keep": True}
    text = f"I'll wake it, and then Freefall is on it{SIR}." if wake else ON_IT
    return {"say": text if client or not voice else text + " I'll put the answer in the chat.", "keep": False, "task": t.id}
