# OSINT sources applicable to this project

Researched via web search and spot-tested with curl from this machine. "Verified" means I actually queried it and got a real response; "unverified" means the source describes it but I didn't test it.

## 1. IP → organization (strengthens `identify()` in `server.js`)

| Source | Verified? | Notes |
|---|---|---|
| **ipinfo.io** (already used) | yes | Free, no key, light rate limit; 50k/mo with a free token |
| **Hurricane Electric BGP Toolkit** (`bgp.he.net`) | no (web UI only) | Shows ASN, prefix, owning org, upstream providers — good for manual lookups in a report, not a clean API |
| **HackerTarget ASN API** | **yes**, tested: `curl https://api.hackertarget.com/aslookup/?q=1.1.1.1` → `"1.1.1.1","13335","1.1.1.0/24","CLOUDFLARENET, US"` | Free, no key, capped ~50 queries/day. Good as a free fallback when ipinfo is rate-limited |
| **RIR records (ARIN/RIPE/APNIC/RDAP)** | not reachable from this sandbox (connection timed out to `rdap.org`) | Standard protocol; try from your own machine. This is the authoritative source — ipinfo and HackerTarget are just wrappers around this data |
| **crt.sh by IP address** | **tested, does not work** — `crt.sh/?q=<ip>&output=json` returns 404 | crt.sh (Certificate Transparency) only searches by *domain*, not by IP. Useful in the *other* direction: domain → subdomains/infrastructure, not for identifying a visitor's IP |
| **SpiderFoot** (open source, `github.com/smicallef/spiderfoot`) | no (not run) | 200+ correlated OSINT modules (IP, ASN, domain, email). Overkill to embed in a Node app, but worth citing as "the professional-grade version of what this project does" in your report |
| **Shodan InternetDB** | **yes**, tested: `curl https://internetdb.shodan.io/1.1.1.1` → open ports, hostnames, CPEs, vulns, no key | Free, no key, no account — rare for Shodan data. **Wired in**: adds hostnames/ports from Shodan's own internet-wide scanning to every visit and to `/api/whoami`/`privacy-ceiling.html`. Legitimate because Shodan is scanning the public internet itself, not querying breach data. 404 = that IP was never scanned, handled as "no data," not an error |
| **Shodan search / Censys search** | no (needs free account + API key) | Broader than InternetDB (full search, not per-IP lookup) but needs you to create an account — held off |

## 2. VPN / proxy / Tor / hosting detection (strengthens the "cloud / VPN" network-type label, currently just an ASN-name keyword guess)

| Source | Verified? | Notes |
|---|---|---|
| **Tor Project bulk exit list** | **yes**, tested: `curl https://check.torproject.org/torbulkexitlist` returns a plain-text IP list | Free, official, no key. Direct, authoritative "is this a Tor exit" check |
| **is-vpn** (`github.com/josephrocca/is-vpn`) | no | Free/open-source daily-updated VPN & datacenter IP list on GitHub. Author's own caveat: "at the cost of accuracy" |
| **IP2Proxy LITE** | no | Free tier, but public proxies only — misses VPN/Tor/hosting |
| **MaxMind GeoIP Anonymous IP / Anonymous Plus** | no (paid, free trial only) | Flags Tor, VPN, hosting and public proxy together — the commercial-grade equivalent |
| **ipinfo Privacy Detection API** | no (paid add-on) | Same category as MaxMind's |

## 3. Fingerprinting & anti-fingerprinting references (for `ANALYSIS.md` / `COUNTERMEASURES.md`, not code)

- **AmIUnique**, **EFF Cover Your Tracks** (formerly Panopticlick), **BrowserLeaks** — public testers that score how unique/trackable a given browser is. Good citations and a good "run this yourself" link for your report.
- **ipleak.net / dnsleaktest.com** — check whether a VPN is actually leaking your real IP via WebRTC/DNS. Relevant to the WebRTC-leak point already in the Flask version's README.
- **CanvasBlocker, Canvas Defender, Chameleon** (browser extensions) and Firefox's built-in `privacy.resistFingerprinting` — the real defenses behind the claims already in `COUNTERMEASURES.md`.
- Academic survey: *Browser Fingerprinting Using WebAssembly* (arXiv 2506.00719) — citable source for the canvas/WebAssembly fingerprinting technique.

## 3b. Deliberately excluded: breach/leak lookup services
Searching further surfaced "data breach search engines" (Leak-Lookup, DeHashed, and similar) that let you search by IP, email, or username. These are not OSINT in the sense used above — they query **stolen data** (leaked databases, hacked forums), not public records or legitimate internet scanning. Even though the search page is public, what it searches isn't. Querying one about your own site's visitors would cross the exact line this project draws elsewhere: it stops being "clever legal data assembly" and becomes "using breached data about people who never agreed to be in it." Not implemented, and shouldn't be, by this project or in your report's recommendations.

## 4. What I did not find — and why it doesn't exist, not just "I didn't search hard enough"

This is the strongest point for your report: the two biggest de-anonymization steps are missing not because no one built the tool, but because the information the tool would need is kept out of public reach on purpose.

### 4a. Reverse WHOIS (company name → every IP range they own)
What this project already does is **forward**: given an IP, find the owning org (`ipinfo`, HackerTarget ASN, Hurricane Electric). Reverse WHOIS asks the opposite question: given "Acme Corp," list every IP block registered to them.

- **Why it's not free:** the raw data (RIR registration records at ARIN/RIPE/APNIC) is public and queryable one IP at a time. But indexing *all* records so you can search by owner name takes continuously crawling and re-indexing millions of records — real infrastructure cost. Companies that built that index (WhoisXML API, DomainTools, SecurityTrails) sell access to recoup it; none publish a free equivalent.
- **Why it matters less for your threat model anyway:** it would help *attribute infrastructure to a known company*, not identify an unknown visitor. It's a recon tool for "map Acme's network," not "who just visited my site."

### 4b. Residential/mobile IP → the person or household behind it
This is the one people assume exists because ISPs obviously *know* it internally. It isn't public, and that's by design:

- **Who actually holds this mapping:** the ISP (Jio, Airtel, Comcast...) alone, in their own subscriber database. It is never published, sold in bulk, or exposed through an API — not even a paid one, to the general public.
- **The only legitimate way to get it:** law enforcement or a civil litigant serves the ISP with a subpoena or court order; the ISP discloses the subscriber tied to that IP *at that timestamp* (CGNAT means many people can share one IP at once, so the timestamp matters). This is a legal process with judicial oversight, not a lookup.
- **Why this is the actual privacy boundary, not a technical one:** every defense in `COUNTERMEASURES.md` (VPN, fingerprint randomization, clearing storage) is you protecting yourself against a technical capability someone else has. This gap is different — no browser setting is needed here, because the capability itself doesn't exist outside a legal process. It's privacy protection built into *how the internet is regulated and operated*, not into your browser.
- **What this means for every "deanonymizer" product, including Snitcher:** this is exactly why they stop at "company" and never claim "person." A vendor identifying an individual behind a residential IP without legal process would be acquiring data no legitimate source sells — a strong signal of a data breach, scraped/leaked records, or an illegal data broker, not a feature.

**For your report:** this is the line to draw between "clever OSINT" and "something is wrong." Everything in sections 1–3 is public or semi-public data, assembled cleverly. The moment any tool claims to map a home IP to a named individual with no subpoena involved, that's not a smarter algorithm — it's using data that shouldn't be available at all, and the right response is to ask *where did this come from*, not *how did they build it*.

## Recommendation for this project
Wire in the two **verified, free, no-key** sources:
1. **Tor exit-list check** — a direct, authoritative addition to `identify()`'s network-type label.
2. **HackerTarget ASN** as a fallback when the primary ipinfo lookup fails.

Everything else here is better used as **citations and a "try it yourself" section** in your report than as code, since the remaining free options are either unverified, rate-limited to near-uselessness, or need an account you'd have to create.

Sources: [PyNet Labs — Top 20 OSINT Tools](https://www.pynetlabs.com/osint-tools/) · [Hurricane Electric BGP Toolkit](https://bgp.he.net) · [HackerTarget AS/IP Lookup](https://hackertarget.com/as-ip-lookup/) · [SpiderFoot](https://github.com/smicallef/spiderfoot) · [Tor Bulk Exit List](https://check.torproject.org/api/bulk) · [is-vpn](https://github.com/josephrocca/is-vpn) · [IP2Proxy LITE](https://lite.ip2location.com/ip2proxy-lite) · [MaxMind GeoIP Anonymous IP](https://www.maxmind.com/en/geoip-anonymous-ip-database) · [EFF Cover Your Tracks](https://coveryourtracks.eff.org) · [AmIUnique](https://amiunique.org)
