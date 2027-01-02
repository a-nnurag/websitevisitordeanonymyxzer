# Industry Survey: How B2B and B2C Visitor Identification Works (state of the market, Jan 2027)

*Descriptive industry/market research — reference material for understanding how the
visitor-identification field works and how to defend against it. Not a build guide. Almost
every match-rate and database-size figure below is a vendor claim; the few independent
datapoints (Syft, Abmatic) are vendor-run but disclose method. Citations [n] map to the
Sources list at the end.*

## Bottom line

Company-level (B2B) identification rests on one load-bearing signal — the visitor's public
IP checked against proprietary IP→company databases — and the best independent test names
the right company for only ~a quarter of real B2B visitors. Person-level (B2C / "RB2B-style")
identification rests on third-party identity graphs (cookies, device IDs, IPs, hashed emails)
compiled by US data brokers; it is effectively US-only, its published rates are almost all
unaudited vendor claims, and its legal footing is contested.

## Key findings

1. **Two industries share one label.** (a) company resolution from network signals, (b) person
   resolution from identity-graph signals — different data, accuracy, and legal risk. Blending
   the two into one "identification rate" is the most common way headline numbers get inflated.
2. **IP is the load-bearing B2B signal; everything else is supplementary.** 6sense calls IP
   "our main lookup" [2]; Leadfeeder a daily-rebuilt ML IP→company DB [3]; Demandbase claims to
   classify 3.7B+ IPs and not rely on registries or rDNS [4]. Cookies/device IDs mainly
   re-recognise an already-identified worker once they go home [5].
3. **Precision, not coverage, separates B2B vendors.** In Syft's benchmark, Warmly answered for
   72% of visitors but was right on only 33%; Dealfront answered for 40%, right 58%. A single
   vendor's answer was correct 19% of the time; agreement among 3+ vendors, 84% [6].
4. **Person-level ID is a data-broker product in a sales-tool UI.** RB2B matches against
   Retention.com's identity graph (shared founder) and enriches from LinkedIn [7]; Retention.com
   resolves each visitor to a hashed email and enriches with "HEMs, MAIDs, IPs" [8][9].
5. **Nearly every published number is a vendor claim**, and vendors' own pages contradict
   themselves (Happierleads "~15%" to "up to 80%"; Vector ~10% to ~35%) [10-13]. Several
   syndicated "independent Gartner auditor" rankings were paid newswire PR [14].
6. **The regulatory frontier is person-level.** In *Krzyzek v. OpenX* (N.D. Cal., Jan 27 2026)
   a court refused to dismiss CIPA §631 / ECPA claims against an identity-graph pixel.

## Part 1 — B2B (company-level)

### Signals
- **Public IP + reverse-IP lookup (core).** JS tag captures the connecting IP, matches it
  against IP ranges mapped to organisations. Works when a company browses from its own
  registered/leased space; fails for consumer ISP, mobile, cloud, VPN, SASE [15][16]. Snitcher
  rates office networks "very high", residential/mobile "limited" [17].
- **Reverse DNS (PTR):** weak, supplementary; most consumer/cloud PTRs name the ISP/host [18][4].
- **RDAP/WHOIS + ASN/netblock:** the public foundation every IP→company DB starts from; good for
  large orgs with their own allocations, breaks for leased connectivity; "~7-10% of IPs change
  ownership monthly" (KickFire, vendor claim) [21].
- **Proprietary IP→company databases (the real product):** built on top of registry data with
  (a) observed first-party ground truth (form fills/logins with work emails from a known IP),
  (b) cookie/device co-observation (Demandbase "5.7B active cookies & EIDs" [4]; 6sense WebTag
  sends IP + cookie + MAID [2]), (c) ML classification rebuilt daily (Leadfeeder [3]; KickFire
  "TWIN Caching" [22]). Scale claims: ZoomInfo "210M IP-to-Org pairings" [25]; Demandbase "3.7B+
  IPs" [4]; Albacross "largest IP-to-company DB" [27].
- **First-party cookies = re-identification, not discovery.** Cookie a worker on the corporate
  IP, keep attributing them at home [5][17]. Safari ITP caps this (7-day / 24h) [29].
- **Third-party cookies / cookie-syncing:** blocked on Safari/Firefox, still live on Chrome
  (Google abandoned deprecation Jul 2024, retired most Privacy Sandbox Oct 17 2025) [30-33].
- **B2B intent co-ops (Bombora):** consent-based publisher network, company-level "Company
  Surge" by topic; 86% of co-op data exclusive [35-37].
- **CRM/form/enrichment (deterministic layer):** the only near-certain signal — a typed work
  email, login, or email click. Only ~3% of visitors fill forms (6sense) [43].
- **SASE / corporate-VPN egress:** traffic exits the gateway vendor's IP (Zscaler AS22616), not
  the employer; careful vendors flag these ranges rather than attribute them [16][44][45]. A
  full-tunnel VPN out the company's *own* datacentre is the exception that resolves cleanly [43].
- **Distinguishing VPN/proxy/CGNAT/hosting:** commercial classification feeds + published range
  lists; suppress rather than guess. IPv6 is nearly invisible (Syft: no vendor >10/138 right) [6].

### Companies (B2B)
Leadfeeder/Dealfront, Snitcher, Clearbit→HubSpot (Breeze), ZoomInfo WebSights, Demandbase,
6sense, Albacross, Lead Forensics, KickFire (Foundry), Bombora, Factors.ai, Koala (shut down
Sep 2025 after Cursor acquisition). All company-level rates are vendor claims except the Syft
and Abmatic datapoints below.

### How B2B numbers get inflated
Denominator games (all sessions vs business-only vs unique companies); coverage sold as
accuracy; blended person+company numbers; legitimate filtering that also shrinks the denominator.

## Part 2 — B2C / person-level

### Signals
- **The pixel** sends IP, UA, page context, and any readable/settable identifiers; resolves each
  visitor to a hashed email via the vendor's identity graph [8][66][67].
- **Identity graphs (the core asset):** persistent maps linking cookie IDs, device IDs/MAIDs,
  IPs and addresses to hashed emails and named people, built from publisher "partner marketing"
  opt-ins, cookie-syncing (alive on Chrome), and offline data-broker records (LiveRamp AbiliTec
  → RampID) [68-72].
- **Hashed-email matching:** SHA-256 of a normalised email; "pseudonymous" in name only — anyone
  with the email computes the same hash, which is why it works as a join key. FTC: hashing does
  **not** make data anonymous.
- **The US "RB2B-style" model:** match cookies/device IDs/IP against Retention.com's graph →
  LinkedIn profile; geofenced to US IPs; abandons identification behind a VPN/proxy; non-US falls
  back to company-level via Demandbase [74][75].
- **Fingerprinting:** probabilistic join when cookies are missing; being degraded by browsers and
  treated as consent-gated by UK/EU regulators [79][80].
- **First-party authentication (the clean alternative):** LiveRamp ATS / FedCM — login-based
  identity, no covert cross-site deanonymization.

### Companies (person-level)
RB2B, Retention.com, Customers.ai, Vector, Warmly, Leadpipe, Happierleads, LiveRamp, FullContact/
Opensend. **No independent, reproducible benchmark of person-level accuracy exists** [1]; the
"Gartner auditor" studies were paid PR [14][86][87].

## Part 3 — Performance & limits (best evidence)
- **Syft (Nov 2026, method disclosed):** 400 work-email form fills, 60 sites. Correct: Warmly 24%,
  Dealfront 24%, Snitcher 17%, Clearbit 13%, PDL 10%, Versium 4%; 4-vendor stack 31%; ceiling
  ~37%. Non-US collapsed; IPv6 near-zero [6].
- **Abmatic (vendor-run):** 1.2M sessions, 46.8% resolved to a company but only 20.9% of those
  high-confidence; per-site 13–64% [88].
- **Person-level:** RB2B 15–45% of US traffic; Reddit users report "VERY inaccurate" and pulled
  spend after weeks (anecdotal) [95].
- **Why it degrades:** remote/residential IPs, split-tunnel VPN, mobile/CGNAT, IPv6, privacy
  relays, browser protections. One vendor estimate: 35–60% of B2B knowledge-worker traffic now
  residential (unsourced) [16].
- **How to read any vendor number:** ask for the denominator, precision vs ground truth, US/non-US
  split, whether person+company are blended, and whether ISP/bot/SASE traffic was removed first.

## Part 4 — Privacy / legal / platform trends
- **GDPR:** dynamic IP can be personal data (*Breyer*); EU-native vendors stay company-level and
  aggregate; person-level vendors geofence the EU. Criteo fined €40M, upheld Mar 2026.
- **Fingerprinting:** Google allowed it (Feb 2025); ICO called that "irresponsible"; consent-gated
  in UK/EU.
- **US:** CIPA wiretap/pen-register litigation; SB 690 (eff. Jan 1 2027) narrows pen-register but
  §631 wiretap survives; *Krzyzek v. OpenX* lets identity-graph claims proceed.
- **India DPDP:** substantive duties from May 13 2027; consent-centric, no broad legitimate-interest
  basis → person-level ID of Indian visitors without consent is hard to justify.
- **Browsers:** Safari blocks 3p cookies + restricts fingerprinting; Firefox TCP + FP protections
  ("unique users cut ~half"); Chrome keeps 3p cookies, retired Privacy Sandbox.

## Synthesis
B2B load-bearing stack: public IP → continuously relabelled IP→company DB → first-party-cookie
re-identification. Realistic outcome: ~a quarter to a third of B2B visitors correctly named at
company level, near-zero on mobile/IPv6/SASE. Person-level load-bearing asset: the US third-party
identity graph; works only where a permissive legal environment and consumer-scale graphs overlap
(the US). The durable, lower-risk edge everywhere is deterministic first-party identity (forms,
logins, email clicks) plus company-level signals; the covert person-level layer is the part most
likely to be narrowed by courts, regulators and browsers.

## Caveats
Almost every figure is a vendor claim; the strongest quantitative evidence (Syft, Abmatic) is
vendor-run. Reddit/review evidence is anecdotal and was mostly reached via aggregators. Legal
analysis is descriptive, not advice.

## Sources
[1] aidasalessystems.com/blog/website-visitor-identification · [2] foursets.com/review/6sense ·
[3] cllimber.com · [4] demandbase.com/products/account-intelligence/account-identification ·
[5] martech.org/abms-corporate-ip-problem · [6] syftdata.com/benchmark/visitor-id ·
[7] foursets.com/review/rb2b · [8] retention.com/solutions/retailers · [9] retention.com/platform ·
[10] vector.co/websiteid · [11] foursets.com/review/vector · [12][13] happierleads.com ·
[14] barchart.com (ABNewswire PR) · [15] docs.snitcher.com/product/how-snitcher-works ·
[16] leadboxer.com/learn/ip-to-company-lookup · [17] foursets.com/review/snitcher ·
[18] demandbase.com blog · [21][22][24] kickfire.com · [25][28] pipeline.zoominfo.com ·
[27] albacross.com · [26] leadforensics.com · [29] snowplow.io/learn/browser-fingerprinting ·
[30] arxiv.org/pdf/2606.26390 · [31] cookieconfirm.com · [35-37] bombora.com / abmatic.ai ·
[43] b-happy.fun/vpn-and-proxy-ip-company-identification · [45] myipscan.net/ip-ranges/zscaler ·
[54] 6sense.com/blog · [61] factors.ai · [66] geysera.com · [67] optoutreport.com ·
[68] genflows.com · [70] ppc.land/rampid · [72] crackedlabs.org/en/identity-surveillance ·
[73] liveramp.com/blog/rampid-explained · [74] clugtm.com · [79] ico.org.uk (fingerprinting) ·
[84] leadpipe.com · [88] abmatic.ai/blog/what-is-reverse-ip-lookup · [94][95] zoominfo / gtmranked ·
[97] iapp.org (Breyer). Full URLs in the conversation's research report.
