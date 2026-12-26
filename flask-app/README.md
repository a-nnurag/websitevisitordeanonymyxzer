# Visitor Intelligence Dashboard

A computer networks college project that shows what a website can learn about a visitor without them logging in, and how to protect yourself.

## Run

```powershell
pip install flask
python app.py
```

- Visitor page: http://localhost:5000 (classmates on the same Wi-Fi use `http://<your-LAN-IP>:5000`. Find your IP with `ipconfig`. You may need to allow Python through Windows Firewall.)
- Dashboard: http://localhost:5000/dashboard (only opens on the computer running the server, because the data is personal)
- Tests: `python test_app.py` and `python test_company.py` (no network needed; the Prefix2Org build test also needs `pip install pyarrow`)
- Location demo: http://localhost:5000/locate compares the IP-based guess with the browser's GPS/Wi-Fi fix and reverse-geocodes the best fix into a street address via OpenStreetMap Nominatim (button click plus browser permission prompt). It needs HTTPS, so test on a phone through ngrok.
- ngrok (HTTPS link for phones): run `python app.py`, then in a second terminal `ngrok http 5000` and open the `https://....ngrok-free.app` URL, for example `/locate`. One-time setup: `ngrok config add-authtoken <token>` from dashboard.ngrok.com. Real visitor IPs are read from `X-Forwarded-For`, and `/dashboard` stays blocked for tunnelled requests, so open it on the laptop at `http://localhost:5000/dashboard`.
- Render: `render.yaml` sets the build (installs packages, then runs `companies.py` so company matching works), start command (`gunicorn app:app --bind 0.0.0.0:$PORT`) and `BEHIND_PROXY=1`, which makes `app.py` read the visitor's IP from the headers Render's edge sets (never set it on a server exposed directly, where visitors could fake them). `/collect` accepts 30 posts per minute per IP. Set `DASHBOARD_PASSWORD` in the Render dashboard (Environment tab) and open `/dashboard` over HTTPS: the browser asks for a login (any username, that password). Without the variable `/dashboard` is blocked for everyone except the server's own machine. The disk is ephemeral, so `visits.db` resets on every deploy or restart.

## Which company is the visitor from?

Every check gives a clue: a company, a confidence and a reason. `evidence.py` groups the clues by company and shows the top three: highest confidence first, then the number of clues that agree. "Tied" means two companies are equally strong. `evaluate.py` counts a visit as unanswered when the strongest clues name different companies.

| Clue | Confidence | Code | Weak point |
|---|---|---|---|
| Signed link | high | `links.py` | The link can be forwarded |
| Email typed on the page | high | `app.py` | Not verified, anyone can type any domain |
| Same browser gave an email or used a link before | high | `vid` cookie | Shared computers |
| Location shared at one named office or college, weekdays 9:00-19:00 | low; medium after 3 different days | `office.py` | Many offices are not on the map; shared buildings give no answer |
| Reverse DNS name in `companies.txt` that also points back to the IP | medium | `app.py` | Few companies set one |
| Registered holder of the IP block | medium | `rdap.py`, `prefix2org.py` | Registry records can be old; small offices often appear under their ISP |
| Someone else gave an email from this IP | medium | `app.py` | Shared offices |
| Organisation that runs the network (ASN) | low | `networks.py` | Only organisations with their own network; a small ISP can slip through |
| IP in a range published in DNS | low | `companies.py` | Often a mail server |

VPN, cloud and mobile addresses only use the clues that do not come from the IP: link, email, same browser and location. ISP, cloud and registry names are never shown as a company (`OPERATOR_WORDS` in `evidence.py`; add any ISP it misses).

**RDAP** (`py rdap.py 49.36.0.1` to try one address) asks the regional registry for the smallest registered block around the IP. Answers also contain staff names, emails and phone numbers; these are never stored. A small block with no organisation word in its name may be one person's home line, so that name is dropped too. Answers are cached for 30 days. An ISP's answer is cached for that one IP only, because its block can contain smaller customer blocks.

**Signed links:** run `py links.py --new-secret` once and set the result as `LINK_SECRET` on the server and on your computer (PowerShell: `$env:LINK_SECRET = "..."`). Then `py links.py acme.com --base https://your-site/ --days 30` prints a link for that company. Changing or extending it breaks the signature. The page removes the code from the address bar and sends it only after consent.

**Network owners** (`networks.py`): IPLocate's free list of who runs each network, updated daily, no account needed. `python3 networks.py` downloads it, `--ip` looks up an address and `--company tcs.com` lists every range a company runs.

**Prefix2Org** (`prefix2org.py`): research data on who holds each IP block, new every month. Render downloads it during the build; elsewhere run `python3 prefix2org.py --latest --rir APNIC`. Its licence forbids passing the data on, so never commit it, and asks you to cite it.

**Updates:** every deploy runs `companies.py`, which refreshes all lists. While the site is running, the first home page view after 24 hours refreshes the company and network lists in the background, without a redeploy, so visits are kept. Prefix2Org changes only on deploy.

**Fingerprint without a cookie** (`fingerprint.py`): a visitor with no cookie is compared with earlier browsers using the FP-STALKER rules (at most one small change). The dashboard says "possibly the same browser" and never merges the visits, because identical phones can look the same.

**Is it right?** Collect visits from people whose company you know, write `truth.csv` and run `py evaluate.py`. It prints coverage and precision for each clue. The format is at the top of `evaluate.py`.

## Company matching (DNS)

`py companies.py` builds `companies.txt` (YC's 2026 Indian startups plus any domains you add by hand) and looks up the address ranges each domain publishes (`vpn.`/`mail.`/`remote.`/`gateway.` and its SPF record). A visitor inside one of those ranges gets a low-confidence company clue. To import MCA data from data.gov.in or another dataset: `py companies.py file.csv` (it needs a website, domain or email column). Expect few matches: most small companies use hosted mail.

## Learned mappings

The home page has an optional work/college email field. Only the domain is stored (never the address; Gmail and other free providers are ignored). For 30 days that domain is a medium-confidence clue on other visits from the same public IP, unless the IP is mobile, VPN or datacentre, or two different domains have been seen on it. The address is not verified, so anyone can type any domain.

## Cookie

After consent, `/collect` sets `vid`, a random ID (`HttpOnly`, `SameSite=Lax`, `Secure` on HTTPS, 90 days). The dashboard counts visits per browser and links an email domain or signed link from one visit to that browser's other visits. **Forget me** on the home page deletes the cookie, those visits and the cached registry answers for their IPs. Visits made under an older, already deleted cookie can't be found this way.

## Device location and nearby devices

If the visitor allows the browser prompt, the home page stores their GPS/Wi-Fi/cell fix (HTTPS or localhost only). The dashboard shows the address (OpenStreetMap), accuracy, likely source and distance from the IP-based guess. To flag visitors at known places, create `offices.csv` with the header `name,lat,lon`.

`py nearby.py lan` lists devices on your own network and `py nearby.py ble` lists Bluetooth devices within about 10 m (needs `pip install bleak`). It runs on your computer only and stores nothing; those devices belong to people who haven't agreed, so don't record them.

## What it does, and the networks concept behind each part

| Technique | Where | Concept |
|---|---|---|
| IP address of the visitor | `request.remote_addr` in `app.py` | IP, TCP connection, NAT (on LAN you see private 192.168.x.x addresses) |
| Reverse DNS | `reverse_dns()`, a PTR lookup in `in-addr.arpa` | DNS record types |
| IP → ISP / ASN / location / VPN flag | `ip_info()`, using the free ip-api.com service | RIRs (APNIC), ASNs, BGP, IP geolocation |
| IP → registered holder | `rdap.py`, `prefix2org.py` | RDAP/WHOIS, IP allocation, longest prefix match |
| Signed link | `links.py` | URL parameters, HMAC |
| HTTP headers | User-Agent, Accept-Language | HTTP request structure |
| Browser fingerprint | canvas, WebGL GPU, fonts, screen, timezone → hash | Client-side identification without cookies |
| WebRTC leak test | ICE candidates via a STUN server | UDP, STUN/ICE, NAT traversal, VPN bypass |

**Commercial comparison:** after consent, the page also loads the Snitcher tracking script (`loadSnitcher()` in `templates/index.html`). Snitcher matches the visitor's IP to a company. Its results appear in the Snitcher web dashboard, not in ours. Home and mobile IPs (Jio, Airtel) usually show only the ISP, which proves the "IP finds the network, not the person" point. In Wireshark, filter `tls.handshake.extensions_server_name contains "snitcher"` to see it phone home.

Demo idea: visit once normally, then turn on a VPN and visit again. The IP and ISP change, but the **fingerprint stays the same**, so the dashboard shows "2 visits from this device". That is de-anonymization.

Wireshark idea: capture while clicking the button, then filter with `dns`, `tcp.port == 5000` or `stun` to show the packets for each step.

## Ethics
Only collect data after consent (the page asks first), and only from people who agreed. Delete `visits.db` after the demo.

## Can a browsing history reveal who you are? (simulation)

`history_demo.py` repeats the experiment of "De-anonymizing Web Browsing Data with Social Networks" (Su et al., 2017) on an invented social network. It takes a history without a name, finds who posted each link, collects their followers and ranks them by how well their feed explains the history. All users are made up, and it is not connected to the visitor pages.

- `python3 history_demo.py`: how often the right user is found, for the paper's method and two simpler ones
- `python3 history_demo.py --one --links 10`: one example, step by step
- `python3 history_demo.py --visible 0.3`: the tracker sees only 30% of the clicks, as with a tracker blocker

**On a phone:** open `/history`. You play an invented person and tap links while a tracker guesses who you are. It is the same method in JavaScript (`static/history.js`) with 5,000 users, runs in the browser and sends nothing.

The invented network has 20,000 users; the paper searched over 300 million, so the percentages cannot be compared with theirs. The pattern can: more links help, the paper's method beats the simpler ones, and a clear winner is usually right.
