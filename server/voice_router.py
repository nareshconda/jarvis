"""Works out what a spoken sentence asks for, on the Mac's small voice model.
Its window is 2048 tokens. The full ROUTER_SYSTEM_PROMPT is about twice that, so most of it was cut off and the model guessed:
it played songs nobody asked for, or wrote until the time limit. Keep PROMPT under about 1100 tokens."""
import jarvis_settings as cfg

MAX_TOKENS = 220        # a normal answer is 20 to 150
_T = {"type": "string"}
_one = lambda *x: {"type": "string", "enum": list(x)}
_FIELDS = {             # action: (fields it must have, fields it may have). Each action can only be written with its own fields
    "chat": ({}, {}),
    "ha_control": ({"operation": _one("turn_on", "turn_off", "suspend", "reboot"), "device": _T}, {}),
    "k3s": ({"operation": _one("start", "stop", "restart"), "target": _one("jarvis", *[k for k in cfg.config_file("k3s.json", {}) if k != "jarvis"])}, {}),
    "launch_app": ({"name": _T}, {}), "close_app": ({"name": _T}, {}),
    "switch_monitor": ({"target": _one("tv", "monitor", "both", "main", "second", "mirror")}, {}),
    "music_play": ({"query": _T}, {}), "music_stop": ({}, {}), "weather": ({}, {"location": _T}),
    "reminder_set": ({"summary": _T, "when": _T}, {}), "reminders_query": ({}, {}),
    "note_add": ({"text": _T}, {}), "notes_query": ({}, {}), "nc_notes": ({"query": _T}, {}),
    "todo_remove": ({"list_type": _one("notes", "reminders"), "query": _T}, {}),
    "device_query": ({"device": _T, "metric": _one("state", "power")}, {}), "sitrep": ({}, {}),
    "create_document": ({"doc_type": _one("word", "spreadsheet", "text"), "prompt": _T, "title": _T, "target": _one("server", "pc")}, {}),
    "generate_image": ({"prompt": _T}, {}), "agent_task": ({"goal": _T}, {}), "surveillance": ({"state": _one("on", "off")}, {}),
    "file_search": ({"kind": _one("file", "folder", "document", "photo_text", "photo_semantic"), "query": _T}, {"ext": _T}),
    "file_content_search": ({"terms": {"type": "array", "items": _T, "minItems": 1, "maxItems": 4}, "match": _one("all", "any")}, {"exts": {"type": "array", "items": _T, "maxItems": 4}}),
    "nc_contacts": ({"query": _T}, {}), "nc_mail": ({"query": _T}, {}),
    "nc_calendar": ({"operation": _one("list", "add")}, {"query": _T, "when": _T, "days": {"type": "integer"}}),
    "screen_look": ({}, {"question": _T})}
SCHEMA = {"type": "object", "required": ["intents", "chat_followup"], "properties": {
    "intents": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"anyOf": [
        {"type": "object", "additionalProperties": False, "required": ["action", *must], "properties": {"action": _one(a), **must, **may}} for a, (must, may) in _FIELDS.items()]}},
    "chat_followup": {"type": ["string", "null"]}}}

PROMPT = """You sort spoken sentences for the home assistant Jarvis. Reply with JSON only: {"intents": [...], "chat_followup": null}
Most sentences are plain conversation: questions, explanations, opinions, follow-ups, "say it shorter". For those reply {"intents": [{"action": "chat"}], "chat_followup": null}
Use another action only when the sentence clearly orders it:
{"action":"ha_control","operation":"turn_on|turn_off|suspend|reboot","device":"bedroom lamp"} lights, TV, fan, plugs, PCs, PS5. device: every word they used for it, with the room. "shut down the old pc" is turn_off, device "old pc"
{"action":"k3s","operation":"start|stop|restart","target":"jarvis|a service"}
{"action":"launch_app","name":"steam"} {"action":"close_app","name":"steam"} apps and games on the PC
{"action":"switch_monitor","target":"tv|monitor|both|main|second|mirror"} "switch the screen to the tv"
{"action":"music_play","query":"song or artist"} only when asked to play music. {"action":"music_stop"}
{"action":"weather","location":"London"} "what's the weather", "will it rain". Leave location out if none was said
{"action":"reminder_set","summary":"call mum","when":"in 2 hours"} {"action":"reminders_query"}
{"action":"note_add","text":"buy milk"} {"action":"notes_query"} {"action":"nc_notes","query":"wifi"}
{"action":"todo_remove","list_type":"notes|reminders","query":"milk"}
{"action":"device_query","device":"tv","metric":"state|power"} is it on, how much power
{"action":"sitrep"} status of all systems
{"action":"create_document","doc_type":"word|spreadsheet|text","prompt":"...","title":"...","target":"server|pc"}
{"action":"generate_image","prompt":"..."} only when asked to draw or generate a picture
{"action":"agent_task","goal":"..."} only when the word agent is said
{"action":"surveillance","state":"on|off"}
{"action":"file_search","kind":"file|folder|document|photo_text|photo_semantic","query":"...","ext":"pdf"} find something by name in the user's own files or photos
{"action":"file_content_search","terms":["..."],"match":"all|any","exts":["pdf"]} files that contain a text
{"action":"nc_contacts","query":"name"} {"action":"nc_mail","query":"..."}
{"action":"nc_calendar","operation":"list|add","query":"title","when":"tomorrow 3pm","days":1}
Several orders in one sentence: one intent each, in the same order. An order plus a question: put the question in chat_followup.
Examples:
"turn on the kitchen lights and the fan" -> {"intents":[{"action":"ha_control","operation":"turn_on","device":"kitchen lights"},{"action":"ha_control","operation":"turn_on","device":"fan"}],"chat_followup":null}
"turn off the tv and explain how DNS works" -> {"intents":[{"action":"ha_control","operation":"turn_off","device":"tv"}],"chat_followup":"explain how DNS works"}
"explain how a car engine works" -> {"intents":[{"action":"chat"}],"chat_followup":null}
If unsure, use chat."""


def tidy(parsed):
    """"chat" next to a real order means nothing: the leftover question is in chat_followup."""
    real = [i for i in parsed.get("intents") or [] if i.get("action") != "chat"]
    return {**parsed, "intents": real or [{"action": "chat"}]}
