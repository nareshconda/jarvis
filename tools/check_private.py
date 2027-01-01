#!/usr/bin/env python3
"""Looks for things that don't belong in a public repository: keys, passwords, databases, and addresses of a real home. Run it before every push.

    python tools/check_private.py           looks at the files Git has, or would add
    Put words of your own, one on each line, in .private-words (Git ignores that file): your domain, your street, your employer."""
import pathlib
import re
import subprocess
import sys

R = pathlib.Path(__file__).resolve().parent.parent
FILES = re.compile(r"(^|/)(\.env(\..+)?|mine\.json|key\.pass|.*\.(p12|pem|key|crt|jks|keystore|db|sqlite3?|apk|AppImage|exe|dmg))$")
FINE_FILES = {".env.example"}
WORDS = {
    "a private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "a key of a service": r"\b(nvapi-[\w-]{20,}|gsk_\w{20,}|sk-(proj-|ant-)?[\w-]{20,}|AIza[\w-]{30,}|hf_\w{20,}|gh[pousr]_\w{30,}|xox[baprs]-[\w-]{10,}|AKIA[0-9A-Z]{16})\b",
    "a Home Assistant token": r"\beyJ[\w-]{15,}\.eyJ[\w-]{15,}\.[\w-]{20,}",
    "a filled-in secret": r"(?im)^\s*[A-Z0-9_]*(TOKEN|SECRET|PASSWORD|API_KEY|PASS)\s*=\s*(?!\$|CHANGE|<|os\.|_?env|\"\"|''|None)[\"']?[A-Za-z0-9+/_-]{16,}[\"']?\s*(#.*)?$",
    "an email address": r"\b[\w.+-]+@(gmail|outlook|hotmail|yahoo|icloud|proton|protonmail|live)\.[a-z.]{2,6}\b",
    "the address of a home": r"\b(192\.168\.(?!1\.|0\.)\d{1,3}\.\d{1,3})\b",
    "a home folder": r"/(home|Users)/(?!user\b|me\b|\(|CHANGE|YOUR|\$|you\b|pi/|<|\{|\[)[a-z][\w.-]+/",
}


def files():
    try:
        out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=R, capture_output=True, check=True).stdout.decode()
        return [f for f in out.split("\0") if f]
    except (OSError, subprocess.CalledProcessError):
        return [str(p.relative_to(R)) for p in R.rglob("*") if p.is_file() and not {".venv", "node_modules", "__pycache__", "build", "dist", "data"} & set(p.parts)]


def main():
    own = R / ".private-words"
    words = {k: re.compile(v) for k, v in WORDS.items()}
    if own.exists():
        for w in filter(None, map(str.strip, own.read_text(encoding="utf-8").splitlines())):
            words[f"your own word {w[:2]}…"] = re.compile(re.escape(w), re.I)
    bad = 0
    for name in files():
        if FILES.search(name) and name not in FINE_FILES:
            print(f"{name}: this file shouldn't be here")
            bad += 1
            continue
        try:
            text = (R / name).read_bytes()
        except OSError:
            continue
        text = text.decode("utf-8", "ignore") if b"\0" not in text[:4096] else ""
        for what, rx in words.items():
            for m in rx.finditer(text):
                if "check-private: fine" in text[m.start():text.find("\n", m.end())]:
                    continue
                print(f"{name}:{text.count(chr(10), 0, m.start()) + 1}: {what}")      # never prints what it found
                bad += 1
    print(f"{bad} to look at" if bad else "Nothing private found.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
