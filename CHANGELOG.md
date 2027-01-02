# Changes

## Unreleased

- Web search adds up to three pictures under an answer when seeing the thing helps: products, places, animals, food, people. Jarvis fetches them itself, so the page still loads nothing from elsewhere. `JARVIS_WEB_PICTURES=0` turns it off
- A picture in an answer opens over the chat, with Download and Close. The back button closes it too

## 11.0.1

- The Android and desktop apps now carry the project's own logo. The icon in 11.0.0 was not ours to share, so please use this version
- Pictures of the apps in the README

## 11.0.0

The first version meant for everybody's home rather than one.

**New**

- Android app: digital assistant, home screen with your dashboard, widgets and folders, "Hey Jarvis", phone control with your say-so
- Desktop app for Linux and macOS, with Windows as a beta
- Talking in real time: interrupt it, type to it, hand a conversation from one window to another
- New pages for chat, voice, notes, home and kiosk, with a logo of its own
- Your Home Assistant dashboard inside Jarvis
- Opening programs, and asking about what is on a PC's screen or the last photo on your phone
- TV, music and message apps by voice
- Meetings: who said what, decisions and tasks
- Your notes as a 3D graph, with jarvis-brain
- `build.py` and GitHub workflows that build all four apps
- Tests: logins, guests, tokens, the home, voice, the phone's rules and the desktop app

**Changed**

- The server lives in `server/`, its data in `data/`. Nothing about one particular home is left in the code
- Passwords are kept as a hash. Settings that held the password itself still work; `setup.py` turns them into a hash
- Guests no longer reach the owner's mail, files, PCs, phone or the restart button
- The voice program, the camera and the PC helper don't start without their token
- Cloudflare Access is checked by its signature

**Coming from an older version**

1. Keep a copy of `.env`, `config/` and your `*.db` files.
2. Get the new version and run `python3 setup.py`. It keeps what is in `.env` and makes the new tokens.
3. Put `jarvis.db` and `jarvis_memory.db` in `data/`.
4. Start it with `docker compose up -d --build`, or `server/jarvis_server.py`.
5. Install the PC helper again: `pc_agent/install.sh`.

`HA_URL_PUBLIC` is now `HOME_ASSISTANT_URL_PUBLIC`.
