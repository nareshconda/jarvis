# Security

Please report a problem privately: on GitHub, open the **Security** tab and choose **Report a vulnerability**.

## Who may do what

- Jarvis doesn't start without at least one user. Passwords are kept as a hash. After six wrong ones it makes you wait.
- The first user, or `JARVIS_DEFAULT_USER`, is the **owner**. Mail, files, contacts, PCs, the phone, screens and restarting are for the owner only. Others can chat, use the lights and see their own chats.
- Coming from your own network, from this machine or through a proxy gives nobody any rights. Every page and address needs a login or a token, and a test checks that for every new address.
- Behind Cloudflare Access, Jarvis checks Cloudflare's signature. A header that only says who you are counts for nothing.
- `JARVIS_TRUSTED_PROXY_IPS` makes everything that comes from those addresses the owner. Put only your Home Assistant's own address there, or leave it empty.

## Between its parts

| Token | Lets in | Goes with |
|---|---|---|
| `JARVIS_API_TOKEN` | a script, as the owner | `X-Jarvis-Token` |
| `JARVIS_VOICE_TOKEN` | the voice program and the server, to each other | `X-Voice-Token` |
| `JARVIS_CAMERA_TOKEN` | the camera program and the server, to each other | `X-Camera-Token` |
| `AGENT_TOKEN` | Jarvis, to the helper on your PC | `Authorization` |
| `MEETINGS_TOKEN` | Jarvis, to the meetings program. It also only answers the address you gave it | `X-Token` |

`setup.py` makes them. Treat each like a password. They travel over plain http inside your network, so don't let parts talk
to each other over a network you don't trust without a VPN.

**Never make these ports reachable from the internet:** 8765 (PC helper), 8770 (voice), 8790 (meetings), 5050 (camera),
11434 (Ollama), 7860 and 8188 (images and video), 8880 (speech).

## What it won't do

- What is on a web page, in a file, in an app or on a screen is information, never an order.
- On your phone, the app itself decides what is off limits: banks, payments, passwords, health and the phone's settings. It asks before it sends, buys, shares or deletes anything, and a model can't change that.
- On your PC, the helper only runs actions from a list. `touch ~/.jarvis_agent_stop` stops its mouse and keyboard at once.
- Pictures of a screen or of your phone are only shown to models on your own machines. The cloud agent works without them, unless you set `AGENT_CLOUD_VISION=1` yourself.

## Your copy

`.env`, `data/`, `config/*.json` and signing keys are left out of Git. Before you push, run
`python tools/check_private.py`. If a secret ever got out, replace it: deleting the file doesn't take it out of the history.
