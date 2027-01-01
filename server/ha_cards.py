"""The small cards under an answer that switched something in Home Assistant: [{entity, name, kind, state, ask}].

A card is made from the entity that was really used and travels with the answer (extra["cards"]), never through a global.
It is saved with the message as a hidden marker in the message's own html, which the pages turn back into a card."""
import html
import json
import os
import re

import jarvis_settings as cfg

MOST = 8
TV = os.getenv("TV_REMOTE_ENTITY") or "remote.tv"     # the entity that knows whether the TV is really on
_DOMAINS = {"light", "switch", "input_boolean", "fan", "media_player", "remote", "button", "input_button", "scene", "script"}
_PRESS = {"button", "input_button", "scene", "script"}
_NEVER = re.compile(r"(?<![a-z])(?:door|doors|garage|gate|gates|lock|locks|unlock|alarm|alarms|siren)(?![a-z])")
_ASK = re.compile(r"(?<![a-z])(?:rig|pcs?|cachy(?:os)?|computer|mac|macbook|pi|pis|raspberry|rpi|nas|hdd|server|switchboard|modem|router|ps5|playstation|xbox|heater|"
                  r"shutdown|suspend|reboot|sleep|restart)(?![a-z])")
_HARMLESS = re.compile(r"_led$|_auto_(?:off|update)_enabled$")
_PC = re.compile(r"(?<![a-z])(?:rig|pcs?|cachy(?:os)?|computer|mac|macbook|laptop)(?![a-z])")
_PLUG = re.compile(r"(?<![a-z])(?:plug|socket|outlet|switchboard|power)(?![a-z])")
_TVISH = re.compile(r"(?<![a-z])(?:tv|television|streamer)(?![a-z])")


def make(entity, operation, name="", device_class=""):
    """One card, or None for something that never gets one."""
    if entity == (os.getenv("TV_POWER_ENTITY") or "media_player.tv"):
        entity = TV
    if not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity or "") or entity.split(".")[0] not in _DOMAINS:
        return None
    domain, what = entity.split(".")
    name = (name or what.replace("_", " ").capitalize()).strip()[:60]
    words = cfg.common_words(f"{what} {name}".lower().replace("_", " "))
    if _NEVER.search(words) or device_class in ("door", "garage", "gate", "lock"):
        return None
    kind = ("light" if domain == "light" else "fan" if domain == "fan" else "scene" if domain in ("scene", "script") and not _PC.search(words)
            else "tv" if domain in ("remote", "media_player") or _TVISH.search(words) and domain == "switch"
            else "pc" if _PC.search(words) and "switchboard" not in words else "button" if domain in _PRESS
            else "plug" if device_class == "outlet" or _PLUG.search(words) else "switch")
    card = {"entity": entity, "name": name, "kind": kind, "ask": domain != "light" and bool(_ASK.search(words)) and not _HARMLESS.search(what)}
    if domain not in _PRESS:
        card["state"] = "off" if operation == "turn_off" else "on"
    return card


def tv(intent, reply):
    """The card for a TV command, if it switched the TV and the reply says it worked."""
    if intent.get("op") not in ("on", "off") or not re.match(r"(?:The TV is (?:on|already off)|Turning the TV off|The Streamer is on)", reply or ""):
        return []
    return [{"entity": TV, "name": "TV", "kind": "tv", "ask": False, "state": intent["op"]}]


def join(a, b):
    """Cards of two devices in one answer. The same device twice keeps the last one."""
    out = {c["entity"]: c for c in a or []}
    for c in b or []:
        out.pop(c["entity"], None)
        out[c["entity"]] = c
    return list(out.values())[:MOST]


def marker(cards):
    """For the saved message. Without the state: after a reload the card shows how things are then."""
    if not cards:
        return ""
    keep = [{k: v for k, v in c.items() if k != "state"} for c in cards[:MOST]]
    return f'<div class="jd-saved" hidden data-cards="{html.escape(json.dumps(keep), quote=True)}"></div>'


def saved_marker(text):
    m = re.search(r'<div class="jd-saved" hidden data-cards="[^"<>]*"></div>', text or "")
    return m[0] if m else ""
