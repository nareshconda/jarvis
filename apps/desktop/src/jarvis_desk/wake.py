"""Waits for "Hey Jarvis". The sound is checked in memory on this computer and thrown away. Nothing is stored or sent."""
import shutil
import subprocess
import threading
import time

from .system import LINUX, clean_env

EASE = (0.99, 0.97, 0.90)              # strict, normal, easy
RECORDERS = (("parec", "--format=s16le", "--rate=16000", "--channels=1", "--latency-msec=60", "--client-name=Jarvis"),
             ("pw-record", "--format=s16", "--rate=16000", "--channels=1", "-"),
             ("arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", "16000", "-c", "1"))


class Recorder:
    """parec and its like, as a program of its own that is killed to let go of the microphone. What Linux desktops have."""
    def __init__(self, tool):
        self.p = subprocess.Popen(tool, env=clean_env(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def read(self, n): return self.p.stdout.read(n)

    def kill(self): self.p.kill()

    def done(self):
        self.kill()
        self.p.stdout.close()
        self.p.wait()


class Microphone:
    """The same for Windows and macOS, through PortAudio."""
    def __init__(self, tool=None):
        import queue

        import sounddevice
        self.sound, self.off = queue.Queue(maxsize=200), False

        def more(data, frames, when, status):
            try:
                self.sound.put_nowait(bytes(data))
            except queue.Full:
                pass
        self.s = sounddevice.RawInputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1280, callback=more)
        self.s.start()

    def read(self, n):
        import queue
        while not self.off:
            try:
                return self.sound.get(timeout=0.3)
            except queue.Empty:
                if not self.s.active:
                    break
        return b""

    def kill(self): self.off = True                             # the listening thread closes it: PortAudio doesn't like that from another one

    def done(self):
        self.off = True
        self.s.close()


class Listener:
    """The model by itself, for the thread below and for tests."""
    def __init__(self, ease=1):
        from pymicro_wakeword import MicroWakeWord, MicroWakeWordFeatures, Model
        self.model = MicroWakeWord.from_builtin(Model.HEY_JARVIS)
        self.model.probability_cutoff = EASE[max(0, min(2, int(ease)))]
        self._new = MicroWakeWordFeatures
        self.sound = self._new()

    def reset(self):
        self.model.reset()
        self.sound = self._new()

    def hear(self, chunk):
        return any([bool(self.model.process_streaming(f)) for f in self.sound.process_streaming(chunk)])


class Wake(threading.Thread):
    def __init__(self, ease, heard, trouble):
        super().__init__(daemon=True, name="hey-jarvis")
        self.ease, self.heard, self.trouble = ease, heard, trouble
        self.stop, self.pause, self.mic = threading.Event(), threading.Event(), None

    def close(self):
        self.stop.set()
        self._mic_off()

    def rest(self, on):
        """While Jarvis itself has the microphone."""
        if on:
            self.pause.set()
            self._mic_off()
        else:
            self.pause.clear()

    def _mic_off(self):
        m = self.mic
        if m:
            try:
                m.kill()
            except OSError:
                pass

    def run(self):
        try:
            ear = Listener(self.ease)
        except Exception as e:                      # noqa: BLE001 - whatever is wrong with the model, the app itself goes on
            self.trouble(f"\u201cHey Jarvis\u201d couldn't start: {e}")
            return
        tool = next((r for r in RECORDERS if shutil.which(r[0])), None) if LINUX else None
        if LINUX and not tool:
            self.trouble("\u201cHey Jarvis\u201d needs parec or pw-record to hear you. Install the libpulse package.")
            return
        fails = 0
        while not self.stop.is_set():
            if self.pause.is_set():
                time.sleep(0.2)
                continue
            began = time.monotonic()
            try:
                self.mic = Recorder(tool) if LINUX else Microphone()
            except Exception:                   # noqa: BLE001 - no microphone, or not allowed to use it: tried again below
                self.mic = None
            ear.reset()
            while self.mic and not self.stop.is_set() and not self.pause.is_set():
                chunk = self.mic.read(2560)              # 80 ms
                if len(chunk) < 2560:
                    break
                if ear.hear(chunk):
                    self.pause.set()                            # the window lifts this again when it closes
                    self.heard()
            if self.mic:
                self.mic.done()
                self.mic = None
            fails = 0 if time.monotonic() - began > 5 or self.pause.is_set() else fails + 1
            if fails == 5:
                self.trouble("\u201cHey Jarvis\u201d can't use the microphone. I'll keep trying.")
            self.stop.wait(min(30, fails * 2))
