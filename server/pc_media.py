"""Starts and stops the image and video apps on the Heavy and Light PCs.

An app Jarvis starts for a job is closed when the last job using it ends. An app that was already on is left on.
Everything runs over SSH with a fixed helper; nothing sent by a browser ever becomes part of a command."""
from jarvis_settings import SIR
import json
import os
import subprocess
import threading
import time

import jarvis_settings as cfg

APPS = {
    "heavy_sd":    {"tier": "heavy", "kind": "image", "name": "Stable Diffusion", "unit": "jarvis-sd.service",        "port": 7860},
    "heavy_video": {"tier": "heavy", "kind": "video", "name": "FreeVideo",        "unit": "jarvis-freevideo.service", "port": 8188},
    "light_sd":    {"tier": "light", "kind": "image", "name": "Stable Diffusion", "unit": "stable-diffusion.service", "port": 7860},
    "light_video": {"tier": "light", "kind": "video", "name": "Wan video",        "unit": "comfyui-wan.service",      "port": 8188},
}
PC = {t: cfg.pc(t) for t in ("heavy", "light")}
HEAVY_LOCAL = "127.0.0.2"          # the Heavy apps listen only on that PC; SSH tunnels bring them to this address
START_WAIT = 360                   # seconds for a cold start
OLLAMA_WAIT = 120                  # seconds to let Ollama finish an answer
IDLE_CLOSE = 600                   # an app left on by a Jarvis that restarted is closed after this long

# Runs on the PC as `python3 - <what> <args>` and prints one line of JSON. The arguments come from APPS only.
HELPER = r'''
import json, os, re, subprocess, sys, time, urllib.request
what, args = sys.argv[1], sys.argv[2:]
def run(*c, t=20):
    try: return subprocess.run(c, capture_output=True, text=True, timeout=t).stdout
    except Exception: return ""
def http(url, body=None, t=4):
    data = None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data, {"Content-Type": "application/json"}), timeout=t) as r:
        return json.loads(r.read() or b"null")
def read(path):
    try:
        with open(path, "rb") as f: return f.read().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError: return ""
def show(unit):
    d = dict(l.split("=", 1) for l in run("systemctl", "--user", "show", unit, "-p", "LoadState,ActiveState,InvocationID,ControlGroup").splitlines() if "=" in l)
    return d
def state(unit, port):
    d = show(unit); out = {"load": d.get("LoadState"), "active": d.get("ActiveState"), "inv": d.get("InvocationID"), "ready": False, "busy": False}
    if out["active"] == "active":
        try:
            if port == "7860":
                out["busy"] = (http("http://127.0.0.1:7860/sdapi/v1/progress?skip_current_image=true")["state"].get("job_count") or 0) != 0
            else:
                out["busy"] = bool(http("http://127.0.0.1:%s/queue" % port)["queue_running"])
            out["ready"] = True
        except Exception as e: out["why"] = type(e).__name__
    return out
def memory():
    gpu = run("nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits").strip().split(",")
    ram = int(re.search(r"MemAvailable:\s+(\d+)", read("/proc/meminfo"))[1]) // 1024
    return {"gpu_used": int(gpu[0]) if gpu[0].strip().isdigit() else None, "gpu_total": int(gpu[1]) if len(gpu) > 1 else None, "ram_free": ram}
def pids(): return [p for p in os.listdir("/proc") if p.isdigit()]
def runners(): return [p for p in pids() if re.search(r"ollama\S* +(runner|serve)|llama-server", read("/proc/%s/cmdline" % p))]
def ticks(ps):
    n = 0
    for p in ps:
        s = read("/proc/%s/stat" % p).rpartition(")")[2].split()
        if len(s) > 12: n += int(s[11]) + int(s[12])
    return n
def look(units):
    out = {"game": None, "models": [], "ollama_busy": False, **memory()}
    for p in pids():
        c = read("/proc/%s/cmdline" % p)
        if "SteamLaunch" in c and "AppId=" in c and "python3 -" not in c:
            m = re.search(r"steamapps/common/([^/]+)/", c); out["game"] = m[1] if m else "a Steam game"; break
    if not out["game"]:
        for line in run("nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits").splitlines():
            p, _, mb = line.partition(","); p = p.strip(); mb = int(mb) if mb.strip().isdigit() else 0
            c = read("/proc/%s/cmdline" % p).strip(); g = read("/proc/%s/cgroup" % p)
            if not c or any(u in g for u in units) or "ollama" in c: continue
            name = re.split(r"[\\/]", re.split(r"\.exe\b", c, flags=re.I)[0])[-1] if re.search(r"\.exe\b", c, re.I) else os.path.basename(c.split(" ")[0])
            if (re.search(r"\.exe\b", c, re.I) and mb > 300) or mb >= 1500: out["game"] = "Hermes's model" if "llama-server" in c and "8080" in c else name[:60]; break
    try: out["models"] = [m["name"] for m in http("http://127.0.0.1:11434/api/ps").get("models") or []]
    except Exception: pass
    if out["models"]:
        ps = runners(); a = ticks(ps); time.sleep(1.5); out["ollama_busy"] = ticks(ps) - a > 0.3 * 1.5 * os.sysconf("SC_CLK_TCK")
    return out
if what == "state":
    out = {args[i]: state(args[i], args[i + 1]) for i in range(0, len(args), 2)}
elif what == "look":
    out = look(args)
elif what == "free":                       # unload idle Ollama models and whatever the PC's other app holds
    unit, port = args; done = []
    for m in look([])["models"]:
        try: http("http://127.0.0.1:11434/api/generate", {"model": m, "keep_alive": 0}, 60); done.append(m)
        except Exception: pass
    for _ in range(20):
        try:
            if not http("http://127.0.0.1:11434/api/ps").get("models"): break
        except Exception: break
        time.sleep(1)
    if show(unit).get("ActiveState") == "active":
        try: http("http://127.0.0.1:%s%s" % (port, "/sdapi/v1/unload-checkpoint" if port == "7860" else "/free"), {} if port == "7860" else {"unload_models": True, "free_memory": True}, 60)
        except Exception: pass
        time.sleep(2)
    out = {"unloaded": done, **memory()}
elif what == "start":
    run("systemctl", "--user", "reset-failed", args[0]); run("systemctl", "--user", "start", "--no-block", args[0]); time.sleep(.5)
    out = show(args[0])
elif what == "interrupt":
    out = {}
    try: http("http://127.0.0.1:%s%s" % (args[1], "/sdapi/v1/interrupt" if args[1] == "7860" else "/interrupt"), {}, 5)
    except Exception: pass
    if args[1] != "7860":
        try: http("http://127.0.0.1:%s/queue" % args[1], {"clear": True}, 5)
        except Exception: pass
elif what == "stop":
    group = show(args[0]).get("ControlGroup") or ""; run("systemctl", "--user", "stop", args[0], t=60); time.sleep(1)
    left = read("/sys/fs/cgroup%s/cgroup.procs" % group).split() if group else []
    out = {"active": show(args[0]).get("ActiveState"), "left": left, **memory()}
elif what == "why":
    lines = [l.strip() for l in run("journalctl", "--user", "-u", args[0], "-n", "30", "-o", "cat", "--no-pager").splitlines() if l.strip()]
    bad = [l for l in lines if re.search(r"error|exception|failed|no such|not found", l, re.I)]
    out = {"why": (bad or lines or [""])[-1][:200]}
print(json.dumps(out))
'''


class MediaError(Exception):
    """Something the person should be told, in plain words."""


def managed(tier):
    """Does Jarvis start and stop the apps there itself? Only with an SSH login (DEVICEn_SSH_USER) and the services from deploy/. Without it they are used as they are."""
    return bool(cfg.DEVICES[tier]["ssh_user"]) and cfg.env_on(f"DEVICE{1 if tier == 'heavy' else 2}_MANAGE_APPS")


def tunnels():
    return managed("heavy")


_ip, _hooks, _state_file = {}, {}, None
_mutex = threading.RLock()                                        # guards the small dictionaries below
_pc_lock = {t: threading.Lock() for t in PC}                      # one start or stop at a time on each PC
_jobs = {a: 0 for a in APPS}                                      # jobs using, or waiting for, an app
_owned = {}                                                       # app -> the run Jarvis started (kept on disk)
_phase, _cancelled, _note, _idle_since, _tunnels = {}, set(), {}, {}, {}
_seen = {t: (0.0, None) for t in PC}
_look_lock = {t: threading.Lock() for t in PC}


def _log(text):
    print(f"[PCMedia] {text}", flush=True)


def setup(heavy_ip, light_ip, state_file, wake, touch_light):
    """wake(tier) -> bool turns a PC on. touch_light() restarts the Light PC's idle counter."""
    global _state_file
    _ip.update(heavy=heavy_ip, light=light_ip)
    _hooks.update(wake=wake, touch=touch_light)
    _state_file = state_file
    try:
        with open(state_file) as f:
            _owned.update({a: v for a, v in json.load(f).items() if a in APPS})
    except (OSError, ValueError):
        pass
    if _owned:
        _log(f"left on by the last run: {', '.join(_owned)}; closing after {IDLE_CLOSE // 60} idle minutes")
    threading.Thread(target=_janitor, daemon=True, name="pc-media-janitor").start()


def _save():
    with _mutex:
        tmp = _state_file + ".tmp"
        with open(tmp, "w") as f:
            json.dump(_owned, f)
        os.replace(tmp, _state_file)


def _up(tier):
    try:
        return subprocess.run(["ping", "-c", "1", "-W", "1", _ip[tier]], capture_output=True, timeout=4).returncode == 0
    except Exception:
        return False


def _ssh_base(tier, share=True):
    keep = ["-o", "ControlMaster=auto", "-o", "ControlPath=/tmp/pcmedia-%C", "-o", "ControlPersist=60"] if share else ["-o", "ControlPath=none"]
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "StrictHostKeyChecking=accept-new", "-o", "ServerAliveInterval=4",
            "-o", "ServerAliveCountMax=3", *keep, f"{cfg.DEVICES[tier]['ssh_user']}@{_ip[tier]}"]


def _do(tier, what, *args, timeout=30):
    r = subprocess.run([*_ssh_base(tier), "python3", "-", what, *map(str, args)], input=HELPER, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{what} on {tier}: {(r.stderr or 'no answer').strip()[-200:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def _states(tier):
    args = [x for a in APPS.values() if a["tier"] == tier for x in (a["unit"], a["port"])]
    got = _do(tier, "state", *args, timeout=20)
    return {k: got[a["unit"]] for k, a in APPS.items() if a["tier"] == tier}


def app_for(tier, kind):
    return next((k for k, a in APPS.items() if a["tier"] == tier and a["kind"] == kind), None)


def _other(app):
    return next(k for k, a in APPS.items() if a["tier"] == APPS[app]["tier"] and k != app)


# ---- tunnels to the Heavy PC
def _tunnel(app, on):
    a = APPS[app]
    if a["tier"] != "heavy":
        return
    with _mutex:
        p = _tunnels.get(app)
        if not on:
            if p:
                p.terminate()
                _tunnels.pop(app, None)
            return
        if p and p.poll() is None:
            return
        _tunnels[app] = subprocess.Popen([*_ssh_base("heavy", False)[:-1], "-N", "-o", "ExitOnForwardFailure=yes", "-L",
                                          f"{HEAVY_LOCAL}:{a['port']}:127.0.0.1:{a['port']}", f"{cfg.DEVICES['heavy']['ssh_user']}@{_ip['heavy']}"],
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---- before, during and after a job
def _check_cancel(app):
    if app in _cancelled:
        raise MediaError(f"{APPS[app]['name']} was switched off, so I stopped{SIR}.")


def _make_room(app, say):
    """Refuse if a game has the GPU, let Ollama finish, then unload idle models."""
    a, tier = APPS[app], APPS[app]["tier"]
    units, until, told = [x["unit"] for x in APPS.values() if x["tier"] == tier], time.time() + OLLAMA_WAIT, False
    while True:
        _check_cancel(app)
        s = _do(tier, "look", *units)
        if s["game"]:
            raise MediaError(f"{s['game']} is using the GPU on {PC[tier]}{SIR}, so I didn't start {a['name']}. Close it and try again.")
        if not s["ollama_busy"]:
            break
        if time.time() > until:
            raise MediaError(f"Ollama on {PC[tier]} has been busy answering for 2 minutes{SIR}, so I didn't start {a['name']}. Try again when it's done.")
        if not told:
            say("Waiting for Ollama to finish...")
            told = True
        time.sleep(3)
    o = APPS[_other(app)]
    f = _do(tier, "free", o["unit"], o["port"], timeout=150)
    _log(f"{tier}: unloaded {f['unloaded'] or 'no Ollama models'}; {(f['gpu_total'] or 0) - (f['gpu_used'] or 0)} MB of GPU memory free for {a['name']}")


def _bring_up(app, say, own):
    """Start the app if it is off and wait for its API. Called with the PC's lock held. True if this call started it."""
    a, tier, t0, started = APPS[app], APPS[app]["tier"], time.time(), False
    s = _states(tier)[app]
    if s["load"] == "not-found":
        raise MediaError(f"{a['name']} isn't installed on {PC[tier]}{SIR}.")
    if s["active"] not in ("active", "activating", "reloading"):
        started = True
        say(f"Starting {a['name']}...")
        with _mutex:
            _phase[app] = "starting"
            _note.pop(app, None)
            if own:                                               # written down first, so a restart can't lose it
                _owned[app] = {"inv": None, "at": int(time.time())}
                _save()
        inv = _do(tier, "start", a["unit"]).get("InvocationID")
        if own:
            with _mutex:
                if app in _owned:
                    _owned[app]["inv"] = inv
                    _save()
    until = time.time() + START_WAIT
    while not s["ready"]:
        _check_cancel(app)
        if time.time() > until:
            raise MediaError(f"{a['name']} on {PC[tier]} didn't answer within {START_WAIT // 60} minutes{SIR}.")
        if started or s["active"] != "active":
            say(f"Starting {a['name']}...")
        time.sleep(2)
        s = _states(tier)[app]
        if s["active"] in ("failed", "inactive"):
            _check_cancel(app)
            raise MediaError(f"{a['name']} stopped while starting on {PC[tier]}{SIR}: {_do(tier, 'why', a['unit'])['why']}")
    if started:
        _log(f"{app} is up after {time.time() - t0:.0f}s")
    return started


def _close(app):
    a = APPS[app]
    _tunnel(app, False)
    r = _do(a["tier"], "stop", a["unit"], timeout=80)
    if r["active"] == "active" or r["left"]:
        raise RuntimeError(f"{app} is still {r['active']}, processes left: {r['left']}")
    _log(f"{app} closed; GPU memory in use {r['gpu_used']} MB, RAM available {r['ram_free']} MB")
    with _mutex:
        _owned.pop(app, None)
        _save()


class Job:
    """with Job("heavy", "image", say): ...  Raises MediaError if the app can't be used."""
    def __init__(self, tier, kind, say=None):
        self.app, self.tier, self.say, self.failed = app_for(tier, kind), tier, say or (lambda text: None), False

    @property
    def cancelled(self):
        return self.app in _cancelled

    def __enter__(self):
        with _mutex:
            if self.cancelled and not _jobs[self.app]:
                _cancelled.discard(self.app)
            _jobs[self.app] += 1
        try:
            if not _up(self.tier):
                self.say(f"Waking {PC[self.tier]}...")
                if not _hooks["wake"](self.tier):
                    raise MediaError(f"{PC[self.tier]} wouldn't come online{SIR}, so I can't do that there.")
            with _pc_lock[self.tier]:
                _check_cancel(self.app)
                for i in range(10):                              # just after a wake, SSH can need a moment
                    try:
                        s = _states(self.tier)[self.app]
                        break
                    except Exception:
                        if i == 9:
                            raise
                        time.sleep(3)
                if not (_jobs[self.app] > 1 and s["busy"]):
                    _make_room(self.app, self.say)
                _bring_up(self.app, self.say, own=True)
                _tunnel(self.app, True)
                _phase.pop(self.app, None)
            if self.tier == "heavy":
                self._wait_tunnel()
            self.say("")
            return self
        except BaseException as e:
            self.failed = True
            self._leave()
            if isinstance(e, MediaError) or not isinstance(e, Exception):
                raise
            _log(f"{self.app}: {type(e).__name__}: {e}")
            raise MediaError(f"I couldn't get {APPS[self.app]['name']} ready on {PC[self.tier]}{SIR} ({type(e).__name__}).") from e

    def _wait_tunnel(self):
        import socket
        for _ in range(40):
            try:
                socket.create_connection((HEAVY_LOCAL, APPS[self.app]["port"]), timeout=2).close()
                return
            except OSError:
                time.sleep(.5)
        raise MediaError(f"The connection to {PC['heavy']} didn't open{SIR}. Try again in a moment.")

    def __exit__(self, *exc):
        if exc[0]:
            self.failed = True
        self._leave()
        return False

    def _leave(self):
        app = self.app
        with _pc_lock[self.tier]:
            with _mutex:
                _jobs[app] -= 1
                last, own = _jobs[app] == 0, app in _owned
                _phase.pop(app, None)
            try:
                if last and own:
                    _close(app)
                elif self.failed and last and _up(self.tier):    # it stays on, but mustn't keep working on a dead job
                    _do(self.tier, "interrupt", APPS[app]["unit"], APPS[app]["port"])
            except Exception as e:                               # the janitor tries again
                _log(f"closing {app}: {type(e).__name__}: {e}")
            finally:
                if last:
                    _tunnel(app, False)
                    with _mutex:
                        _cancelled.discard(app)
                _seen[self.tier] = (0.0, None)


def gave_up(app):
    """While waiting for a result: why it will never come, or None."""
    if app in _cancelled:
        return "it was switched off"
    try:
        s = _states(APPS[app]["tier"])[app]
        return None if s["active"] in ("active", "activating") else "the app stopped"
    except Exception:
        return None


# ---- the switches on the Home Assistant page
def status():
    """What each switch shows. Only pings and looks: it never wakes a PC and isn't counted as use."""
    def look(tier):
        with _look_lock[tier]:
            if time.time() - _seen[tier][0] > 4:
                try:
                    now = _states(tier) if _up(tier) else "off"
                except Exception as e:
                    _log(f"status of {tier}: {type(e).__name__}")
                    now = "off" if not _up(tier) else None
                _seen[tier] = (time.time(), now)
    ts = [threading.Thread(target=look, args=(t,)) for t in PC]
    [t.start() for t in ts]
    [t.join(25) for t in ts]
    out = []
    for app, a in APPS.items():
        now = _seen[a["tier"]][1]
        if now == "off":
            st = "pc_off"
        elif now is None:
            st = "unknown"
        else:
            s = now[app]
            if _phase.get(app):
                st = _phase[app]
            elif s["load"] == "not-found":
                st = "missing"
            elif s["active"] in ("active", "activating", "reloading"):
                st = "starting" if not s["ready"] and not _jobs[app] else "working" if s["busy"] or _jobs[app] else "on"
            elif s["active"] == "deactivating":
                st = "stopping"
            else:
                st = "off"
        out.append({"app": app, "pc": PC[a["tier"]], "name": a["name"], "state": st, "note": _note.get(app, "")})
    return out


def switch(app, on, sure=False):
    """Returns {"ok": ...}. Starting carries on in the background; status() shows how it goes."""
    if app not in APPS or not isinstance(on, bool):
        return {"ok": False, "error": "That switch doesn't exist"}
    a = APPS[app]
    if not _up(a["tier"]):
        return {"ok": False, "error": f"{PC[a['tier']]} is off"}
    if a["tier"] == "light":
        _hooks["touch"]()
    _seen[a["tier"]] = (0.0, None)
    if on:
        with _mutex:
            if _phase.get(app):
                return {"ok": True}
            if _jobs[_other(app)]:
                return {"ok": False, "error": f"{APPS[_other(app)]['name']} is working there. Try again when it's done."}
            if app in _owned:                                    # Jarvis opened it for a job; now it's yours
                _owned.pop(app)
                _save()
            if _jobs[app]:
                return {"ok": True}
            _phase[app] = "starting"
            _cancelled.discard(app)
            _note.pop(app, None)
        threading.Thread(target=_switch_on, args=(app,), daemon=True).start()
        return {"ok": True}
    working = _jobs[app] > 0
    if not working:
        try:
            working = _states(a["tier"])[app]["busy"]
        except Exception as e:
            return {"ok": False, "error": f"{PC[a['tier']]} isn't answering ({type(e).__name__})"}
    if working and not sure:
        return {"ok": True, "confirm": True}
    with _mutex:
        if _jobs[app] or _phase.get(app) == "starting":
            _cancelled.add(app)
        _phase[app] = "stopping"
        _note.pop(app, None)
    threading.Thread(target=_switch_off, args=(app, working), daemon=True).start()
    return {"ok": True}


def _switch_on(app):
    a = APPS[app]
    try:
        with _pc_lock[a["tier"]]:
            _make_room(app, lambda text: None)
            _bring_up(app, lambda text: None, own=False)
        _log(f"{app} switched on")
    except Exception as e:
        text = str(e).replace(SIR or "\0", "") if isinstance(e, MediaError) else f"Couldn't start it ({type(e).__name__})"
        if app not in _cancelled:
            _note[app] = text
        _log(f"switching {app} on: {text}")
        try:                                                     # don't leave a half-started app behind
            if app in _cancelled or not _states(a["tier"])[app]["ready"]:
                _do(a["tier"], "stop", a["unit"], timeout=80)
        except Exception:
            pass
    finally:
        with _mutex:
            if _phase.get(app) == "starting":
                _phase.pop(app)
            if not _jobs[app]:
                _cancelled.discard(app)
        _seen[a["tier"]] = (0.0, None)


def _switch_off(app, working):
    a = APPS[app]
    try:
        if working:
            _do(a["tier"], "interrupt", a["unit"], a["port"])
            time.sleep(1)
        _close(app)                                              # not under the PC's lock: a job may be holding it
        _log(f"{app} switched off{' in the middle of a job' if working else ''}")
    except Exception as e:
        _note[app] = f"Couldn't close it ({type(e).__name__})"
        _log(f"switching {app} off: {type(e).__name__}: {e}")
    finally:
        with _mutex:
            if _phase.get(app) == "stopping":
                _phase.pop(app)
        _seen[a["tier"]] = (0.0, None)


# ---- after a restart
def _tidy():
    for app in list(_owned):
        a = APPS[app]
        if _jobs[app] or _phase.get(app) or not _up(a["tier"]):
            _idle_since.pop(app, None)
            continue
        s, inv = _states(a["tier"])[app], _owned.get(app, {}).get("inv")
        if s["active"] in ("inactive", "failed") or (inv and s["inv"] != inv):      # already closed, or started again by someone else
            with _mutex:
                _owned.pop(app, None)
                _save()
        elif s["busy"]:
            _idle_since.pop(app, None)
        elif time.monotonic() - _idle_since.setdefault(app, time.monotonic()) >= IDLE_CLOSE:
            with _pc_lock[a["tier"]]:
                if not _jobs[app] and app in _owned:
                    _log(f"{app} was left on by an earlier run and is idle: closing it")
                    _close(app)
            _idle_since.pop(app, None)


def _janitor():
    while True:
        time.sleep(30)
        try:
            _tidy()
        except Exception as e:
            _log(f"tidying: {type(e).__name__}: {e}")
