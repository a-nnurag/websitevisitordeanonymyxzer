# Visitor Intelligence Dashboard

A computer networks college project that shows what a website can learn about a visitor without them logging in, and how to protect yourself.

## Run

```powershell
pip install flask
python app.py
```

- Visitor page: http://localhost:5000 (classmates on the same Wi-Fi use `http://<your-LAN-IP>:5000`. Find your IP with `ipconfig`. You may need to allow Python through Windows Firewall.)
- Dashboard: http://localhost:5000/dashboard (only opens on the computer running the server, because the data is personal)
- Tests: `python test_app.py`
- Location demo: http://localhost:5000/locate compares the IP-based guess with the browser's GPS/Wi-Fi fix and reverse-geocodes the best fix into a street address via OpenStreetMap Nominatim (button click plus browser permission prompt). It needs HTTPS, so test on a phone through ngrok.
- ngrok (HTTPS link for phones): run `python app.py`, then in a second terminal `ngrok http 5000` and open the `https://....ngrok-free.app` URL, for example `/locate`. One-time setup: `ngrok config add-authtoken <token>` from dashboard.ngrok.com. Real visitor IPs are read from `X-Forwarded-For`, and `/dashboard` stays blocked for tunnelled requests, so open it on the laptop at `http://localhost:5000/dashboard`.
- Render: `render.yaml` sets the build (`pip install -r requirements.txt`), start command (`gunicorn app:app --bind 0.0.0.0:$PORT`) and `BEHIND_PROXY=1`, which makes `app.py` trust Render's proxy so the logged IP is the real visitor's. Set `DASHBOARD_PASSWORD` in the Render dashboard (Environment tab) and open `/dashboard` over HTTPS: the browser asks for a login (any username, that password). Without the variable `/dashboard` is blocked for everyone except the server's own machine. The disk is ephemeral, so `visits.db` resets on every deploy or restart.

## What it does, and the networks concept behind each part

| Technique | Where | Concept |
|---|---|---|
| IP address of the visitor | `request.remote_addr` in `app.py` | IP, TCP connection, NAT (on LAN you see private 192.168.x.x addresses) |
| Reverse DNS | `reverse_dns()`, a PTR lookup in `in-addr.arpa` | DNS record types |
| IP → ISP / ASN / location / VPN flag | `ip_info()`, using the free ip-api.com service | RIRs (APNIC), ASNs, BGP, IP geolocation |
| HTTP headers | User-Agent, Accept-Language | HTTP request structure |
| Browser fingerprint | canvas, WebGL GPU, fonts, screen, timezone → hash | Client-side identification without cookies |
| WebRTC leak test | ICE candidates via a STUN server | UDP, STUN/ICE, NAT traversal, VPN bypass |

**Commercial comparison:** after consent, the page also loads the Snitcher tracking script (`loadSnitcher()` in `templates/index.html`). Snitcher matches the visitor's IP to a company. Its results appear in the Snitcher web dashboard, not in ours. Home and mobile IPs (Jio, Airtel) usually show only the ISP, which proves the "IP finds the network, not the person" point. In Wireshark, filter `tls.handshake.extensions_server_name contains "snitcher"` to see it phone home.

Demo idea: visit once normally, then turn on a VPN and visit again. The IP and ISP change, but the **fingerprint stays the same**, so the dashboard shows "2 visits from this device". That is de-anonymization.

Wireshark idea: capture while clicking the button, then filter with `dns`, `tcp.port == 5000` or `stun` to show the packets for each step.

## Ethics
Only collect data after consent (the page asks first), and only from people who agreed. Delete `visits.db` after the demo.
