# Jarvis

A private assistant that runs on your own computers. One small always-on machine, such as a Raspberry Pi 5, holds
everything together. Your PCs and Mac run the models. You talk to it from a browser, an Android phone or the desktop.

![Jarvis in a browser and on a phone](docs/img/jarvis.webp)

**On Android:** the home screen with your machines' status, and the voice window over it.

<p align="center"><img src="docs/img/phone.webp" alt="Left: the Jarvis home screen on Android, with a clock, status lights for each machine, an Ask Jarvis bar and apps in one colour. Right: the voice window after switching on a light, with a card to switch it off again" width="70%"></p>

**On a PC:** the app with all its pages, and the small voice window that opens over whatever you are doing.

![The desktop app on its home page. At the top right the small voice window says that the desk lamp is on](docs/img/desktop.webp)

## What is in here

| Folder | What it is |
|---|---|
| [`server/`](server/) | Jarvis itself and its web pages: chat, voice, notes, home, kiosk |
| [`voice/`](voice/) | Talking hands-free. You can interrupt it, and it can interrupt you |
| [`apps/android/`](apps/android/) | The Android app: voice assistant, home screen with a dashboard, "Hey Jarvis" |
| [`apps/desktop/`](apps/desktop/) | The desktop app for Linux and macOS, and as a beta for Windows |
| [`pc_agent/`](pc_agent/) | The helper that lets Jarvis open programs and work on a Linux PC |
| [`meetings/`](meetings/) | Turns a recording into who said what, decisions and tasks, on a Mac |
| [`deploy/`](deploy/) | Starting it all with the computer: systemd, launchd, Kubernetes, image and video programs, a camera |
| [`build.py`](build.py) | Builds the apps: `.apk`, `.AppImage`, `.exe`, `.dmg` |

Two parts have a repository of their own: [jarvis-brain](https://github.com/nareshconda/jarvis-brain), your notes as a
3D graph that answers questions, and [freefall-gui](https://github.com/nareshconda/freefall-gui), for long tasks on a PC.

## What it can do

- **Chat** with models on your own machines through [Ollama](https://ollama.com), or with cloud models if you add a key. You pick the machine for each message, and a sleeping PC is woken up.
- **Voice** in real time with Whisper and Kokoro on your own hardware.
- **Home**: lights, switches, scenes, TV, reminders and your dashboard through Home Assistant.
- **Your things**: notes, contacts, calendar, mail and files in Nextcloud, photos in Immich.
- **Your PC**: open and close programs, look at the screen when you ask, and do tasks with the mouse and keyboard.
- **Your phone**: "send Anna a WhatsApp saying I'm on my way". It shows each step and asks before it sends.
- **Pictures and video** with Stable Diffusion and ComfyUI.
- **Meetings**: a transcript with names, decisions and tasks, without the recording leaving your home.

Everything is optional. What you don't set up stays off, and its buttons don't show.

## Start

You need a computer with Linux that stays on, and [Ollama](https://ollama.com) on any machine that can run a model.

```bash
git clone https://github.com/nareshconda/jarvis.git && cd jarvis
python3 setup.py            # asks about you, your machines and your services, and writes .env
docker compose up -d
```

Open `http://<that computer>:5006` and sign in. `python3 setup.py check` tells you what can't be reached.

<details><summary>Without Docker</summary>

```bash
sudo apt install -y python3-venv ffmpeg iputils-ping openssh-client plocate tesseract-ocr
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python server/jarvis_server.py
```

Needs Python 3.12 or newer. [`deploy/systemd/jarvis.service`](deploy/systemd/jarvis.service) starts it with the computer.
</details>

Then, in the order most people want them:

1. [Add your PCs and Mac](docs/DEVICES.md)
2. [Connect Home Assistant, Nextcloud, Immich and the rest](docs/INTEGRATIONS.md)
3. [Turn on https](docs/REMOTE_ACCESS.md). Browsers and the apps only allow a microphone on a secure page
4. [Set up voice](docs/VOICE.md)
5. [Install the apps](docs/APPS.md)

## Build the apps

```bash
python3 build.py
```

It asks which one you want. An app for a PC can only be built on that kind of PC, so for the others it offers to have
GitHub's free build machines do it in your own copy of this repository. More in [docs/APPS.md](docs/APPS.md).

| App | State |
|---|---|
| Android 10 and newer | Used every day |
| Linux, x86-64, desktops with XWayland such as KDE Plasma | Used every day |
| Windows 10 and 11 | **Beta.** Built and partly tested by machine, not yet tried by a person |
| macOS 15 and newer, Apple silicon | Tried by hand on a Mac |

## What stays at home

Models on your own machines, your chats, files, voice and screen pictures stay on your network. Something goes out only
when it has to: to a cloud model you picked, for a web search and its pictures, for the weather, or to a service you connected. Pictures of your screen or phone are
only shown to your own models, unless you change that setting yourself. See
[SECURITY.md](SECURITY.md).

## Credits

By [Naresh Conda](https://github.com/nareshconda). It began as a fork of
[Infatoshi/llama-va](https://github.com/Infatoshi/llama-va) and has been rewritten since. It was a hobby project to learn
how local AI and a homelab work, and it is shared in the hope that it helps you do the same. The work of others that it
builds on is in [NOTICE.md](NOTICE.md). I'm not an expert in building APK files and installers, so I used Claude to write the build scripts for the apps, and I reviewed them.

"Jarvis" is only the default name. `JARVIS_ASSISTANT_NAME` changes it. This project has no connection to any film, comic
or company.

[MIT licence](LICENSE)
