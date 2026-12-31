# Chapter 2: Google Chrome (Blink/Chromium)

*Verified 31 December 2026. Stable at time of writing: Chrome 159.*

## 1. Engine, cadence and reach

Chrome renders with **Blink** (forked from WebKit at Chromium 28) and runs JavaScript in V8. Edge, Opera, Brave, Vivaldi, Arc and Android WebView also use Blink [2]. They share its API surface, but each vendor can change defaults, so test them separately.

Chrome moved from a four-week to a **two-week** milestone cycle with Chrome 153 on 8 September 2026. Extended Stable stays at eight weeks [3]. Version-specific claims age quickly.

StatCounter worldwide, November 2026: Chrome 69.6%, Safari 16.24%, Edge 5.02%, Firefox 2.48%, Samsung Internet 2.01%, Opera 1.8% [4].

## 2. API surface and fingerprinting entropy

W3C guidance separates passive (headers, IP), active (code-observed characteristics) and cookie-like (stored state) fingerprinting, and says eliminating it entirely is unrealistic — the goal is mitigation [5].

| Surface | Position in Chrome |
|---|---|
| User-Agent string | Reduced: OS version and device model are fixed, only the major browser version is accurate [6] |
| UA-CH, low entropy | Brand + major version, mobile flag, platform sent by default [7] |
| UA-CH, high entropy | Full version, platform version, architecture, model, bitness need `Accept-CH` or a JS call; cross-origin gets none unless delegated [7] |
| `deviceMemory` | Rounded to a power of two and clamped, specifically to limit fingerprinting [8] |
| Fonts, codecs, display, timezone, language | Still contribute to a fingerprint [9] |
| Local network probing | Permission-gated from Chrome 142 [10]; WebSockets/WebTransport added in 147 [11] |

UA-CH turns passive collection into an *observable request*, but does not cap what a site may ask for.

**Privacy Budget is obsolete** — archived, never implemented in any browser [12]. IP Protection is "Discontinued" and Script Blocking "Not launched" [13]. Do not cite any of them as a Chrome defence.

## 3. Cookies and storage

**SameSite=Lax by default** since Chrome 80 (2020). A "Lax+POST" exception still sends an unlabelled cookie on a top-level cross-site POST for up to two minutes after it is set [14]. Setting `SameSite` explicitly avoids that.

**Third-party cookies: not deprecated.**

| Date | Event |
|---|---|
| Jan 2024 | Restriction test on 1% of users [15] |
| Jul 2024 | Phase-out replaced by a "user choice" plan [15] |
| 22 Apr 2025 | Standalone choice prompt dropped; existing settings kept [16] |
| 17 Oct 2025 | Most Privacy Sandbox APIs retired; cookie approach unchanged [17] |

Users can block third-party cookies in settings; Incognito blocks them by default [18]. A `SameSite=None; Secure` cookie still works cross-site for many Chrome users.

**Partitioning** applies regardless of the cookie setting: HTTP cache keyed by top-level site, frame site and URL (Chrome 86) [19]; separate cache key for cross-site top-level navigations (Chrome 136) [20]; network state (114) and storage (115) partitioned [21]; `:visited` links partitioned (136), closing classic history sniffing [22].

**CHIPS** (default since Chrome 114 [13]) lets an embedded service opt in to one cookie jar per top-level site via `Partitioned; Secure; SameSite=None`. It supports embedded sessions without a cross-site identifier.

## 4. Privacy Sandbox: mostly historical

Google's status page (17 Dec 2026) lists Topics, Protected Audience, Attribution Reporting and Related Website Sets as **"Deprecated and removed"** [13]. Removed APIs may linger as stubs that throw or return placeholder data [24] — a method name existing is not proof it works.

None of those APIs revealed a visitor's name, account or employer. **Still supported:** CHIPS, FedCM, Storage Access API, bounce-tracking mitigations, Private State Tokens, state partitioning, UA-CH and UA reduction [13].

## 5. XS-Leaks and login detection

Most login-state leaks need the target's cookies attached to an attacker-initiated request. Because Chrome **still allows third-party cookies**, services using `SameSite=None` sessions must defend themselves.

| Channel | Status in Chrome | What closes it |
|---|---|---|
| `:visited` history sniffing | **Closed by default**, 136 | Partitioned link history [22] |
| Cross-site cache probing | **Largely closed**, 86 & 136 | Partitioned cache (mitigates most, not all) [30] |
| Subresource load/error differences | Closed for Lax/Strict; **open for `SameSite=None`** | SameSite + Fetch Metadata [29] |
| Frame-based checks | **Site must opt in** | `frame-ancestors` [29] |
| Window-reference checks | **Site must opt in** | COOP other than `unsafe-none` [29] |
| Navigation / download / redirect side effects | **Partly open** | Combined isolation; Lax doesn't cover every window case [31] |
| Shared connection-pool limits | Reported open in 2022; current status unverified | Browser-side fix needed [32] |

Controls: **Fetch Metadata** (`Sec-Fetch-Site`/`-Mode` from Chrome 76, `-Dest` from 80) lets the server reject unexpected cross-site requests, ideally before auth checks so timing reveals nothing [33]. **COOP** isolates the browsing-context group [34]. **CORP** states who may load a resource [34]. **COEP** + COOP enable cross-origin isolation (a Spectre-class defence) but protect *your* document, not your endpoints [34]. MDN notes some leaks (e.g. the policy-based redirect leak) have no current defence [29] — treat as residual risk.

## 6. FedCM

Traditional federated login relies on iframes, redirects and third-party cookies. FedCM (Chrome 108 [13]) moves the exchange into a browser-mediated dialog [35]. It separates knowledge in stages [36]: the browser fetches the IdP config **without cookies and without revealing the requesting site**; fetches the account list **with IdP cookies but without the site's identity**; fetches client metadata **with the site ID but without cookies**; and only the final assertion, after the user's interaction with the browser dialog, joins user and site [37]. Every request carries `Sec-Fetch-Dest: webidentity`, which IdPs must check [36].

The Login Status API (Chrome 120) curbs silent timing probes: if the IdP is marked logged out, no account request is sent [38]. Limits: it is a W3C First Public Working Draft (Aug 2024) [37]; "passive mode" can show the dialog without a click [35]; after sign-in the IdP does know which site was used; a FedCM click is consent to *sign in*, not to analytics or enrichment.

## 7. What a site can legitimately learn

**From an ordinary request:** IP address, reduced UA, low-entropy hints, first-party activity. Registry (RDAP) data for an IP range can include a network name and registrant [39] — the appropriate basis for organisation-level inference, which identifies the *network holder* (often an ISP, VPN or cloud), so report confidence and allow "unknown."

**With an explicit user action:** a submitted work email, FedCM/OAuth sign-in, granted permissions, or storage access — keep only the organisation domain.

**Not legitimately available:** accounts on other sites, browsing history, or login state elsewhere. Any technique yielding these is a leak, not a feature.

## 8. Summary and defender's checklist

Chrome has closed several passive cross-site channels through partitioning, but has **not** removed third-party cookies or capped fingerprinting. Remaining protection depends on site config and user settings. Organisation-level identification needs none of the leak channels here.

**Site operators**
- [ ] `Secure; HttpOnly` session cookies with explicit `SameSite=Lax`/`Strict`.
- [ ] `SameSite=None` only where required; prefer `Partitioned` for embeds.
- [ ] Enforce a Fetch Metadata policy (log, then block); set `Vary` correctly.
- [ ] Send COOP, CORP, `frame-ancestors` on authenticated pages.
- [ ] Return uniform responses to unauthorised cross-site requests; `Cache-Control: no-store` on sensitive responses.
- [ ] Retest after milestones (now every two weeks).

**This project**
- [ ] Consent before enrichment; infer at organisation level with a confidence score.
- [ ] Request no high-entropy hints without a documented need.
- [ ] Do not probe third-party login state; expire/truncate IP addresses.

**Obsolete claims to avoid:** "Chrome removed third-party cookies" (false; plan dropped 2024–25); "Topics replaces cookies" (removed); "Privacy Budget limits fingerprinting" (never implemented); "`:visited` reveals history" (partitioned, 136); "shared cache reveals visited sites" (partitioned, 86/136).

## References

1. Chrome Releases, Stable update, 15 Dec 2026 — https://chromereleases.googleblog.com/
2. Chrome for Developers, What is Blink? — https://developer.chrome.com/docs/web-platform/blink
3. Chrome for Developers, Two-week release cycle, 3 Mar 2026 — https://developer.chrome.com/blog/chrome-two-week-release
4. StatCounter, Nov 2026 — https://gs.statcounter.com/browser-market-share/worldwide
5. W3C, Mitigating Browser Fingerprinting — https://www.w3.org/TR/fingerprinting-guidance/
6. MDN, User-Agent reduction — https://developer.mozilla.org/docs/Web/HTTP/Guides/user-agent_reduction
7. Chrome for Developers, User-Agent Client Hints — https://developer.chrome.com/docs/privacy-security/user-agent-client-hints
8. MDN, Navigator.deviceMemory — https://developer.mozilla.org/docs/Web/API/Navigator/deviceMemory
9. MDN, Fingerprinting — https://developer.mozilla.org/docs/Glossary/Fingerprinting
10. Chrome for Developers, Local Network Access — https://developer.chrome.com/blog/local-network-access
11. Chrome 147 release notes — https://developer.chrome.com/release-notes/147
12. Privacy Sandbox, Privacy Budget (archived) — https://privacysandbox.google.com/protections/privacy-budget
13. Privacy Sandbox, Feature status, 17 Dec 2026 — https://privacysandbox.google.com/overview/status
14. Chromium, SameSite Updates — https://www.chromium.org/updates/same-site/
15. H. Konishi, Privacy Sandbox History (secondary) — https://hidekazu-konishi.com/
16. Privacy Sandbox, Next steps, 22 Apr 2025 — https://privacysandbox.google.com/blog/privacy-sandbox-next-steps
17. Privacy Sandbox, Update on plans, 17 Oct 2025 — https://privacysandbox.google.com/blog/update-on-plans-for-privacy-sandbox-technologies
18. Chrome Help, Manage cookies — https://support.google.com/chrome/answer/95647
19. Chrome for Developers, Partitioning the cache — https://developer.chrome.com/blog/http-cache-partitioning
20. blink-dev, Partitioning cross-site top-level navigations — https://groups.google.com/a/chromium.org/g/blink-dev/
21. Chrome for Developers, Storage Partitioning — https://developer.chrome.com/docs/privacy-sandbox/storage-partitioning
22. Chrome for Developers, Making :visited more private — https://developer.chrome.com/blog/visited-links
24. MDN, Privacy Sandbox — https://developer.mozilla.org/docs/Web/Privacy/Privacy_Sandbox
29. MDN, Cross-site leaks — https://developer.mozilla.org/docs/Web/Security/Attacks/XS-Leaks
30. XS-Leaks Wiki, Partitioned HTTP Cache — https://xsleaks.dev/docs/defenses/secure-defaults/partitioned-cache/
31. XS-Leaks Wiki, Navigations — https://xsleaks.dev/docs/attacks/navigations/
32. Pool-Party: Exploiting Browser Resource Pools, arXiv:2112.06324 — https://arxiv.org/pdf/2112.06324
33. web.dev, Fetch Metadata — https://web.dev/articles/fetch-metadata
34. web.dev, Why you need cross-origin isolated — https://web.dev/articles/why-coop-coep
35. Chrome for Developers, FedCM overview — https://developer.chrome.com/docs/identity/fedcm/overview
36. Chrome for Developers, FedCM IdP guide — https://developer.chrome.com/docs/identity/fedcm/implement/identity-provider
37. W3C, Federated Credential Management API — https://www.w3.org/TR/fedcm-1/
38. Privacy Sandbox, FedCM updates in Chrome 120 — https://privacysandbox.google.com/blog/fedcm-chrome-120-updates
39. IETF RFC 9083, JSON Responses for RDAP — https://www.rfc-editor.org/rfc/rfc9083.html

*Caveat from research: as of Dec 2026 third-party cookies are still allowed in regular Chrome and the Privacy Sandbox ad APIs are removed — many secondary articles and older Google docs still say otherwise.*
