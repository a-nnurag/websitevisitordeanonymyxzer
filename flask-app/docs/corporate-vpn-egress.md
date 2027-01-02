# Corporate VPN / SASE Egress and Company Identification

*Research on whether "corporate VPN → the company's own IP" is a usable identification signal.
Organisation-level, defensive. Verdict: a real signal but a narrow one that mostly misses the
small companies this project targets.*

## Verdict

A website's reverse-IP lookup sees one of three things, and only the first names the employer:

| Access model | What the site sees | Names the employer? |
|---|---|---|
| On-prem VPN, **full-tunnel**, own block | company gateway IP | **Yes** |
| On-prem VPN, **split-tunnel** | home/ISP IP | No (VPN bypassed for web) |
| SASE default (Zscaler ZIA, Netskope, Cloudflare WARP, Prisma, Cato) | **vendor's** cloud IP | No — looks like proxy/hosting |
| SASE with **BYOIP** (company brings its own registered block) | employer block | Yes |
| SASE "dedicated egress IP" (leased) | vendor IP reserved for one tenant | No (registers to vendor, not employer) |
| Tailscale/Twingate default, no exit node | user's own ISP IP | No |
| On-prem office, static attributable IP | office IP | Yes, if static & registered |

So it helps only for: full-tunnel on a company-owned block, BYOIP, or office work on a static
registered IP — i.e. companies big enough to run those. It does **not** reach small firms on
consumer broadband.

## Why it mostly fails in practice

- **Split tunneling is the modern default.** Microsoft/Cisco actively recommend it (M365/Teams/Zoom
  break-out for performance); practitioner forums (Fortinet/Palo Alto) say "most companies" split
  and "all internet traffic egresses locally to the user." So general web browsing carries the
  *home* IP, not the company's. (No clean 2026 percentage found — "majority" is inferred from vendor
  defaults and forum consensus, not a survey.)
- **Default SASE egresses on the vendor's IP.** Zscaler ZIA replaces the client IP with a Zscaler IP
  at the destination; the traffic reads as the security vendor, not the customer. A "dedicated egress
  IP" is **not** employer-attributable — it still registers to the vendor in RDAP. Only **BYOIP** puts
  the company's name in the registry.
- **IP-intelligence providers confirm this.** IPinfo types every range from WHOIS (BUSINESS /
  EDUCATION / GOV / ISP / HOSTING) and names a company "only when the visitor is on that company's
  own network"; a corporate gateway like Zscaler is "counted as one employee behind the gateway, with
  the provider recorded and the company left empty." IPinfo labels Zscaler's ASN (AS22616) as
  "Zscaler, Inc. / Hosting." MaxMind exposes only anonymity flags. **None** of the major providers
  reverse a shared SASE range to the end customer — that data isn't in WHOIS.
- **Small companies, especially in India (the target).** CGNAT is pervasive ("almost all tier-2 and
  many tier-1 ISPs use CGNAT"), a static IP is a paid extra many don't buy, and remote staff are on
  split-tunnel or no VPN. Frequently there is no company-attributable IP at all.
- **Vendor marketing contradicts its own docs.** Leadfeeder advertises "identify remote/VPN workers"
  but its help page says it *filters out* ISP/home/mobile traffic because "the visit reflects the
  provider, not the employer." Both can't be true.

## Implication for this project

1. **Detect-and-label, don't attribute.** Extend `netlists.py` to also label SASE vendor ranges
   (Zscaler, Netskope, Cloudflare WARP — all publish their CIDRs) as "VPN/proxy — company unknown,"
   alongside the VPN/Tor/datacentre/Private-Relay ranges it already flags.
2. **Only claim a company when the egress is its own BUSINESS-typed block** (RDAP-registered to the
   org, not VPN/hosting-flagged).
3. **Record a confidence tier:** own-block > dedicated-egress (only if you happen to know the
   allocation) > none. Shared SASE egress attributed to a customer is a guaranteed false positive.

## Caveats
Reddit wasn't directly reachable by the search tools; practitioner evidence came from mirrors and
equivalent IT forums (Fortinet/Palo Alto/Cisco communities, India's TechEnclave). The "split-tunnel
is the majority" and India/SMB points rest on forum posts and vendor docs, not surveys — treat the
direction as solid, exact proportions as anecdotal. Sources: vendor docs (Zscaler, Netskope,
Cloudflare, Palo Alto, Cato, Tailscale, Twingate), IPinfo/MaxMind classification docs, and the
forums above; full URLs are in the conversation's research.
