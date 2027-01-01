"""Jarvis meetings, the part on the Mac. One recording at a time. Only the Jarvis server can talk to it, with a password.
It runs inside a sandbox that blocks every connection out except Ollama on this Mac (net.sb)."""
import hmac, json, os, re, shutil, signal, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HOME = os.path.dirname(os.path.abspath(__file__)); JOBS = HOME + "/jobs"; PORT = 8790
C = json.load(open(HOME + "/config.json")); TOKEN = C["token"]; FROM = set(C["allow"])
STAGES = ["audio", "speech", "voices", "frames", "match", "screens", "summary"]; RESULT = ("transcript.json", "screens.json", "summary.json")
LOCK = threading.Lock(); NOW = {"id": None, "proc": None, "stop": False}
def log(*a): print(time.strftime("%F %T"), *a, flush=True)          # never names, words or file names
def folder(i): return f"{JOBS}/{i}"
def load(p, other=None):
    try: return json.load(open(p))
    except (OSError, ValueError): return other
def save(p, v):
    with open(p + ".tmp", "w") as f: json.dump(v, f)
    os.replace(p + ".tmp", p)
def state(i): return load(folder(i) + "/state.json")
def tidy(i, all_=False):
    d = folder(i)
    if all_: shutil.rmtree(d, ignore_errors=True); return
    for n in os.listdir(d) if os.path.isdir(d) else []:
        if n not in RESULT and n not in ("state.json",): (shutil.rmtree if os.path.isdir(f"{d}/{n}") else os.remove)(f"{d}/{n}")
def run(i, stages):
    t0 = time.time(); times = {}; why = None; d = folder(i)
    try:
        for s in stages:
            if NOW["stop"]: why = "Stopped"; break
            for n in ("progress.json", "error.json"):
                if os.path.exists(f"{d}/{n}"): os.remove(f"{d}/{n}")
            save(d + "/state.json", {"status": "running", "stage": s, "stages": stages, "times": times}); t = time.time()
            env = {"PATH": "/opt/homebrew/bin:/usr/bin:/bin", "HOME": os.environ["HOME"], "PYTHONUNBUFFERED": "1", "MEETING_LLM": C.get("model") or "qwen3.5:9b", "TMPDIR": os.environ.get("TMPDIR", "/tmp")}
            with open(d + "/err.txt", "w") as err: p = NOW["proc"] = subprocess.Popen(["/usr/bin/caffeinate", "-i", "/usr/bin/nice", "-n", "10", sys.executable, HOME + "/stages.py", s, d], stdout=subprocess.DEVNULL, stderr=err, env=env, start_new_session=True)
            code = p.wait(); times[s] = round(time.time() - t, 1)
            if NOW["stop"]: why = "Stopped"; break
            if code:
                why = load(d + "/error.json") or "Something went wrong on the Mac while working on this recording"
                tail = open(d + "/err.txt", errors="replace").read().strip().splitlines()[-1:]; log("job", i[:6], "stage", s, "failed, code", code, tail[0].split(":")[0][:60] if tail else ""); break
            if s == stages[-1] or s == "frames": pass
            if s == "frames": os.remove(d + "/recording")     # its sound and picture have both been read
            if s == "voices" and os.path.exists(d + "/audio.wav"): os.remove(d + "/audio.wav")
    except Exception as e: why = "Something went wrong on the Mac"; log("job", i[:6], type(e).__name__)
    finally:
        tidy(i); save(d + "/state.json", {"status": "error" if why else "done", "error": why, "times": times, "seconds": round(time.time() - t0)}); log("job", i[:6], "ended", why or "ok", times)
        with LOCK: NOW.update(id=None, proc=None, stop=False)
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(s, *a): pass
    def say(s, v, code=200):
        b = json.dumps(v).encode(); s.send_response(code); s.send_header("Content-Type", "application/json"); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def ok(s):
        if s.client_address[0] in FROM and hmac.compare_digest(s.headers.get("X-Token", ""), TOKEN): return True
        s.close_connection = True; s.say({"error": "no"}, 403); return False
    def job(s):
        m = re.fullmatch(r"/jobs/([0-9a-f]{32})(?:/(file|start|result))?", s.path.split("?")[0]); return (m[1], m[2]) if m else (None, None)
    def body(s): return json.loads(s.rfile.read(int(s.headers.get("Content-Length") or 0)) or b"{}")
    def do_GET(s):
        if not s.ok(): return
        if s.path == "/health": return s.say({"ok": True, "busy": NOW["id"], "free": shutil.disk_usage(JOBS).free})
        i, what = s.job(); st = i and state(i)
        if not st: return s.say({"status": "none"}, 404)
        if what == "result": return s.say({n[:-5]: load(f"{folder(i)}/{n}") for n in RESULT})
        if st["status"] == "running":
            if NOW["id"] != i: st = {"status": "error", "error": "The Mac's meeting service restarted before this was finished"}
            else: st.update(load(folder(i) + "/progress.json", {"share": 0}))
        s.say(st)
    def do_PUT(s):
        if not s.ok(): return
        i, what = s.job(); n = int(s.headers.get("Content-Length") or 0)
        if what != "file" or not n: return s.say({"error": "no"}, 404)
        if shutil.disk_usage(JOBS).free < n * 1.5 + 5e9: s.close_connection = True; return s.say({"error": "The Mac is low on disk space, so it can't take this recording"}, 507)
        os.makedirs(folder(i), mode=0o700, exist_ok=True); left = n
        with open(folder(i) + "/recording", "wb") as f:
            while left:
                b = s.rfile.read(min(1 << 20, left))
                if not b: break
                f.write(b); left -= len(b)
        if left: tidy(i, True); s.close_connection = True; return
        s.say({"ok": True})
    def do_POST(s):
        if not s.ok(): return
        i, what = s.job(); b = s.body()
        if what != "start": return s.say({"error": "no"}, 404)
        stages = [x for x in STAGES if x in b.get("stages", STAGES)]
        with LOCK:
            if NOW["id"]: return s.say({"error": "busy"}, 409)
            NOW["id"] = i
        os.makedirs(folder(i), mode=0o700, exist_ok=True); save(folder(i) + "/options.json", b.get("options") or {})
        for n in ("transcript", "screens"):
            if b.get(n): save(f"{folder(i)}/{n}.json", b[n])
        save(folder(i) + "/state.json", {"status": "running", "stage": stages[0], "stages": stages}); threading.Thread(target=run, args=(i, stages), daemon=True).start(); log("job", i[:6], "started", stages); s.say({"ok": True})
    def do_DELETE(s):
        if not s.ok(): return
        i, _ = s.job()
        if not i: return s.say({"error": "no"}, 404)
        if NOW["id"] == i:
            NOW["stop"] = True; p = NOW["proc"]
            if p and p.poll() is None: os.killpg(p.pid, signal.SIGTERM)
            for _ in range(50):
                if NOW["id"] != i: break
                time.sleep(.1)
        tidy(i, True); s.say({"ok": True})
if __name__ == "__main__":
    os.makedirs(JOBS, mode=0o700, exist_ok=True); os.umask(0o077)
    for n in os.listdir(JOBS):
        if re.fullmatch(r"[0-9a-f]{32}", n) and (state(n) or {}).get("status") != "done": tidy(n, True)
    def sweep():
        while True:
            for n in os.listdir(JOBS):
                if re.fullmatch(r"[0-9a-f]{32}", n) and n != NOW["id"] and time.time() - os.path.getmtime(f"{JOBS}/{n}") > 86400: tidy(n, True)
            time.sleep(3600)
    threading.Thread(target=sweep, daemon=True).start(); log("ready"); ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
