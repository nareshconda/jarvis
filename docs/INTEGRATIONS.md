# Integrations

Every integration is optional. Set its `.env` values to turn it on; restart the server.

## Home Assistant

1. HA → your profile → **Security** → *Long-lived access tokens* → create one.
2. In `.env` set `HOME_ASSISTANT_URL` and `HOME_ASSISTANT_TOKEN`.

   - **Phone push:** set `HA_NOTIFY_SERVICE` to your phone's notify service, e.g.
     `mobile_app_my_phone` (find it under Developer tools → Actions → `notify.`).
   - **The button when you are away:** set `HOME_ASSISTANT_URL_PUBLIC`.
   - **Your dashboard in Jarvis:** the Home page draws the one you keep in Home Assistant. For another one than the default, set `HA_DASHBOARD` to its url name.

3. Optional: copy `config/home_assistant.example.json` to `config/home_assistant.json` to add
   spoken names, the lights that flash on the security alarm, and the devices in "status report".

Jarvis already fuzzy-matches your HA entities by their friendly names, so "turn on the
desk lamp" works without any aliases. Aliases are for nicknames.

**Jarvis inside HA (Ingress / iframe):** set `JARVIS_TRUSTED_PROXY_IPS` to your Home Assistant
host's own IP and nothing else. **Everything that comes from that address counts as the owner**, so anybody who can open
Jarvis in your Home Assistant can use it as you. Leave it empty to sign in there too.

Reminders, to-dos and the calendar use `HA_REMINDER_TODO`, `HA_TODO_ENTITY` and
`HA_CALENDAR_ENTITY`. Create those lists and calendars in HA first, or change the ids.

**TV:** set `TV_REMOTE_ENTITY` to an Android TV remote and `TV_POWER_ENTITY` to what shows whether the TV is on.
Then "open YouTube on the TV", "pause" and "turn the TV off" work.

## Pictures, video and voice

See [IMAGES_AND_VIDEO.md](IMAGES_AND_VIDEO.md) and [VOICE.md](VOICE.md).

## Nextcloud

Create an app password under Settings → Security, then set `NC_BASE_URL` (LAN address),
`NC_PUBLIC_URL` (used for links), `NC_USER` and `NC_APP_PASSWORD`. Mail uses the
`NC_IMAP_*` settings. Notes, contacts and calendar need the Notes app and the built-in
CardDAV/CalDAV.

## Immich (photo search)

Account settings → API keys → create one. Set `IMMICH_BASE_URL` and `IMMICH_API_KEY`,
plus `IMMICH_EXTERNAL_URL` if links should use a public address. Text-in-photo search
needs Immich's OCR feature enabled.

## Files

`FILE_SEARCH_ROOTS=/mnt/data:/mnt/media` searches folders mounted on the server. Use
`plocate` (`sudo updatedb`) for speed. Alternatively, set `FILE_SEARCH_SSH_HOST=user@nas` to
search with plocate on another machine over SSH.

## WhatsApp (Twilio)

1. In Twilio, set up the WhatsApp sandbox or a sender.
2. Set `TWILIO_AUTH_TOKEN`, and `WHATSAPP_ALLOWED_FROM=whatsapp:+44…` (only that number gets replies).
3. Set `NGROK_AUTHTOKEN`. Jarvis starts an ngrok tunnel for port `JARVIS_WHATSAPP_PORT` and
   prints the URL to paste into Twilio's webhook.

## Screen watching

In chat: *"monitor the alerts window on the gaming pc every 2 minutes and notify my phone
about new critical alerts"*. This needs the PC agent and a local vision model
(`SCREEN_WATCH_BRAIN=heavy|light|mac`). Screenshots never leave your network.

## Kubernetes (k3s)

To let Jarvis restart or scale deployments ("restart grafana"), copy
`config/k3s.example.json` to `config/k3s.json` and mount a kubeconfig. Example manifests
to run Jarvis itself on k3s are in [../deploy/kubernetes/](../deploy/kubernetes/).

## The brain

[jarvis-brain](https://github.com/nareshconda/jarvis-brain) turns your chats and notes into pages that link to each other.
Set `BRAIN_ASK_URL` and `BRAIN_ASK_TOKEN`, and Jarvis looks things up there and shows them as a 3D graph.

## Your computers' load on the Home page

Install [node_exporter](https://github.com/prometheus/node_exporter) on each machine and name them:

```
HOME_SERVERS=Mac mini=192.168.1.20:9100,Server=192.168.1.10:9100
```

The last one's disks are shown too. With `PROMETHEUS_URL` the graphs reach back; without it they start when you open the page.

## Camera

[`deploy/camera/camera_agent.py`](../deploy/camera/camera_agent.py) watches a USB camera on the server. "Turn on the
security alarm" makes it record when something moves, and flashes the lights named in `config/home_assistant.json`.

## Scripts of your own

Send `X-Jarvis-Token: <JARVIS_API_TOKEN>` and you are the owner, for any address the web pages use.
