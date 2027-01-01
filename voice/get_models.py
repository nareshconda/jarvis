"""Downloads the small speech detector (Silero VAD, MIT licence, 2 MB) and checks that it is the file we expect. Whisper fetches its own model the first time it runs."""
import hashlib
import os
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/snakers4/silero-vad/v5.1.2/src/silero_vad/data/silero_vad.onnx"
SHA256 = "2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f"
HERE = Path(__file__).resolve().parent / "models" / "silero_vad.onnx"


def main():
    if HERE.exists() and hashlib.sha256(HERE.read_bytes()).hexdigest() == SHA256:
        return print("The speech detector is already here.")
    HERE.parent.mkdir(exist_ok=True)
    data = urllib.request.urlopen(URL, timeout=60).read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("The downloaded file isn't the one we expect, so it wasn't saved.")
    part = HERE.with_suffix(".part")
    part.write_bytes(data)
    os.replace(part, HERE)
    print("Saved the speech detector.")


if __name__ == "__main__":
    main()
