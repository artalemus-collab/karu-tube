# On your phone, and away from home

Karu-tube listens on its own computer only. The simplest way to reach it from your phone, with `https`, is
[Tailscale](https://tailscale.com):

```bash
tailscale serve --bg --https=8720 http://127.0.0.1:8720
```

It prints an address that works on all your own devices, at home and away.

## For a phone without Tailscale

With Tailscale Funnel, the page is reachable by anyone who has the address, and a device gets its own key with a 6-digit code. Open only this path:

```bash
tailscale funnel --bg --set-path /tube http://127.0.0.1:8720/tube
```

Then set `server.public_url` in `config.json` to your public address and restart.

From the internet, the server's own key is refused even when it is right, and an address that gets a key wrong 8 times in
15 minutes is shut out for an hour. For that to work:

- **Your proxy must add the visitor's address** in `X-Forwarded-For`. Tailscale, Caddy and nginx can.
- **`server.proxies` must list the address your proxy connects from.** The default is this machine.
- **Keep `--no-proxy-headers`** when you start uvicorn, as the service file does.

If your proxy also serves your home network, add that network to `server.home_networks`, like `"192.168.1.0/24"`.

**Check it from a phone on mobile data:** open your public address and paste the key from `data/token`. It must be refused.
