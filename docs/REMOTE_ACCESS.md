# https, and reaching Jarvis from outside

Browsers and the apps only allow a microphone on an https page, also at home. Choose one of these.

## A. A VPN with names: the simplest

[Tailscale](https://tailscale.com) on the Jarvis machine and on your phone gives you https and access from anywhere,
without opening anything to the internet:

```bash
sudo tailscale serve --bg 5006
```

It prints the address, such as `https://jarvis.your-net.ts.net`. Use that in the apps.

## B. A certificate of your own, at home

With [mkcert](https://github.com/FiloSottile/mkcert) on the Jarvis machine:

```bash
mkcert -install
mkdir -p certs && mkcert -cert-file certs/cert.pem -key-file certs/key.pem 192.168.1.10 jarvis.local
```

In `.env`: `SSL_CERT_FILE=/certs/cert.pem` and `SSL_KEY_FILE=/certs/key.pem`. In `docker-compose.yml`, mount
`./certs:/certs:ro`. Jarvis then also answers on `https://192.168.1.10:5446`.

- **Desktop app:** it shows you the certificate once and asks whether it is yours.
- **Android:** copy `rootCA.pem` (its folder: `mkcert -CAROOT`) to the phone and install it under Settings, Security, Install a certificate, CA certificate. Never copy `rootCA-key.pem`.

Away from home, use a VPN such as WireGuard.

## C. Cloudflare Tunnel with Access

Your own domain, and a sign-in by Cloudflare before anybody reaches Jarvis.

1. Make a tunnel to `http://localhost:5006`.
2. In Cloudflare Access, add an application for that name, and a policy that lets in only your email.
3. In `.env`:

```
CF_ACCESS_TEAM=myteam.cloudflareaccess.com
CF_ACCESS_AUD=the Application Audience tag of that application
JARVIS_CF_EMAILS=me@example.com:alice
```

Jarvis checks Cloudflare's signature on every request, and signs you in as that user. Without these settings you simply
sign in twice. Cloudflare can read what goes through its tunnel; with A and B nobody can.

## Don't

Don't open port 5006 on your router. And none of the ports named in [SECURITY.md](../SECURITY.md) may ever be reachable
from outside.
