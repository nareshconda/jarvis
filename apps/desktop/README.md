# Jarvis for the desktop

All the pages in one window, a small voice window at the top right, a tray icon and "Hey Jarvis".

```bash
python3 build.py        # for the system it runs on. The result is in dist/
```

It needs Python 3.11 or newer and makes an environment of its own in `.venv`. Besides that:

- **Linux** (x86-64; built on Ubuntu 24.04): `sudo apt install python3-venv gcc binutils squashfs-tools libsquashfuse-dev zlib1g-dev libzstd-dev liblzma-dev liblz4-dev liblzo2-dev libxcb-cursor0 libxkbcommon-x11-0 libnss3`
- **Windows**: [Inno Setup](https://jrsoftware.org/isinfo.php) for an installer (`winget install JRSoftware.InnoSetup`). Without it you get a zip with `Jarvis.exe` in it
- **macOS** 15 or newer: `xcode-select --install`

Run it without building: `pip install -r requirements.txt`, then `python src/run.py`. Tests: `python -m pytest tests`.

```
--home      the app with all its pages      --toggle    open or close the small voice window
--settings  the settings                    --hidden    start in the background
--quit      stop it completely
```

**What differs.** Only Linux can choose which screens Jarvis may look at, because the helper that takes the picture
([`pc_agent/`](../../pc_agent/)) is for Linux. Windows has Ctrl+Alt+J for the small window; on Linux you choose a key in your
desktop's settings.

**A copy with your own address in it:** put `{"address": "https://192.168.1.10:5446"}` in `src/jarvis_desk/web/mine.json`
before you build. Git ignores the file. Don't share an app built with it.

If it stays black on Linux, choose Settings, Drawing, "Without the graphics card". Its log is in `~/.cache/jarvis-desk/log.txt`.
