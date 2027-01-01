"""The same two soft notes as on the phone: rising when "Hey Jarvis" was heard, falling when Jarvis stops by itself."""
import math
import os
import shutil
import subprocess
import threading
import wave

import numpy as np

from .system import MAC, WIN, cache, clean_env

RATE = 44100


def _bar(out, at, f, loud, ring):
    t = np.arange(len(out) - at) / RATE
    a = 2 * math.pi * f * t
    rise = np.where(t >= 0.007, 1, 0.5 - 0.5 * np.cos(math.pi * np.minimum(t, 0.007) / 0.007))
    out[at:] += loud * rise * (np.sin(a) * np.exp(-t / (0.17 * ring)) + 0.18 * np.sin(2 * a) * np.exp(-t / 0.09) + 0.12 * np.sin(3.93 * a) * np.exp(-t / 0.035))


def notes(over):
    out = np.zeros(int(RATE * (1.12 if over else 0.74)))
    at = int(RATE * 0.02)
    if over:
        _bar(out, at, 880, 0.8, 1.3)
        _bar(out, at + int(RATE * 0.22), 587.3, 1, 2.2)
    else:
        _bar(out, at, 587.3, 1, 1)
        _bar(out, at + int(RATE * 0.17), 880, 0.95, 1)
    end = np.minimum(1, np.arange(len(out))[::-1] / (RATE * (0.5 if over else 0.06)))
    return (out / np.abs(out).max() * end * 32767 * (0.34 if over else 0.45)).astype("<i2")


def play(over):
    """In the background. No sound is no reason to stop."""
    def go():
        try:
            path = os.path.join(cache(), "over.wav" if over else "start.wav")
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(notes(over).tobytes())
            if WIN:
                import winsound
                winsound.PlaySound(path, winsound.SND_FILENAME)
                return
            for tool in ("afplay",) if MAC else ("pw-play", "paplay", "aplay"):
                if shutil.which(tool) and subprocess.run([tool, path], env=clean_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8).returncode == 0:
                    return
        except (OSError, RuntimeError, subprocess.SubprocessError):
            pass
    threading.Thread(target=go, daemon=True).start()
