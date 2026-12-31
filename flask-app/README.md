# Visitor Intelligence Dashboard

A computer networks college project that shows what a website can learn about a visitor without them logging in, and how to protect yourself.

## Run

```
pip install -r requirements.txt
python3 app.py
```

- Visitor page: http://localhost:5000 (classmates on the same Wi-Fi use `http://<your-LAN-IP>:5000`. Find your IP with `ipconfig`. You may need to allow Python through Windows Firewall.)
- Dashboard: http://localhost:5000/dashboard (only opens on the computer running the server, because the data is personal)
- Tests: `test_app.py`, `test_company.py`, `test_sites.py`, `test_import.py` and `test_history.py` (no network needed). They use SQLite; to run them on Postgres set `TEST_DATABASE_URL`, never to the real database.
- Location demo: http://localhost:5000/locate compares the IP-based guess with the browser's GPS/Wi-Fi fix and reverse-geocodes the best fix into a street address via OpenStreetMap Nominatim (button click plus browser permission prompt). It needs HTTPS, so test on a phone through ngrok.
- ngrok (HTTPS link for phones): run `python app.py`, then in a second terminal `ngrok http 5000` and open the `https://....ngrok-free.app` URL, for example `/locate`. One-time setup: `ngrok config add-authtoken <token>` from dashboard.ngrok.com. Real visitor IPs are read from `X-Forwarded-For`, and `/dashboard` stays blocked for tunnelled requests, so open it on the laptop at `http://localhost:5000/dashboard`.
- Render: `render.yaml` sets the build (installs packages, then runs `companies.py` so company matching works), start command (`gunicorn app:app --bind 0.0.0.0:$PORT`) and `BEHIND_PROXY=1`, which makes `app.py` read the visitor's IP from the headers Render's edge sets (never set it on a server exposed directly, where visitors could fake them). `/collect` accepts 30 posts per minute per IP. Set `DASHBOARD_PASSWORD` in the Render dashboard (Environment tab) and open `/dashboard` over HTTPS: the browser asks for a login (any username, that password). Without the variable `/dashboard` is blocked for everyone except the server's own machine. The disk is ephemeral, so without `DATABASE_URL` all visits are lost on every deploy or restart.

## Settings (all optional)

Enter them on Render under Environment, never in the code.

| Setting | What it turns on |
|---|---|
| `DATABASE_URL` | Permanent storage. Make a free project on neon.com and copy the **pooled** connection string (the host contains `-pooler`). |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google sign-in. In the Google Cloud console: Google Auth Platform, create a client of type "Web application", and add the redirect addresses `https://YOUR-APP.onrender.com/login/google/callback` and `http://localhost:5000/login/google/callback`. Choose the audience "External". We ask only for the email address, so any Google user can sign in without the app being published or verified. |
| `OWNER_EMAILS` | Our own team's Google accounts, comma separated. Anyone can add up to 5 websites, but only the team's websites may skip the question for invited testers. |
| `BLOCKED_EMAILS` | Google accounts that may no longer add or see websites, comma separated. |
| `FOURSQUARE_TOKEN` | Foursquare as an extra source of companies. |
| `PUBLIC_URL` | Your address, if it is not the Render one (ngrok or your own domain). |

## How the code is organised

| File | Job |
|---|---|
| `app.py` | Our own pages |
| `sites.py`, `static/t.js` | Other websites that use the script |
| `visits.py` | Looks a visit up and turns it into clues |
| `evidence.py` | Combines the clues into a ranking |
| `store.py` | Every table and query |
| `google_login.py` | Sign in with Google |
| `office_hosts.py` | The office trick |
| `companies.py` | One company: its domain, name, and what its DNS says |
| `import_companies.py` | Fills the companies table from open sources |
| `web.py` | Visitor IP, rate limit, small request helpers |
| `templates/base.html`, `templates/parts.html` | Header and footer; the company, time and fact blocks used on several pages |
| `static/style.css`, `static/page.js` | The look of every page; local times and Copy buttons |

## Database

`owners -> sites -> browsers -> visits -> claims`, plus `ip_links`. A **browser** is one cookie on one site. A **claim** is a company someone named. An **ip_link** says "this address is probably Acme" and expires: after 20 days when learned from a person, after 35 when found by the office trick. `companies` holds one row per company website, and `imports` says when each source was last read. Clues are worked out when a visit is shown, not stored, so a better rule also improves old visits. Visits are deleted after 90 days. "Forget me" deletes the browser row, and its visits, claims and links go with it.

## Google sign-in

The visitor clicks "Confirm your company" and signs in. A Google Workspace account carries the organisation's domain in the `hd` field, which Google itself vouches for, so that company is shown as **verified**. For visitors we keep the company only, not the name, address or Google ID. A Gmail address shows no company; those visitors can type one. For website owners we keep the email address and Google ID, to know whose websites are whose.

`python3 evaluate.py --signed-in` uses the signed-in visits as the truth and shows how often each other clue was right.

## Companies

`import_companies.py` fills the `companies` table. Except for colleges and Common Crawl, it keeps companies in Delhi NCR only (change the box and `CITIES` at the top of the file).

| Command | Source | What it adds |
|---|---|---|
| `overture` | Overture Maps | Name, website, city, map point, general email. Render also runs this when it builds, at most once a month. |
| `foursquare` | Foursquare OS Places | The same as Overture, from another source. Needs a free token from [places.foursquare.com](https://places.foursquare.com) in `FOURSQUARE_TOKEN`; then Render runs it once a month too. |
| `colleges` | Overture Maps for all of India, and [Hipo's university list](https://github.com/Hipo/university-domains-list) for official names | Colleges and universities, private and government. Render runs it once a month too. |
| `pdl FILE` | [People Data Labs' free file](https://www.peopledatalabs.com/company-dataset), downloaded by hand | Name, website, size, industry, city |
| `ror` | [Research Organization Registry](https://ror.org), CC0 | Official names of about 4,300 Indian universities, colleges, laboratories and hospitals. Render runs it once a month too. |
| `commoncrawl` | Common Crawl's list of website names | Companies all over India with a name like `erp.acme.in`, `tally.acme.in` or `library.acme.ac.in` on an ordinary internet line (`OFFICE_NAMES` lists the kinds). Render runs it once a month, for 15 minutes at most. |
| `file FILE` | Your own `.csv` or `.txt` | Websites, and names if there is a name column |
| `dns --limit 5000` | Public DNS | Who runs the company's DNS and mail, such as GoDaddy, Hostinger or its own server, and the addresses it mails from |
| `report` | | What is in the table |

They write to Neon when `DATABASE_URL` is set, otherwise to `visitors.db`. Sources are joined by website, so one company is one row; a name from a source beats a name guessed from the domain. Companies confirmed by a Google sign-in are added too. Only general emails such as `info@acme.in` are kept, never one that looks like a person's.

A long list does not identify anyone by itself. It gives the office trick more companies to check, the location clue more offices, and the reverse DNS clue more domains.

## The script for other websites

Open `/sites`, sign in, add a website and paste the line it shows:

```html
<script src="https://YOUR-APP.onrender.com/t.js" data-key="pk_..." defer></script>
```

It asks first. Before "Accept" it stores and sends nothing, and it stays silent in browsers that send Global Privacy Control. Then it sends the page path, the name of the previous website and a random ID from a cookie of that website, so nobody is followed from one website to another. The owner sees time, company, page and city, not the IP address. The city comes from the IP address and is often wrong, so a website can add a button that calls `visitorInsights.location()`: the browser asks, and only then is the exact place saved with the visit. A website can serve its own copy of `t.js` with `data-server` set to our address, so the question appears even while our server sleeps. With `data-consent="given"` there is no question; that is only for people who already agreed, such as invited testers, and the server refuses it unless the website's owner is in `OWNER_EMAILS`. The server accepts data only from the registered domain (the browser's `Origin` header); a program can fake that header, so treat the numbers as estimates. To try it, add the website `localhost`, save the line in an `index.html` and run `python3 -m http.server 8000` in that folder.

## The office trick

Small companies use ordinary Airtel or Jio lines, so the registry shows only the ISP. But an office often runs one machine that staff reach from outside, such as `erp.acme.in`. `office_hosts.py` finds those names in public certificate logs, looks up their addresses and drops the ones on clouds and hosting companies. What is left is probably the office line, and everyone browsing from that office shares it. It never connects to the company's machines.

- `python3 office_hosts.py --domain acme.in` shows each step for one company
- `python3 office_hosts.py` checks the next 100 in the companies table, starting with companies that run their own mail server; the daily update does the same
- `python3 office_hosts.py --report` shows how many companies have such a line

## Which company is the visitor from?

Every check gives a clue: a company, a confidence and a reason. `evidence.py` groups the clues by company and shows the top three: highest confidence first, then the number of clues that agree. "Tied" means two companies are equally strong. `evaluate.py` counts a visit as unanswered when the strongest clues name different companies.

| Clue | Confidence | Code | Weak point |
|---|---|---|---|
| Google sign-in, account managed by the company | verified | `google_login.py` | Needs a click; only companies on Google Workspace |
| Google sign-in, other company email | high | `google_login.py` | The company does not manage the account |
| Signed link | high | `links.py` | The link can be forwarded |
| Email typed on the page | high | `app.py` | Not verified, anyone can type any domain |
| Company name typed | medium | `app.py` | Not verified |
| A company hostname on the same line, from the office trick or [Shodan InternetDB](https://internetdb.shodan.io) | low; medium with 2 names | `office_hosts.py`, `visits.py` | Few offices have one; the name can be old |
| Several companies fit the same address or building | possible | `visits.py` | The first three are listed, but it is never counted as an answer |
| Same browser gave an email or used a link before | high | `vid` cookie | Shared computers |
| Location shared at one named office or college, weekdays 9:00-19:00 | low; medium after 3 different days | `office.py` | Many offices are not on the map; shared buildings give no answer |
| Reverse DNS name of a company we know that also points back to the IP | medium | `visits.py` | Few companies set one |
| Registered holder of the IP block | medium | `rdap.py`, `prefix2org.py` | Registry records can be old; small offices often appear under their ISP |
| Someone else named a company from this IP (IPv6: the same /64) | low; medium after 2 people or a Google sign-in | `visits.py` | Shared offices, families at home |
| Came from a page such as `webmail.acme.in` | low | `visits.py` | Few websites are opened from there |
| Organisation that runs the network (ASN) | low | `networks.py` | Only organisations with their own network; a small ISP can slip through |
| IP in a range published in DNS, or the company's own mail server | low | `companies.py` | Often a hosting company |

When the registry or reverse DNS names the visitor's own internet provider, it is only "possible": it says who sells the line. If the VPN check fails, clues from the IP count as low.

`test_gaps.py` has one test for every visitor we once missed or named wrongly, and for every way we found to break the app.

VPN, Tor, datacentre, Private Relay and mobile addresses only use the clues that do not come from the IP: link, email, same browser and location. ISP, cloud and registry names are never shown as a company (`OPERATOR_WORDS` in `evidence.py`; add any ISP it misses).

**Tunnel addresses** (`netlists.py`): public lists of VPN, datacentre, Tor and Apple Private Relay ranges ([X4BNet](https://github.com/X4BNet/lists_vpn), [Tor](https://github.com/SecOps-Institute/Tor-IP-Addresses), Apple). `python3 netlists.py` builds the list; `--ip` checks one address. When a visitor's address is one of these the IP says nothing about an employer, so no company is guessed from it — it only catches what ip-api's own flags miss. Rebuilt daily and on deploy.

**RDAP** (`py rdap.py 49.36.0.1` to try one address) asks the regional registry for the smallest registered block around the IP. Answers also contain staff names, emails and phone numbers; these are never stored. A small block with no organisation word in its name may be one person's home line, so that name is dropped too. Answers are cached for 30 days. Some providers write themselves first and the customer below; that line is used only when it is surely an organisation. An ISP's answer is cached for that one IP only, because its block can contain smaller customer blocks.

**Signed links:** run `py links.py --new-secret` once and set the result as `LINK_SECRET` on the server and on your computer (PowerShell: `$env:LINK_SECRET = "..."`). Then `py links.py acme.com --base https://your-site/ --days 30` prints a link for that company. Changing or extending it breaks the signature. The page removes the code from the address bar and sends it only after consent.

**Network owners** (`networks.py`): IPLocate's free list of who runs each network, updated daily, no account needed. `python3 networks.py` downloads it, `--ip` looks up an address and `--company tcs.com` lists every range a company runs.

**Prefix2Org** (`prefix2org.py`): research data on who holds each IP block, new every month. Render downloads it during the build; elsewhere run `python3 prefix2org.py --latest --rir APNIC`. Its licence forbids passing the data on, so never commit it, and asks you to cite it.

**Updates:** every deploy runs `companies.py`, which refreshes all lists. While the site is running, the first home page view after 24 hours refreshes the company and network lists in the background, without a redeploy, so visits are kept. Prefix2Org changes only on deploy.

**Fingerprint without a cookie** (`fingerprint.py`): a visitor with no cookie is compared with earlier browsers using the FP-STALKER rules (at most one small change). The dashboard says "possibly the same browser" and never merges the visits, because identical phones can look the same.

**Is it right?** Collect visits from people whose company you know, write `truth.csv` and run `py evaluate.py`. It prints coverage and precision for each clue. The format is at the top of `evaluate.py`.

## Company matching (DNS)

`python3 companies.py` runs the daily update by hand: new startups, DNS details, the network list and the office trick. The address ranges a company publishes for its mail (SPF) are saved with it, and a visitor inside one gets a low-confidence company clue. Expect few matches: most small companies use hosted mail.

## Learned mappings

The home page has an optional work/college email field. Only the domain is stored (never the address; Gmail and other free providers are ignored). For 20 days that domain is a medium-confidence clue on other visits from the same public IP, unless the IP is mobile, VPN or datacentre, or two different domains have been seen on it. The same is learned from a Google sign-in, and the websites that use the script share it. The visitor is never told what others typed.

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
Only collect data after consent (the page asks first), and only from people who agreed. Delete `visitors.db` after the demo.

## Can a browsing history reveal who you are? (simulation)

`history_demo.py` repeats the experiment of "De-anonymizing Web Browsing Data with Social Networks" (Su et al., 2017) on an invented social network. It takes a history without a name, finds who posted each link, collects their followers and ranks them by how well their feed explains the history. All users are made up, and it is not connected to the visitor pages.

- `python3 history_demo.py`: how often the right user is found, for the paper's method and two simpler ones
- `python3 history_demo.py --one --links 10`: one example, step by step
- `python3 history_demo.py --visible 0.3`: the tracker sees only 30% of the clicks, as with a tracker blocker

**On a phone:** open `/history`. You play an invented person and tap links while a tracker guesses who you are. It is the same method in JavaScript (`static/history.js`) with 5,000 users, runs in the browser and sends nothing.

The invented network has 20,000 users; the paper searched over 300 million, so the percentages cannot be compared with theirs. The pattern can: more links help, the paper's method beats the simpler ones, and a clear winner is usually right.
