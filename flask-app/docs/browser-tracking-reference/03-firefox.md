# Chapter 3: Mozilla Firefox (Gecko)

*Status: Firefox 162, 31 December 2026. Items marked [Analysis] are reasoning, not a sourced claim.*

## 1. Engine, cadence and market position

Firefox runs on Mozilla's own **Gecko** engine. Chrome, Edge, Opera and Brave are Chromium-based, so their privacy behaviour does not carry over.

- **Cadence:** two-week releases began with Firefox 155 (1 Sep 2026) [1], described as an experiment Mozilla may revise [2].
- **Current version:** Firefox 162 (8 Dec 2026); 163 expected 12 Jan 2027 [3]. Managed orgs may run the slower ESR (153 is a recent branch) [4].
- **Share:** 2.48% all platforms (Nov 2026) [5]; 6.11% desktop (Sep 2026) [6].

[Analysis] A small user base cuts both ways: being a Firefox user is itself a distinguishing signal.

## 2. Identification surface and entropy

W3C estimates a little over 30 bits of entropy could single out any person and treats defences as mitigations [7].

| Surface | Firefox position |
|---|---|
| User-Agent | macOS version capped at 10.15 since FF 87; ARM Macs report as Intel [8] |
| CPU cores | Reported as 4 or 8 under fingerprinting protection [9][10] |
| Screen | Taskbar/dock geometry hidden in all modes [10] |
| Canvas | Noise added on read-back under fingerprinting protection [9] |
| Fonts | Non-standard local fonts withheld under fingerprinting protection [9] |
| Language, timezone | Deliberately preserved — sites need them [10] |
| Battery Status | **Obsolete:** closed to web content since FF 52 [11] |
| Local network | Permission required (below) |

**Local network access.** FF 151 (19 May 2026) began extending permission prompts beyond Strict users [12]; Mozilla describes them as on by default for all desktop users from FF 153 [13]. Silent localhost/LAN probing should be treated as a closing channel and was never a legitimate identification method.

## 3. Cookies, storage and tracking protection

**SameSite.** Firefox does **not** treat unlabelled cookies as `Lax`; they behave as `SameSite=None`. The change was closed WONTFIX after site breakage [14]. Set the attribute explicitly.

**Total Cookie Protection & partitioning.** State is keyed by resource origin *and* top-level site [15]; an embedded service gets a separate "jar" on every site. Network state partitioned by default since FF 85; cookies since FF 103 [15]. **CHIPS** (`Partitioned`) enabled beyond Nightly in FF 141 [16]. *Residual gap:* transitional heuristics can grant a third party 30 days of unpartitioned access after certain interaction-driven pop-up/navigation patterns [15].

**Enhanced Tracking Protection (ETP) tiers**

| | Standard (default) | Strict | Custom |
|---|---|---|---|
| Third-party cookies | Known trackers blocked, rest isolated [17] | Cross-site cookies blocked [17] | user's choice |
| Tracking content | Private Windows only [17] | All windows [17] | user's choice |
| Listed fingerprinters/cryptominers | Blocked [17] | Blocked [17] | user's choice |
| Bounce-tracking protection | not a listed Standard feature [17] | on, since FF 133 [18] | – |
| URL tracking-parameter stripping | off [19] | on [19] | – |

Strict can break logins, forms, payments, video [17]. Bounce-tracking protection detects redirect *behaviour* rather than a list [18].

## 4. Fingerprinting defences (three distinct layers)

1. **Blocklist ("known fingerprinters").** Disconnect-listed scripts blocked; unlisted missed; exceptions made to keep sites working [9].
2. **Fingerprinting Protection ("suspected fingerprinters").** Limits what unblocked scripts read. FF 145 (Nov 2025) completed a second phase for Private/Strict — Mozilla said it roughly halved uniquely-appearing users [21]. FF 151 strengthened **Standard** mode — about 14% fewer uniquely identifiable users on average, 49% on macOS [12]. (Older docs listing this as Private/Strict only predate FF 151 [9][19].)
3. **Resist Fingerprinting (RFP).** `about:config` option favouring uniformity [22]: timezone reported as UTC/Iceland, locale en-US, timestamps rounded ~16.67 ms, canvas noised, screen matched to window, fonts limited to OS. Costs: wrong times, image artefacts, sluggish animation, ignored dark mode. Mozilla steers most users to Fingerprinting Protection instead [22]. [Analysis] In ordinary Firefox an RFP user may look *unusual* even though individual values are generic.

## 5. XS-Leaks and login detection

| Channel class | Firefox status | What closes it |
|---|---|---|
| Embedded requests carrying another site's login cookies | **Largely closed by default** [Analysis] | Cookie partitioning (except after a storage-access grant) |
| Cross-site HTTP cache probing | **Largely closed** since FF 85 [15] | Partitioned cache (harder, not impossible [24]) |
| Load/error and redirect signals | **Reduced; site-dependent** [Analysis] | Fetch Metadata, SameSite, framing controls |
| Window-reference signals | **Open unless target opts out** | COOP [25] |
| Script reading of `:visited` | **Obsolete:** always reports unvisited [26] | Browser default |
| Other `:visited` side channels | **Partly open:** history partitioning in development [27] | Future partitioning |
| CPU-cache side channels | **Open in principle:** low-priority bug [28] | No complete site-side fix |

Points for defenders: partitioning does **not** cover top-level windows (a page in its own window is first-party, so COOP + explicit SameSite still matter) [Analysis]; Firefox sends the four `Sec-Fetch-*` headers since FF 90 [29] (they only inform — the *server* must reject); COOP cuts cross-site window references while iframes need framing protections [25], and COEP+COOP enable cross-origin isolation which *restores* high-res timers [30], so COEP is not a general anti-leak switch.

**For this project:** probing whether a visitor is logged in to an unrelated service is covert, unreliable on Firefox, and unnecessary for identifying an organisation. Out of scope.

## 6. Federated login

**FedCM: not supported** in any Firefox release including 162 [32]; a Mozilla engineer said it is not on the roadmap, since once Chrome kept third-party cookies there was no clear route to adoption [33].

**Storage Access API: supported** [34] — denied without first-party interaction within 30 days; grants lapse after 30 days; prompt appears once an origin has asked on more than a threshold of sites. **Storage Access Headers** (`Sec-Fetch-Storage-Access`) appear from FF 147 [35] but the umbrella bug is open [36] — feature-detect. [Analysis] Standard redirect-based OpenID Connect / SAML is the strongest organisational signal: the IdP asserts membership and the visitor knowingly takes part.

## 7. What a site can legitimately learn

**Without asking:** source IP (hence a probable network owner / approximate region), browser family + major version + coarse platform, preferred languages, first-party logs, Global Privacy Control (since FF 120; Do Not Track removed from settings in 135) [37]. [Analysis] IP→organisation yields a *probable network owner*, not a confirmed employer; VPNs, home working, mobile and shared offices all break it — report confidence and allow "unknown."

**With informed consent:** organisation name (visitor-supplied), verified work-email domain, SSO claims, permission-gated data such as location.

"Technically available" is not "legally exempt": EDPB Guidelines 2/2023 (v2.0, Oct 2024) place fingerprinting within ePrivacy Art. 5(3) and note IP-based tracking can fall there too [38].

## 8. Summary and defender's checklist

Default Firefox removes much classic cross-site tracking surface: cookies and network state partitioned, listed trackers' cookies blocked, fingerprinting signals increasingly coarse. Residual risks: passive network data, window-based leaks against sites without COOP, unfinished `:visited` partitioning, and fingerprinting reduced but not eliminated.

**Site operators**
- [ ] `SameSite=Lax`/`Strict` + `Secure` + `HttpOnly`; never rely on a default.
- [ ] Enforce Fetch Metadata with a fallback.
- [ ] COOP `same-origin` (or `same-origin-allow-popups`).
- [ ] CSP `frame-ancestors` + `X-Frame-Options`.
- [ ] Uniform responses for logged-in/out cross-site requests; test Standard, Strict, Private, ESR.

**This project**
- [ ] Ask first; prefer self-declaration / verified domain / SSO, IP as a hint only.
- [ ] Store organisation + confidence, not raw fingerprints; short retention.
- [ ] Don't probe third-party logins, link social accounts, or name individuals; honour opt-out signals.

## References

1. Mozilla SUMO Blog, 19 Aug 2026 — https://blog.mozilla.org/sumo/2026/08/19/firefox-new-release-cadence-and-what-to-expect/
2. gHacks (secondary), 14 Jul 2026 — https://www.ghacks.net/2026/07/14/firefox-switches-to-two-week-release-cycle-starting-september-2026/
3. Mozilla enterprise release notes — https://firefox-admin-docs.mozilla.org/release-notes/
4. Mozilla, Firefox 153 ESR release notes — https://www.firefox.com/firefox/153.0esr/releasenotes/
5. StatCounter all platforms — https://gs.statcounter.com/browser-market-share/worldwide
6. StatCounter desktop — https://gs.statcounter.com/browser-market-share/desktop/worldwide/
7. W3C, Mitigating Browser Fingerprinting (25 Sep 2025) — https://www.w3.org/TR/fingerprinting-guidance/
8. MDN, Firefox UA string reference — https://developer.mozilla.org/docs/Web/HTTP/Headers/User-Agent/Firefox
9. Mozilla SUMO, Protection against fingerprinting — https://support.mozilla.org/kb/firefox-protection-against-fingerprinting
10. Mozilla Security Blog, 10 Nov 2026 — https://blog.mozilla.org/security/2026/11/10/
11. MDN, Firefox 52 for developers — https://developer.mozilla.org/docs/Mozilla/Firefox/Releases/52
12. Mozilla, Firefox 151 release notes (19 May 2026) — https://www.firefox.com/firefox/151.0/releasenotes/
13. Mozilla SUMO, Local network permissions — https://support.mozilla.org/kb/control-personal-device-local-network-permissions-firefox
14. Bugzilla 1617609, SameSite=Lax by default (WONTFIX) — https://bugzilla.mozilla.org/show_bug.cgi?id=1617609
15. MDN, State Partitioning — https://developer.mozilla.org/docs/Web/Privacy/Guides/State_partitioning
16. Bugzilla 1931488, re-enable CHIPS — https://bugzilla.mozilla.org/show_bug.cgi?id=1931488
17. Mozilla SUMO, Enhanced Tracking Protection — https://support.mozilla.org/kb/enhanced-tracking-protection-firefox-desktop
18. Bugzilla 1907390, Bounce Tracking Protection in ETP Strict — https://bugzilla.mozilla.org/show_bug.cgi?id=1907390
19. Firefox Source Docs, anti-tracking ETP matrix — https://firefox-source-docs.mozilla.org/toolkit/components/antitracking/anti-tracking/etp-matrix/
20. MDN, Redirect Tracking Protection — https://developer.mozilla.org/docs/Mozilla/Firefox/Privacy/Redirect_Tracking_Protection
21. Mozilla Blog, 10 Nov 2025 — https://blog.mozilla.org/en/firefox/fingerprinting-protections/
22. Mozilla SUMO, Resist Fingerprinting — https://support.mozilla.org/kb/resist-fingerprinting
23. MDN, Cross-site leaks — https://developer.mozilla.org/docs/Web/Security/Attacks/XS-Leaks
24. XS-Leaks Wiki, Partitioned HTTP cache — https://xsleaks.dev/docs/defenses/secure-defaults/partitioned-cache/
25. XS-Leaks Wiki, COOP — https://xsleaks.dev/docs/defenses/opt-in/coop/
26. MDN, Privacy and the :visited selector — https://developer.mozilla.org/docs/Web/CSS/Privacy_and_the_:visited_selector
27. Bugzilla 1398414, partitioning for :visited — https://bugzilla.mozilla.org/show_bug.cgi?id=1398414
28. Bugzilla 1749129, CPU-cache side channel — https://bugzilla.mozilla.org/show_bug.cgi?id=1749129
29. Mozilla Security Blog, 12 Jul 2021, Fetch Metadata — https://blog.mozilla.org/security/2021/07/12/firefox-90-supports-fetch-metadata-request-headers/
30. Mozilla Hacks, Jul 2020, shared memory — https://hacks.mozilla.org/2020/07/safely-reviving-shared-memory/
31. Bugzilla 1746302, XS-Leak browser test results — https://bugzilla.mozilla.org/show_bug.cgi?id=1746302
32. Can I Use, FedCM — https://caniuse.com/wf-fedcm
33. Bugzilla 1803629, FedCM initial release — https://bugzilla.mozilla.org/show_bug.cgi?id=1803629
34. MDN, Storage Access API — https://developer.mozilla.org/docs/Web/API/Storage_Access_API
35. Can I Use, Sec-Fetch-Storage-Access — https://caniuse.com/mdn-http_headers_sec-fetch-storage-access
36. Bugzilla 1968715, Storage Access Headers — https://bugzilla.mozilla.org/show_bug.cgi?id=1968715
37. Mozilla SUMO, Global Privacy Control — https://support.mozilla.org/kb/global-privacy-control
38. EDPB, Guidelines 2/2023 v2.0 (7 Oct 2024) — https://edpb.europa.eu/

*Caveats from research: Mozilla pages disagree in places (flagged inline); bounce-tracking in Standard mode is uncertain; WebRTC IP exposure not re-verified; nothing tested in a live Firefox.*
