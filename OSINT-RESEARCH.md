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
| **Shodan / Censys** | no (needs account + API key) | Shows exposed services/banners on an IP — can suggest "this is a corporate VPN gateway," not a company name directly |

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

## 4. What I did not find
- No free, no-key **reverse WHOIS** (company name → all their IP ranges). Every option needs a paid account (WhoisXML API, etc.).
- No free source maps a **residential/mobile IP to a person or household** — this gap is structural (ISPs don't publish subscriber records), not a tooling limitation. Don't imply otherwise in your writeup.

## Recommendation for this project
Wire in the two **verified, free, no-key** sources:
1. **Tor exit-list check** — a direct, authoritative addition to `identify()`'s network-type label.
2. **HackerTarget ASN** as a fallback when the primary ipinfo lookup fails.

Everything else here is better used as **citations and a "try it yourself" section** in your report than as code, since the remaining free options are either unverified, rate-limited to near-uselessness, or need an account you'd have to create.

Sources: [PyNet Labs — Top 20 OSINT Tools](https://www.pynetlabs.com/osint-tools/) · [Hurricane Electric BGP Toolkit](https://bgp.he.net) · [HackerTarget AS/IP Lookup](https://hackertarget.com/as-ip-lookup/) · [SpiderFoot](https://github.com/smicallef/spiderfoot) · [Tor Bulk Exit List](https://check.torproject.org/api/bulk) · [is-vpn](https://github.com/josephrocca/is-vpn) · [IP2Proxy LITE](https://lite.ip2location.com/ip2proxy-lite) · [MaxMind GeoIP Anonymous IP](https://www.maxmind.com/en/geoip-anonymous-ip-database) · [EFF Cover Your Tracks](https://coveryourtracks.eff.org) · [AmIUnique](https://amiunique.org)
