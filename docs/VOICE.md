# Voice

Three programs work together:

```
microphone ─ page or app ─▶ Jarvis server ─▶ voice program ─▶ Jarvis server (the answer)
                                                   └─▶ Kokoro (the speech)
```

The **voice program** hears and speaks. It runs best on your fastest machine that is always on: a Mac with Apple silicon,
or a Linux PC with an NVIDIA card. A page and both apps then talk through the Jarvis server, so only that needs https.

## 1. Speech: Kokoro

```bash
docker run -d --name kokoro --restart unless-stopped -p 8880:8880 ghcr.io/remsky/kokoro-fastapi-cpu:latest
```

On a PC with an NVIDIA card use `kokoro-fastapi-gpu` with `--gpus all`. Jarvis also reads chats aloud with it: set
`KOKORO_TTS_URL=http://<that machine>:8880`.

## 2. The voice program

On the same machine, with this repository there and Python 3.12 or 3.13:

```bash
cd voice
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python get_models.py
```

It reads `.env` at the top of the repository. If Jarvis runs on another machine, make one here with only:

```
JARVIS_VOICE_TOKEN=the same as in the server's .env
JARVIS_DEFAULT_USER=your name in Jarvis
VOICE_JARVIS_URL=http://192.168.1.10:5006
```

Start it with `.venv/bin/python server.py`. Whisper fetches its model the first time. To start it with the computer:
`deploy/launchd/install.sh voice` on a Mac, [`jarvis-voice.service`](../deploy/systemd/jarvis-voice.service) on Linux.

## 3. Tell the server

```
VOICE_WS_BACKEND_URL=ws://192.168.1.20:8770/ws/voice
```

Restart Jarvis, open **Voice** and allow the microphone. That needs [https](REMOTE_ACCESS.md).

## Make it yours

| Setting | What it does |
|---|---|
| `VOICE_STT_WORDS=work room, Anna, Plex` | names it should expect to hear |
| `VOICE_STT_MODEL`, `VOICE_STT_FALLBACK_MODEL` | the Whisper model on a Mac, and elsewhere (`small.en`; try `large-v3-turbo` on a good card) |
| `VOICE_STT_DEVICE=cuda` | force the NVIDIA card |
| `VOICE_KOKORO_VOICE`, `VOICE_KOKORO_SPEED` | how it sounds |
| `VOICE_PROACTIVE_INTERJECT=0` | never interrupt you when you say something wrong |
| `MAC_VOICE_MODEL` | the model that answers by voice. Small is fast |

It understands English. Whisper and Kokoro know more languages, but the commands don't yet.

## "Hey Jarvis"

- **Phone and desktop app:** a switch in their settings. The phone or PC checks the sound itself and sends nothing until it hears the words.
- **A Mac with its own microphone and speakers:** `deploy/launchd/install.sh desk` keeps a voice window open, and `wake` listens for it.
  Make the environment first: `cd voice && python3 -m venv .venv-wake && .venv-wake/bin/pip install openwakeword onnxruntime sounddevice numpy scikit-learn`.
  The ready-made models of openWakeWord are not for commercial use.
