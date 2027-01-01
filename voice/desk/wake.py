#!/usr/bin/env python3
"""
Hands-free on a Mac: hears "hey jarvis" and hands the microphone to the voice page open on this Mac (or runs a Shortcut).
openWakeWord runs on the Mac itself; nothing is sent anywhere until the wake word is heard, and then only to your own voice program.

    python3 wake.py --list-devices        find your microphone's number or name
    export JARVIS_MIC="USB"               part of its name (numbers can change)
    python3 wake.py --tune                say "hey jarvis" the way you would, and watch the scores
    python3 wake.py --record              optional: record about 20 clips of your own voice
    python3 wake.py --train-verifier      optional: then it answers to you rather than to the TV
    python3 wake.py                       listen
Other: --list (shortcuts), --test (run the shortcut once, no microphone)
"""

import argparse
import datetime
import glob
import os
import subprocess
import sys
import time
import wave

# ----------------------------------------------------------------- config (env vars override)
HERE = os.path.dirname(os.path.abspath(__file__))
SHORTCUT_NAME = os.getenv("JARVIS_SHORTCUT", "Jarvis")
MODE = os.getenv("JARVIS_MODE", "duplex").strip().lower()          # "duplex" (browser AEC tab) or "shortcut"
DESK_MUTE_FLAG = os.getenv("JARVIS_DESK_MUTE_FLAG", os.path.expanduser("~/.jarvis_desk_muted"))
VOICE_HTTP_URL = os.getenv("JARVIS_VOICE_HTTP_URL", "http://127.0.0.1:8770").rstrip("/")
DUPLEX_TAIL = float(os.getenv("JARVIS_DUPLEX_TAIL", "0.35"))       # brief settle delay after browser releases CoreAudio
OWW_MODEL = os.getenv("JARVIS_OWW_MODEL", "hey_jarvis")
MIC = os.getenv("JARVIS_MIC", "")                                  # device number or part of its name
OWW_THRESHOLD = float(os.getenv("JARVIS_OWW_THRESHOLD", "0.35"))   # one frame at/above this fires...
OWW_SOFT = float(os.getenv("JARVIS_OWW_SOFT", "0.22"))             # ...or two frames within the hold window above this
HOLD_FRAMES = int(os.getenv("JARVIS_OWW_HOLD", "4"))               # ~320 ms window for the two-frame rule
OWW_COOLDOWN = float(os.getenv("JARVIS_OWW_COOLDOWN", "2.0"))
VAD = float(os.getenv("JARVIS_VAD", "0.4"))                        # 0 disables; needs speech present to fire
AGC_TARGET = float(os.getenv("JARVIS_AGC_TARGET", "0.30"))         # target peak level after gain (0..1)
AGC_MAX_GAIN = float(os.getenv("JARVIS_AGC_MAX", "12"))            # never boost more than this
VERIFIER = os.getenv("JARVIS_VERIFIER", os.path.join(HERE, "jarvis_verifier.pkl"))
VERIFIER_THRESHOLD = float(os.getenv("JARVIS_VERIFIER_THRESHOLD", "0.3"))
SAMPLES_DIR = os.getenv("JARVIS_SAMPLES", os.path.join(HERE, "wake_samples"))
SAMPLE_RATE = 16000
CHUNK = 1280                                                        # 80 ms, openWakeWord's frame size
# `shortcuts run` waits until the Shortcut finishes (dictation, reply, playback, and any "Run Jarvis"
# follow-up), so the mic is reopened shortly after it returns. The Shortcut is never killed for running
# long; JARVIS_SHORTCUT_MAX is only a safety net for a Shortcut that hangs.
SHORTCUT_TAIL = float(os.getenv("JARVIS_SHORTCUT_TAIL", "1.0"))     # seconds after it ends before listening
SHORTCUT_MAX = float(os.getenv("JARVIS_SHORTCUT_MAX", "900"))       # 15 min safety net
CHIME = os.getenv("JARVIS_CHIME", "0") == "1"
LOG_FILE = os.getenv("JARVIS_LOG_FILE", os.path.join(HERE, "jarvis_wake.log"))
_LOG_FH = None


def log(msg):
    global _LOG_FH
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    if _LOG_FH is None:
        try:
            _LOG_FH = open(LOG_FILE, "a", buffering=1)
        except Exception:
            _LOG_FH = False
    if _LOG_FH:
        try:
            _LOG_FH.write(line + "\n")
        except Exception:
            pass


# ----------------------------------------------------------------- audio helpers
def pick_device():
    """Return the input device index for JARVIS_MIC (number or name fragment), or None for default."""
    import sounddevice as sd
    if not MIC:
        return None
    devices = sd.query_devices()
    if MIC.isdigit():                             # numbers change between SSH and desktop sessions
        i = int(MIC)
        if i < len(devices) and devices[i]["max_input_channels"] > 0:
            return i
        log(f"device {MIC} can't record (numbers change between sessions; use part of the name, "
            f"e.g. JARVIS_MIC=USB); using the default input")
        return None
    for i, d in enumerate(devices):
        if d["max_input_channels"] > 0 and MIC.lower() in d["name"].lower():
            return i
    log(f"no input device matching '{MIC}'; using the default input")
    return None


def list_devices():
    import sounddevice as sd
    default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            mark = "  <- default" if i == default_in else ""
            print(f"{i:3}  {d['name']}  ({int(d['default_samplerate'])} Hz){mark}")


class AutoGain:
    """Slow automatic gain: tracks recent peaks and scales quiet input up towards AGC_TARGET."""

    def __init__(self, target=AGC_TARGET, max_gain=AGC_MAX_GAIN):
        self.target, self.max_gain, self.gain, self.env = target, max_gain, 1.0, 0.0

    def __call__(self, chunk):
        import numpy as np
        peak = float(np.max(np.abs(chunk))) if chunk.size else 0.0
        # envelope: rise fast, fall slowly (so speech sets the level, silence doesn't pump the gain)
        self.env = max(peak, self.env * 0.995)
        if self.env > 1e-4:
            want = min(self.max_gain, max(1.0, self.target / self.env))
            self.gain += (want - self.gain) * 0.05
        g = min(self.gain, 0.9 / peak) if peak > 0 else self.gain   # never clip a sudden loud word
        return np.clip(chunk * g, -1.0, 1.0)


def open_stream(device):
    import sounddevice as sd
    return sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=CHUNK, device=device)


def to_pcm(chunk):
    import numpy as np
    return (chunk * 32767).astype(np.int16)


def base_model_path():
    """File path of the wake-word model (the verifier is keyed by its file name, e.g. hey_jarvis_v0.1)."""
    import openwakeword
    info = getattr(openwakeword, "models", {}).get(OWW_MODEL)
    return info["model_path"].replace(".tflite", ".onnx") if info else OWW_MODEL


def load_model(use_verifier=True):
    from openwakeword.model import Model
    kwargs = {"inference_framework": "onnx"}
    if VAD > 0:
        kwargs["vad_threshold"] = VAD
    try:
        oww = Model(wakeword_models=[OWW_MODEL], **kwargs)
    except TypeError:                               # older openWakeWord without vad/verifier options
        log("this openWakeWord version lacks VAD/verifier options; running without them")
        kwargs = {"inference_framework": "onnx"}
        oww = Model(wakeword_models=[OWW_MODEL], **kwargs)
    if use_verifier and os.path.exists(VERIFIER):
        # the verifier must be keyed by the name this openWakeWord gave the model (e.g. 'hey_jarvis')
        key = next(iter(oww.models))
        kwargs.update(custom_verifier_models={key: VERIFIER}, custom_verifier_threshold=VERIFIER_THRESHOLD)
        try:
            oww = Model(wakeword_models=[OWW_MODEL], **kwargs)
        except Exception as e:
            log(f"verifier not loaded ({e}); continuing without it")
            kwargs.pop("custom_verifier_models", None)
    extras = []
    if "vad_threshold" in kwargs:
        extras.append(f"vad={VAD}")
    if "custom_verifier_models" in kwargs:
        extras.append(f"verifier={os.path.basename(VERIFIER)}")
    log(f"model ready: {list(oww.models.keys())} {' '.join(extras)}")
    return oww


class Trigger:
    """Fires on one frame >= threshold, or two frames >= soft threshold within the hold window."""

    def __init__(self):
        self.recent = []

    def __call__(self, score):
        self.recent = (self.recent + [score])[-HOLD_FRAMES:]
        if score >= OWW_THRESHOLD:
            return True
        return sum(1 for s in self.recent if s >= OWW_SOFT) >= 2

    def reset(self):
        self.recent = []


# ----------------------------------------------------------------- HUD events
def _hud_settings():
    """The brain service's address and token, so the HUD can show 'listening' (optional, never blocks)."""
    url = os.getenv("JARVIS_HUD_URL", "http://127.0.0.1:8787")
    token = os.getenv("JARVIS_HUD_TOKEN", "")
    if not token:
        try:
            for line in open(os.path.expanduser("~/mac-brain-ask/ask.env")):
                if line.strip().startswith("TOKEN="):
                    token = line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            pass
    return url.rstrip("/"), token


HUD_URL, HUD_TOKEN = _hud_settings()


def hud_event(kind):
    if not HUD_TOKEN or os.getenv("JARVIS_HUD", "1") == "0":
        return
    import threading
    import urllib.parse
    import urllib.request

    def send():
        try:
            q = urllib.parse.urlencode({"type": kind, "token": HUD_TOKEN})
            urllib.request.urlopen(f"{HUD_URL}/event?{q}", timeout=2).read()
        except Exception:
            pass                                       # the HUD is a nice-to-have; never delay Jarvis
    threading.Thread(target=send, daemon=True).start()


# ----------------------------------------------------------------- modes
def is_desk_muted() -> bool:
    return os.path.exists(DESK_MUTE_FLAG)


def run_duplex_wake() -> bool:
    """Wake the standby `?desk=1` browser tab via jarvis-voice-ws and wait until `desk_done`.
    Returns True if handled by duplex tab, or False (on 503 / connection failure) so caller falls back to run_shortcut()."""
    import json
    import urllib.error
    import urllib.request

    url = f"{VOICE_HTTP_URL}/api/desk/wake"
    payload = json.dumps({"timeout": SHORTCUT_MAX}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=SHORTCUT_MAX + 5) as resp:
            raw = resp.read().decode("utf-8", "replace")
            info = json.loads(raw) if raw.strip() else {}
            took = time.time() - t0
            if resp.status == 200 and info.get("ok"):
                log(f"duplex desk session finished after {took:.1f}s (reason={info.get('reason', 'done')})")
                return True
            log(f"duplex wake returned unexpected payload ({resp.status}: {raw[:160]}) — falling back to Shortcut '{SHORTCUT_NAME}'")
            return False
    except urllib.error.HTTPError as e:
        if e.code == 503:
            log(f"desk tab (?desk=1) not connected (503) — falling back to Shortcut '{SHORTCUT_NAME}'")
        else:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:140]
            except Exception:
                pass
            log(f"duplex wake HTTP {e.code} ({body}) — falling back to Shortcut '{SHORTCUT_NAME}'")
        return False
    except Exception as e:
        log(f"duplex wake unreachable ({e}) — falling back to Shortcut '{SHORTCUT_NAME}'")
        return False


def run_shortcut():
    try:
        t0 = time.time()
        r = subprocess.run(["shortcuts", "run", SHORTCUT_NAME], capture_output=True, text=True, timeout=SHORTCUT_MAX)
        took = time.time() - t0
        log(f"shortcut '{SHORTCUT_NAME}' " + (f"finished after {took:.0f}s" if r.returncode == 0 else
                                               f"returned {r.returncode} after {took:.0f}s: {(r.stderr or r.stdout).strip()[:200]}"))
    except FileNotFoundError:
        log("`shortcuts` CLI not found (needs macOS 12+)")
    except subprocess.TimeoutExpired:
        log(f"shortcut '{SHORTCUT_NAME}' ran longer than {SHORTCUT_MAX:.0f}s; assuming it hung")
    except Exception as e:
        log(f"failed to run shortcut '{SHORTCUT_NAME}': {e}")


def tune():
    """Live meter: level, gain and score. Say 'hey jarvis' normally, then other phrases, and watch."""
    import numpy as np
    device = pick_device()
    oww, agc = load_model(), AutoGain()
    stream = open_stream(device)
    stream.start()
    print(f"\nTuning on device {device if device is not None else 'default'}. "
          f"Fire line: one frame >= {OWW_THRESHOLD} or two >= {OWW_SOFT}. Ctrl+C to stop.\n")
    trig, best = Trigger(), 0.0
    try:
        while True:
            data, _ = stream.read(CHUNK)
            raw = data[:, 0] if data.ndim > 1 else data
            chunk = agc(raw)
            score = max(oww.predict(to_pcm(chunk)).values(), default=0.0)
            best = max(best, score)
            fired = trig(score)
            bar = "#" * int(score * 40)
            print(f"\rraw {float(np.max(np.abs(raw))):.3f}  gain {agc.gain:4.1f}x  score {score:.2f} "
                  f"{bar:<40} best {best:.2f} {'<<< WAKE' if fired else '        '}", end="", flush=True)
            if fired:
                trig.reset()
                oww.reset()
                best = 0.0
                print()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        stream.stop(); stream.close()


def record_samples(count=20, seconds=2.0):
    """Record clips for a verifier: your 'hey jarvis' (positive) and other speech/room noise (negative)."""
    import numpy as np
    import sounddevice as sd
    device = pick_device()
    os.makedirs(os.path.join(SAMPLES_DIR, "positive"), exist_ok=True)
    os.makedirs(os.path.join(SAMPLES_DIR, "negative"), exist_ok=True)

    def grab(path):
        audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1, dtype="float32", device=device)
        sd.wait()
        a = audio[:, 0]
        peak = float(np.max(np.abs(a))) or 1.0
        a = np.clip(a * min(AGC_MAX_GAIN, AGC_TARGET / peak), -1, 1)
        with wave.open(path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE)
            w.writeframes(to_pcm(a).tobytes())

    plan = [("positive", count, 'Say "hey jarvis" the way you normally would (vary distance and tone)'),
            ("negative", max(10, count // 2), "Say anything else, or let the TV / room noise play")]
    for kind, n, prompt in plan:
        print(f"\n{prompt}. {n} clips of {seconds:.0f} s each. Press Enter before each one.")
        start = len(glob.glob(os.path.join(SAMPLES_DIR, kind, "*.wav")))
        for i in range(n):
            input(f"  [{kind} {i + 1}/{n}] Enter, then speak... ")
            grab(os.path.join(SAMPLES_DIR, kind, f"{kind}_{start + i:03d}.wav"))
    print(f"\nSaved in {SAMPLES_DIR}. Next: --train-verifier")


def train_verifier():
    import openwakeword
    import openwakeword.utils
    pos = sorted(glob.glob(os.path.join(SAMPLES_DIR, "positive", "*.wav")))
    neg = sorted(glob.glob(os.path.join(SAMPLES_DIR, "negative", "*.wav")))
    if len(pos) < 3 or len(neg) < 3:
        sys.exit(f"Need at least 3 positive and 3 negative clips in {SAMPLES_DIR} (run --record first).")
    model_path = base_model_path()
    if not os.path.exists(model_path):
        openwakeword.utils.download_models([os.path.splitext(os.path.basename(model_path))[0]])
    openwakeword.train_custom_verifier(positive_reference_clips=pos, negative_reference_clips=neg,
                                       output_path=VERIFIER, model_name=model_path, inference_framework="onnx")
    print(f"Verifier saved: {VERIFIER} ({len(pos)} positive, {len(neg)} negative clips). "
          "It is used automatically next time; run --tune to check.")


def run_loop():
    import numpy as np
    device = pick_device()
    oww, agc, trig = load_model(), AutoGain(), Trigger()
    log(f"listening on device {device if device is not None else 'default'} -> mode={MODE} "
        f"(duplex={VOICE_HTTP_URL}, fallback='{SHORTCUT_NAME}') "
        f"| fire: 1 frame >= {OWW_THRESHOLD} or 2 >= {OWW_SOFT} | Ctrl+C to stop")
    cooldown_until, hb_last, hb_peak, hb_best = 0.0, 0.0, 0.0, 0.0
    stream = open_stream(device)
    stream.start()
    try:
        while True:
            if is_desk_muted():
                log("desk mic MUTED - closing the microphone, wake word disabled")
                stream.stop(); stream.close()
                while is_desk_muted():
                    time.sleep(0.5)
                log("desk mic UNMUTED - reopening the microphone")
                stream = open_stream(device)
                stream.start()
                oww.reset(); trig.reset()
                cooldown_until = time.time() + 1.0
                continue
            data, _ = stream.read(CHUNK)
            raw = data[:, 0] if data.ndim > 1 else data
            if time.time() < cooldown_until:
                trig.reset()
                continue
            chunk = agc(raw)
            score = max(oww.predict(to_pcm(chunk)).values(), default=0.0)
            hb_peak = max(hb_peak, float(np.max(np.abs(raw))) if raw.size else 0.0)
            hb_best = max(hb_best, score)
            if time.time() - hb_last >= 30.0:                # mic-health every 30 s (raw level, before gain)
                log(f"mic-health: raw_peak={hb_peak:.4f} gain={agc.gain:.1f}x best_score={hb_best:.2f}"
                    + ("  <-- SILENT MIC (check Microphone permission / device)" if hb_peak < 1e-4 else ""))
                hb_last, hb_peak, hb_best = time.time(), 0.0, 0.0
            if not trig(score):
                continue
            log(f"wake word detected (score={score:.2f}) - mode={MODE}")
            trig.reset(); oww.reset()
            if CHIME:
                subprocess.run(["afplay", "/System/Library/Sounds/Tink.aiff"])
            stream.stop(); stream.close()                    # free the microphone before browser AEC or Shortcut opens it
            used_duplex = False
            if MODE != "shortcut":
                used_duplex = run_duplex_wake()
            if not used_duplex:
                hud_event("listening")
                run_shortcut()                               # automatic fallback when ?desk=1 tab is closed
                hud_event("idle")
                time.sleep(SHORTCUT_TAIL)
            else:
                time.sleep(DUPLEX_TAIL)
            stream = open_stream(device)
            stream.start()
            oww.reset()
            cooldown_until = time.time() + OWW_COOLDOWN
    finally:
        try:
            stream.stop(); stream.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="openWakeWord -> macOS Shortcut trigger (v2)")
    ap.add_argument("--list", action="store_true", help="list shortcuts")
    ap.add_argument("--list-devices", action="store_true", help="list microphones")
    ap.add_argument("--test", action="store_true", help="run the shortcut once (no mic)")
    ap.add_argument("--test-duplex", action="store_true", help="test POST /api/desk/wake (returns exit 0 if desk tab handled, 1 if fallback needed)")
    ap.add_argument("--tune", action="store_true", help="live level/score meter for tuning")
    ap.add_argument("--record", action="store_true", help="record clips for a personal verifier")
    ap.add_argument("--train-verifier", action="store_true", help="train the verifier from recorded clips")
    args = ap.parse_args()
    if args.list:
        return print(subprocess.run(["shortcuts", "list"], capture_output=True, text=True).stdout)
    if args.list_devices:
        return list_devices()
    if args.test:
        return run_shortcut()
    if args.test_duplex:
        ok = run_duplex_wake()
        sys.exit(0 if ok else 1)
    if args.tune:
        return tune()
    if args.record:
        return record_samples()
    if args.train_verifier:
        return train_verifier()
    try:
        run_loop()
    except KeyboardInterrupt:
        log("bye")


if __name__ == "__main__":
    main()
