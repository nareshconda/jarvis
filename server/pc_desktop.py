"""Opens and closes ordinary programs on the main PC (KDE) for a Home Assistant dashboard. Needs DEVICE1_SSH_USER and a key.
Add your own programs to APPS: the window types come from  kdotool search --class .  or KWin's window rules.

A switch is on while the program has a window open. Turning it off asks the windows to close, as if you clicked their X, so
a program can still ask about unsaved work. Nothing is ever killed by force, and Steam is left alone while a game runs.
Everything runs over SSH with a fixed helper; a request can only pick one of the names in APPS."""
import json
import subprocess
import threading
import time

import jarvis_settings as cfg
import pc_media
import rig_hands

# name: (window types, how to open it, program that may stay behind in the tray)
APPS = {
    "steam":        (["steam"], "steam", "steam"),
    "konsole":      (["org.kde.konsole", "konsole"], "org.kde.konsole", ""),
    "jarvis":       (["jarvis-desk"], "jarvis:--home", ""),      # the Jarvis desktop app. Off closes its window; the app itself stays in the tray
    "freefall":     ([], "units:freefall-gui freefall-companion", ""),       # no window of its own: two services
    "files":        (["org.kde.dolphin", "dolphin"], "org.kde.dolphin", ""),
    "settings":     (["systemsettings", "org.kde.systemsettings"], "systemsettings", ""),
}
CLIP = "save_clip"                 # not a program: saves the screen recorder's replay
TALK = "talk"                      # not a program: starts the desktop app's voice assistant, or closes it if it's open
LOOK = "look"                      # not a program: asks the voice assistant what's on the screen
NAMES = (*APPS, CLIP, TALK, LOOK)
WAIT = {True: 45, False: 20}       # seconds to show "starting" or "stopping" before believing the windows again

# Runs on the PC as `python3 - <what> <name>` and prints one line of JSON.
HELPER = "APPS = " + repr(APPS) + r'''
import glob, json, os, re, signal, subprocess, sys, tempfile, time
what, name = sys.argv[1], (sys.argv[2:] or [""])[0]
RUN = "/run/user/%d" % os.getuid()
os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=" + RUN + "/bus")
for l in subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True, timeout=5).stdout.splitlines():
    k, _, v = l.partition("=")
    if k in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "KDE_SESSION_VERSION", "KDE_FULL_SESSION", "XDG_DATA_DIRS", "PATH"): os.environ[k] = v
def done(**d): print(json.dumps(d)); raise SystemExit
if "WAYLAND_DISPLAY" not in os.environ: done(desktop=False)
from gi.repository import Gio, GLib
bus = Gio.bus_get_sync(Gio.BusType.SESSION); loop = GLib.MainLoop(); got = []
def heard(c, s, p, i, m, a, inv): got.append(a.unpack()[0]); inv.return_value(None); loop.quit()
bus.register_object("/win", Gio.DBusNodeInfo.new_for_xml('<node><interface name="local.jarvis.Win"><method name="Got"><arg type="s" direction="in"/></method></interface></node>').interfaces[0], heard, None, None)
def kwin(path, i, m, a=None): return bus.call_sync("org.kde.KWin", path, i, m, a, None, 0, 5000, None).unpack()
def windows(close=()):
    """[[id, type], ...] of the open windows. The ones in `close` are asked to close."""
    del got[:]
    js = """var c=%s,o=[],l=workspace.windowList();for(var i=0;i<l.length;i++){var w=l[i],d=String(w.internalId);if(w.normalWindow){var k=String(w.resourceClass).toLowerCase();if(k=="jarvis-desk"&&String(w.caption).indexOf("Jarvis voice")==0)k="jarvis-desk-voice";o.push([d,k]);if(c.indexOf(d)>=0)w.closeWindow();}}
callDBus("%s","/win","local.jarvis.Win","Got",JSON.stringify(o));""" % (json.dumps(list(close)), bus.get_unique_name())
    # KWin can hand out the number of a script that is still loaded, so load again until the number is a free one
    busy = {int(x) for x in re.findall(r'node name="Script(\d+)"', kwin("/Scripting", "org.freedesktop.DBus.Introspectable", "Introspect")[0])}
    names, files = [], []
    try:
        for t in range(12):
            f = tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, dir=RUN); f.write(js); f.close(); files.append(f.name)
            names.append("jarvis-win-%d-%d-%d" % (os.getpid(), time.time() * 1000, t))
            n = kwin("/Scripting", "org.kde.kwin.Scripting", "loadScript", GLib.Variant("(ss)", (f.name, names[-1])))[0]
            if n >= 0 and n not in busy: break
        else: raise RuntimeError("no free script number")
        kwin("/Scripting/Script%d" % n, "org.kde.kwin.Script", "run")
        stop = GLib.timeout_add(4000, loop.quit)
        if not got: loop.run()
        if not got: raise RuntimeError("the window manager didn't answer")
    finally:
        for x in names: kwin("/Scripting", "org.kde.kwin.Scripting", "unloadScript", GLib.Variant("(s)", (x,)))
        for x in files: os.unlink(x)
    return json.loads(got[0])
def procs():
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                if os.stat("/proc/" + p).st_uid == os.getuid():
                    with open("/proc/%s/cmdline" % p, "rb") as f: yield int(p), f.read().decode("utf-8", "replace").rstrip("\0").split("\0")
            except OSError: pass
# Both Vivaldi profiles look the same from outside. A window's profile is remembered from when it opened.
BOOK = RUN + "/jarvis-vivaldi.json"
def loaded():
    seen = set()
    for p, a in procs():
        if a[0].endswith("vivaldi-bin") and not any(x.startswith("--type=") for x in a):
            for fd in os.listdir("/proc/%d/fd" % p):
                try: m = re.search(r"/vivaldi/(Default|Profile \d+)/", os.readlink("/proc/%d/fd/%s" % (p, fd)))
                except OSError: continue
                if m: seen.add(m[1])
    return seen
def profiles(ws, sure=None):
    """{window id: profile, or "" if it can't be told}"""
    mine = [w[0] for w in ws if w[1] == "vivaldi-stable"]
    try: old = json.load(open(BOOK))
    except (OSError, ValueError): old = {"at": [], "win": {}}
    now = loaded() if mine else set()
    fresh = now - set(old["at"])
    win = {}
    for i in mine:
        win[i] = old["win"].get(i) or (sure if sure and i not in old["win"] else list(now)[0] if len(now) == 1 else list(fresh)[0] if len(fresh) == 1 and old["at"] and i not in old["win"] else "")
    with open(BOOK + ".tmp", "w") as f: json.dump({"at": sorted(now), "win": win}, f)
    os.replace(BOOK + ".tmp", BOOK)
    return win
def of(name, ws, prof):
    kinds, how, _ = APPS[name]
    if how.startswith("units:"):   # on while all its services run
        return [name] if subprocess.run(["systemctl", "--user", "is-active", *how[6:].split()], capture_output=True, text=True, timeout=5).stdout.split() == ["active"] * len(how[6:].split()) else []
    ws = [w[0] for w in ws if w[1] in kinds]
    return [w for w in ws if prof.get(w) == how[8:]] if how.startswith("profile:") else ws
def hermes():
    """(its Konsole, Hermes itself, its model server), as lists of process ids: only the ones the dashboard's window started"""
    all_ = dict(procs()); up = {}
    for p in all_:
        try: up[p] = int(open("/proc/%d/stat" % p).read().rsplit(")", 1)[1].split()[1])
        except OSError: pass
    top = [p for p, a in all_.items() if os.path.basename(a[0]) == "konsole" and "jarvis-hermes" in a]
    def under(p):
        while p in up:
            p = up[p]
            if p in top: return True
        return False
    mine = [p for p in all_ if under(p)]
    return top, [p for p in mine if any("/.hermes/" in x for x in all_[p][:2])], [p for p in mine if os.path.basename(all_[p][0]) == "llama-server"]
def ask_to_quit(ps):
    for p in ps:
        try: os.kill(p, signal.SIGTERM)
        except ProcessLookupError: pass
def replay():
    for _, a in procs():
        if a[0].endswith("gpu-screen-recorder") and "-r" in a: return int(a[a.index("-r") + 1])
    return 0
def jarvis(flag):
    """the Jarvis AppImage, the newest one: its file name changes with each update"""
    f = max(glob.glob(os.path.expanduser("~/Applications/Jarvis*.AppImage")), key=os.path.getmtime, default="")
    if not f: done(ok=False, error="The Jarvis AppImage isn't in ~/Applications")
    subprocess.run(["systemd-run", "--user", "--collect", "--quiet", f, flag], timeout=15, capture_output=True, check=True)
if what == "talk": jarvis("--toggle"); done(ok=True)
if what == "look": jarvis("--show"); done(ok=True)
if what in ("open", "close") and APPS[name][1].startswith("units:"):
    r = subprocess.run(["systemctl", "--user", "start" if what == "open" else "stop", *APPS[name][1][6:].split()], capture_output=True, text=True, timeout=40)
    time.sleep(1); done(ok=r.returncode == 0 and bool(of(name, [], {})) == (what == "open"), error=r.stderr[-150:])
ws = windows(); prof = profiles(ws)
if what == "state": done(desktop=True, open=[n for n in APPS if of(n, ws, prof)], replay=replay(), unsure=list(prof.values()).count(""))
if what == "clip":
    s = replay()
    if not s: done(ok=False, error="The screen recorder's replay isn't running")
    r = subprocess.run(["gsr-ui-cli", "replay-save"], capture_output=True, text=True, timeout=15)
    done(ok=r.returncode == 0, seconds=s, error=(r.stderr or r.stdout)[-150:] if r.returncode else "")
kinds, how, tray = APPS[name]
if what == "open":
    old = {w[0] for w in ws}
    if how.startswith("profile:"):
        subprocess.run(["systemd-run", "--user", "--collect", "--quiet", "/usr/bin/vivaldi-stable", "--profile-directory=" + how[8:], "--new-window"], timeout=15, capture_output=True)
    elif how.startswith("game:"):
        subprocess.run(["systemd-run", "--user", "--collect", "--quiet", "steam", "steam://rungameid/" + how[5:]], timeout=15, capture_output=True)
    elif how.startswith("jarvis:"): jarvis(how[7:])
    elif how == "hermes:":
        subprocess.run(["systemd-run", "--user", "--collect", "--quiet", "--working-directory=" + os.path.expanduser("~"), "konsole", "--separate", "--desktopfile", "jarvis-hermes", "-p", "tabtitle=Hermes", "-e", "fish", "-i", "-c", "hermes"], timeout=15, capture_output=True)
    else:
        if how.startswith("newest:"):
            how = os.path.basename(max(glob.glob(os.path.expanduser("~/.local/share/applications/") + how[7:]), key=os.path.getmtime, default="missing.desktop"))[:-8]
        subprocess.Popen(["kstart", "--application", how], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    end = time.time() + 30
    while time.time() < end:
        time.sleep(.7); ws = windows()
        if any(w[1] in kinds and w[0] not in old for w in ws): break
    if how.startswith("profile:"): profiles(ws, how[8:])
    done(ok=any(w[1] in kinds and w[0] not in old for w in ws))
if what == "close":
    if name == "steam":
        if any("SteamLaunch" in a for _, a in procs()): done(ok=False, error="A Steam game is running")
        subprocess.run(["steam", "-shutdown"], timeout=20, capture_output=True); time.sleep(4); done(ok=not of(name, windows(), prof))
    left = of(name, ws, prof)
    if name == "hermes":           # Hermes quits, its launcher then stops the model server, and the window closes by itself
        _, app, model = hermes(); ask_to_quit(app or model); end = time.time() + 15
        while left and time.time() < end: time.sleep(.6); left = of(name, windows(), prof)
        if not left: time.sleep(1); ask_to_quit([p for p in model if os.path.exists("/proc/%d" % p)])      # never leave the model in the GPU
        done(ok=not left, error="Hermes didn't quit" if left else "")
    windows(left); end = time.time() + 8
    while left and time.time() < end: time.sleep(.6); left = of(name, windows(), prof)
    if left: done(ok=False, error="It's still open. It may be asking something on the PC.")
    if tray:                       # its windows are gone, so nothing is waiting to be saved: ask what sits in the tray to quit
        for p, a in procs():
            if (os.path.basename(a[0]).lower() == tray or "/%s/" % tray in (a + [""])[1]) and not any(x.startswith("--type=") for x in a): os.kill(p, signal.SIGTERM)
    done(ok=True)
'''

_lock, _seen = threading.Lock(), [0.0, None]
_wish = {}                         # name: (on, until), while a program is opening or closing


def _do(what, name="", timeout=50):
    r = subprocess.run([*pc_media._ssh_base("heavy"), "python3", "-", what, name], input=HELPER, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{what} {name}: {(r.stderr or 'no answer').strip()[-200:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def status():
    """{name: "on", "off", "starting", "stopping"}, all "pc_off" or "unknown" if the PC can't be asked. Never wakes the PC."""
    with _lock:
        if time.time() - _seen[0] > 4:
            try:
                now = _do("state", timeout=20) if pc_media._up("heavy") else "off"
            except Exception as e:
                print(f"[PCDesktop] status: {type(e).__name__}: {str(e)[-160:]}", flush=True)
                now = None if pc_media._up("heavy") else "off"
            _seen[:] = [time.time(), now]
        now = _seen[1]
    if not isinstance(now, dict) or not now.get("desktop"):
        return dict.fromkeys(NAMES, "pc_off" if now == "off" else "unknown")
    out = {}
    for n in APPS:
        on, (want, until) = n in now["open"], _wish.get(n, (None, 0))
        if want is not None and (on == want or time.time() > until):
            _wish.pop(n, None)
            want = None
        out[n] = ("starting" if want else "stopping") if want is not None else "on" if on else "off"
    out[CLIP] = "on" if now["replay"] else "off"
    out[TALK] = out[LOOK] = "on"               # can be pressed while the desktop is up
    return out


def switch(name, on):
    """Starts opening or closing and returns at once; status() shows how it goes."""
    if name not in NAMES or not isinstance(on, bool):
        return {"ok": False, "error": "That switch doesn't exist"}
    if not pc_media._up("heavy"):
        return {"ok": False, "error": f"{cfg.pc('heavy')} is off"}
    if name not in (CLIP, TALK, LOOK):
        if _wish.get(name, (None, 0))[0] == on and time.time() < _wish[name][1]:
            return {"ok": True}
        _wish[name] = (on, time.time() + WAIT[on])
    threading.Thread(target=_work, args=(name, on), daemon=True).start()
    return {"ok": True}


def _work(name, on):
    what = "clip" if name == CLIP else name if name in (TALK, LOOK) else "open" if on else "close"
    try:
        r = _do(what, name)
        if name == LOOK and r.get("ok") and not rig_hands.ask_in_voice(cfg.OWNER, "What's on my screen?"):
            r = {"ok": False, "error": "The voice window didn't connect"}
        print(f"[PCDesktop] {what} {name}: {'ok' if r.get('ok') else r.get('error') or 'no window appeared'}", flush=True)
        if not r.get("ok"):
            _wish.pop(name, None)
    except Exception as e:
        print(f"[PCDesktop] {what} {name}: {type(e).__name__}: {str(e)[-160:]}", flush=True)
        _wish.pop(name, None)
    _seen[0] = 0.0
