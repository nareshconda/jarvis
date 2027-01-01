"""Everything that is different in every home, read from .env. Imported first, by the server and by its modules.

An empty value in .env means "not set". See .env.example for what each setting does, or run setup.py, which writes the file."""
import json
import os
import re

from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
load_dotenv(os.getenv("JARVIS_ENV_FILE") or os.path.join(ROOT, ".env"), interpolate=False)
for _k, _v in list(os.environ.items()):
    if _v.strip() == "":
        del os.environ[_k]


def env(*names, default=None):
    """The first of these settings that has a value: the new name first, older names after it."""
    for n in names:
        if os.getenv(n):
            return os.getenv(n)
    return default


def env_int(*names, default=0):
    try:
        return int(env(*names, default=default))
    except (TypeError, ValueError):
        return default


def env_on(name, default=False):
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


def _list(text):
    return [x.strip() for x in (text or "").split(",") if x.strip()]


def pairs(text):
    """"alice:one,bob:two" as a dict. Only the first colon separates, so a password hash may contain more."""
    out = {}
    for part in _list(text):
        k, colon, v = part.partition(":")
        if colon and k.strip():
            out[k.strip()] = v.strip()
    return out


# ---- where things are kept ----
DATA_DIR = env("JARVIS_DATA_DIR", default=os.path.join(ROOT, "data"))
CONFIG_DIR = env("JARVIS_CONFIG_DIR", default=os.path.join(ROOT, "config"))
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = env("JARVIS_DB_PATH", default=os.path.join(DATA_DIR, "jarvis.db"))


def data_file(name):
    return os.path.join(DATA_DIR, name)


def config_file(name, default):
    """One of the optional files in config/. Keys that start with _ are remarks."""
    try:
        with open(os.path.join(CONFIG_DIR, name), encoding="utf-8") as f:
            got = json.load(f)
        return {k: v for k, v in got.items() if not k.startswith("_")} if isinstance(got, dict) else got
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        print(f"[config] {name} couldn't be read: {e}")
        return default


# ---- the assistant and its people ----
WAKE_WORD = env("JARVIS_WAKE_WORD", default="jarvis").strip().lower()
ASSISTANT = env("JARVIS_ASSISTANT_NAME", default=WAKE_WORD.capitalize())
ADDRESS = env("JARVIS_ADDRESS", default="").strip()          # how Jarvis speaks to you: sir, ma'am, boss, or nothing
SIR = f", {ADDRESS}" if ADDRESS else ""
TIMEZONE = env("JARVIS_TIMEZONE", default="UTC")
LOCATION = env("JARVIS_DEFAULT_LOCATION", default="London, United Kingdom")
USERS = pairs(env("JARVIS_USERS", default=""))              # name -> password hash (setup.py makes them) or a plain password
USER_NAMES = pairs(env("JARVIS_USER_NAMES", default=""))
OWNER = env("JARVIS_DEFAULT_USER", default=next(iter(USERS), "owner"))      # the chats, memory and mail belong to this one
OWNER_NAME = USER_NAMES.get(OWNER, OWNER.capitalize())


def name_of(user):
    return USER_NAMES.get(user, (user or "guest").capitalize())


# ---- the computers that run models: up to two PCs and a Mac ----
def _pc(n, old_ip, old_url, name, words):
    ip = env(f"DEVICE{n}_IP", old_ip, default="")
    get = lambda key, *older, default="": env(f"DEVICE{n}_{key}", *older, default=default)
    return {"name": get("NAME", default=name), "specs": get("SPECS"), "ip": ip, "kind": "pc",
            "url": get("OLLAMA_URL", old_url, default=f"http://{ip}:11434" if ip else "").rstrip("/"),
            "ssh_user": get("SSH_USER"), "wake_button": get("WAKE_HA_BUTTON"), "wol_mac": get("WOL_MAC"),
            "power_switch": get("POWER_HA_SWITCH"), "suspend_button": get("SUSPEND_HA_BUTTON"), "reboot_button": get("REBOOT_HA_BUTTON"),
            "aliases": [a.lower() for a in _list(get("ALIASES", default=words))]}


_mac_ip = env("MAC_IP", default="")
DEVICES = {
    "heavy": _pc(1, "NEW_PC_IP", "OLLAMA_HEAVY_URL", "Main PC", "main pc"),
    "light": _pc(2, "OLD_PC_IP", "OLLAMA_LIGHT_URL", "Second PC", "second pc"),
    "mac": {"name": env("MAC_NAME", default="Mac"), "specs": env("MAC_SPECS", default=""), "ip": _mac_ip, "kind": "mac",
            "url": env("MAC_OLLAMA_URL", "OLLAMA_MAC_URL", default=f"http://{_mac_ip}:11434" if _mac_ip else "").rstrip("/"),
            "ssh_user": env("MAC_SSH_USER", default=""), "wake_button": "", "wol_mac": "", "power_switch": "", "suspend_button": "", "reboot_button": "",
            "aliases": [a.lower() for a in _list(env("MAC_ALIASES", default="mac"))]},
}
for _d in DEVICES.values():
    _d["enabled"] = bool(_d["url"])


def pc(tier):
    """What to call this computer when talking about it."""
    return (DEVICES.get((tier or "").lower()) or {}).get("name") or "PC"


def _own_words(tier, taken):
    d = DEVICES[tier]
    return sorted({w for w in [d["name"].lower(), *d["aliases"]] if w and w not in taken}, key=len, reverse=True)


_TO_LIGHT = _own_words("light", {"old pc", "light pc", "second pc", "light"})
_TO_HEAVY = _own_words("heavy", {"rig", "pc", "computer", "heavy", "main pc", "gaming pc"})


def common_words(text):
    """The names you gave your PCs, as the words the rules know: "the beast" becomes "the rig", "the attic box" becomes "the old pc"."""
    for words, known in ((_TO_LIGHT, "old pc"), (_TO_HEAVY, "rig")):
        for w in words:
            text = re.sub(rf"(?<![\w-]){re.escape(w)}(?![\w-])", known, text or "", flags=re.I)
    return text


# ---- between Jarvis's own parts ----
VOICE_TOKEN = env("JARVIS_VOICE_TOKEN", default="")         # the voice program and this server show each other this
API_TOKEN = env("JARVIS_API_TOKEN", default="")             # shortcuts and scripts: header X-Jarvis-Token
