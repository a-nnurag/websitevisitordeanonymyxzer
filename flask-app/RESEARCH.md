# Website visitor de-anonymization: tools, methods and research

Compiled 13 December 2026. A survey of the main tools found by web search, not every tool on the market.

Evidence labels: **[paper]** academic study, **[vendor]** the company's own claim, **[third party]** review site, blog or law firm summary. Vendor and review numbers are not independently tested.

## 1. Two kinds of identification

- **Company level:** "someone from Acme visited". Mostly starts from the IP address.
- **Person level:** "Priya from Acme visited". Needs someone who already knows the visitor (a form, a login, an email link, or a partner's identity data) to share that link.

## 2. Tools

| Tool | Level | How it is described to work | Source |
|---|---|---|---|
| Snitcher | Company, then person after self-identification | IP matched to its business-network database; forms, logins, tracked email links and `identify()`; first-party cookie links past and future visits | [vendor](https://docs.snitcher.com/product/how-snitcher-works) |
| 6sense | Company (account) | "Company Graph" joining IP, cookies and mobile advertising IDs, matched by probability | [vendor](https://6sense.com/blog/6sense-match-rates-explained-capturing-intent-and-identifying-accounts) (2021) |
| Demandbase | Company (account) | IP intelligence, its own ad-network data, licensed Bombora intent data | [third party](https://zenabm.com/blog/b2b-intent-data-providers) |
| RB2B | Person (US only), company elsewhere | Matches the visitor against partner identity data using cookies, device IDs and IP | [third party](https://www.getmacha.com/blog/rb2b-guide), [privacy policy](https://www.rb2b.com/privacy-policy) |
| Warmly, Vector | Person and company | Grouped with person-level tools in roundups; method not checked | [third party](https://www.artisan.co/blog/the-best-website-visitor-identification-tools) |
| Leadfeeder (Dealfront), Lead Forensics, Leadinfo, Albacross | Company | Reverse IP lookup; Albacross says it combines registry, DNS and other signals | [Leadfeeder](https://www.leadfeeder.com/blog/website-visitor-identification/find-a-company-by-ip-address/), [Albacross](https://www.albacross.com/newsroom/reverse-ip-lookup) |
| Clearbit Reveal | Company | Reverse IP; says remote work made plain IP lookup less effective | [vendor](https://clearbit.com/blog/ip-intelligence-for-remote-work) |
| Bombora (not a visitor ID tool) | Company interest | A co-op of publisher sites reports which topics a company is reading about | [third party](https://www.docket.io/resources/research/bombora-review) |

## 3. Use cases

Sales follow-up on companies that looked but did not fill in a form; account-based marketing (ads and page content aimed at chosen companies); "intent" scoring of who is researching a topic; sending alerts to Slack or a CRM. The same techniques also serve fraud detection and security, and can be misused to profile individuals.

## 4. How the database is built

1. **Registry data.** Crawl WHOIS/RDAP records of allocated networks and keep the most specific owner of each address ([ipapi.is](https://ipapi.is/ip-to-company.html), vendor). Weak point: many small firms use their provider's addresses, so the record names the ISP.
2. **DNS.** Reverse DNS names, plus a company's domain records. Reverse DNS usually names the provider, not the customer ([background](https://en.wikipedia.org/wiki/Reverse_DNS_lookup)).
3. **Learned IP-to-company links.** Cookie a person while they are on the office IP, then recognise them when they work from home. 6sense says it does this ([blog](https://6sense.com/blog/6sense-match-rates-explained-capturing-intent-and-identifying-accounts), vendor).
4. **Ad and publisher data.** Cookies, advertising IDs and page topics from publisher networks and ad platforms (6sense, Demandbase, Bombora above).
5. **Identity graphs for people.** Emails are lowercased, trimmed and hashed; two parties holding the same hash can join their records ([explainer](https://ppc.land/identity-resolution/), third party). A hash of an email is not anonymous, because addresses can be guessed and hashed ([explainer](https://havenmessenger.com/blog/posts/hashed-email-identity-resolution/)).

## 5. How records are enriched

After a company match: industry, employee count, headquarters, social profiles ([Snitcher](https://docs.snitcher.com/product/how-snitcher-works)). After a person match: name, LinkedIn profile, business email ([RB2B review](https://www.getmacha.com/blog/rb2b-guide)). Then pageviews, referrer and campaign tags are attached to the same record.

## 6. Research papers

| Paper | Main finding |
|---|---|
| [Eckersley, How Unique Is Your Web Browser? (2010)](https://gwern.net/doc/www/coveryourtracks.eff.org/f56d1c28d08db1a7c3b0eeba1a51a40fede53f57.pdf) | 83.6% to 94.2% of collected browser fingerprints were unique, depending on Flash/Java |
| [Acar et al., The Web Never Forgets (CCS 2014)](https://securehomes.esat.kuleuven.be/%7Egacar/persistent/the_web_never_forgets.pdf) | Canvas fingerprinting on over 5% of the top 100,000 sites; also evercookies and cookie syncing |
| [Englehardt and Narayanan, 1-million-site measurement (CCS 2016)](https://www.cs.princeton.edu/~arvindn/publications/OpenWPM_1_million_site_tracking_measurement.pdf) | Large measurement of cookie and fingerprint tracking; tool (OpenWPM) is open source |
| [Su, Shukla, Goel, Narayanan, De-anonymizing Web Browsing Data with Social Networks (WWW 2017)](https://dl.acm.org/doi/10.1145/3038912.3052714) | "Anonymous" browsing histories can be linked to social media profiles using public data |
| [Zimmeck et al., Cross-device Tracking (USENIX Security 2017)](https://www.usenix.org/conference/usenixsecurity17/technical-sessions/presentation/zimmeck) | How common cross-device trackers are, and how to detect them |
| [Senol et al., Leaky Forms (USENIX Security 2022)](https://www.usenix.org/conference/usenixsecurity22/presentation/senol) | Emails sent to trackers before the form was submitted, without consent, on 1,844 sites (EU crawl) and 2,950 (US crawl) of the top 100,000 |
| [Nabi et al., Lost in the Prefix (2026 preprint)](https://arxiv.org/abs/2605.21937) | IP geolocation median error on mobile networks is 179 to 207 km, against 3 to 16 km on fixed networks |
| [Gharaibeh et al., Router Geolocation (IMC 2017)](https://ensa.fi/papers/geolocation_imc17.pdf) | Geolocation databases are less accurate than advertised for routers |

## 7. Blogs and LinkedIn

- [Kyle Ackerman, LinkedIn (2021)](https://www.linkedin.com/pulse/youre-using-ip-tools-website-visitor-identification-kyle-ackerman-): IP tools find only the company; claims only about 11% of companies register their own IP addresses. It promotes the author's product and gives no method.
- [6sense: IP lookup only scratches the surface](https://6sense.com/blog/ip-lookup-only-scratches-the-surface-of-buyer-data/) [vendor]
- [Princeton CITP: a look back at canvas fingerprinting](https://blog.citp.princeton.edu/2016/01/12/retrospective-look-at-canvas-fingerprinting/)

LinkedIn results were mostly marketing. No independent, controlled accuracy test of these tools turned up.

## 8. Legal

United States, California: lawsuits under the wiretap law (CIPA) have targeted website tracking. SB 690, signed 30 September 2026, ended private "pen register" suits against websites, but other claims may remain ([summary](https://www.blankrome.com/news-and-events/new-california-ruling-and-legislation-provide-some-relief-for-businesses-facing-website-tracking-claims/), law firm). **India's data protection law and EU GDPR rulings were not researched**; check them before collecting data from real visitors.

## 9. What this means for this project

| Already in the app | Missing compared with commercial tools |
|---|---|
| IP, reverse DNS, IP lookup, fingerprint, repeat-visit count, WebRTC test | Own IP-to-company table, first-party cookie, self-identification (form or email link), linking earlier visits |

A small experiment that shows the whole idea with your own consenting testers: set a first-party cookie, add an optional email field, and on submission attach that email to the earlier visits with the same cookie. It demonstrates how "anonymous" becomes "named" without any bought data.
