# Chapter 1: Safari (WebKit)

## 1. Engine, releases and reach

Safari runs on WebKit. Safari 27.0 was released on 14 September 2026 [1], followed by 27.2 on 26 October [2] and 27.3 on 14 December [3]. Version 27.3 covers iOS, iPadOS, visionOS and macOS 27.3, plus macOS 26 and Sequoia [3]. Since iOS, iPadOS and macOS 26.1, Apple can also ship WebKit fixes between full updates as Background Security Improvements [4].

**"All iOS browsers use WebKit" is now only a default.** Apple permits other engines, by entitlement, in two regions:

- **EU:** iOS 17.4+ and iPadOS 18+ [5]
- **Japan:** iOS 26.2+ [6]

Elsewhere, treat Chrome or Firefox on an iPhone as WebKit. Do not assume they share every Safari-app feature, such as Private Browsing or Private Relay.

## 2. Identification surface

| Signal | Safari behaviour |
|---|---|
| User-Agent | iOS/iPadOS 26 report a frozen, pre-26 OS version [7]. macOS stays at `10_15_7`, but `Version/` still shows the real Safari version [8]. |
| Fonts | Only web fonts and OS-bundled fonts are exposed, so user-installed fonts add no entropy [9]. |
| Battery, Network Information, Web Bluetooth | Not implemented [9]. |
| Motion/orientation | Requires permission [9]. |
| Canvas, WebGL, Web Audio | Readback is noised in Private Browsing since 17.0; 17.5 extended this to workers and AudioWorklet [10]. |
| Screen/window size | Private Browsing returns fixed values tied to the viewport [10]. |
| `hardwareConcurrency` | Randomised between 4 and 8 for known fingerprinting scripts [3]. |

**Protection has three levels:**

1. **Always on:** font limits, omitted APIs and the frozen UA.
2. **Known fingerprinting scripts (Safari 26.0+):** these scripts lose reliable access to screen size, hardware concurrency, speech voices, Apple Pay capability, audio readback and 2D canvas. They also cannot set long-lived script-written storage, or read query parameters and `document.referrer` [11].
3. **Private Browsing:** full noise and fixed values. Users can extend this to all browsing in Settings [10].

Some press coverage said iOS 26 turned on full protection for everyone. Apple's release note is narrower: it covers "known tracking scripts" [7]. An unlisted first-party script in a normal window may therefore still read unnoised values.

**Compared with other browsers:** Safari relies on omission, uniformity and noise. Apple's small hardware range also makes devices look alike. Language, time zone and viewport remain readable.

## 3. Cookies and storage

- **SameSite default:** Safari does *not* treat unlabelled cookies as `Lax`, through 27.3 [12]. iOS 18.0 briefly did so, and 18.0.1 reverted it [13]. Always set `SameSite` explicitly.
- **Third-party cookies:** blocked by default since Safari 13.1 and iOS/iPadOS 13.4 [14].
- **Partitioned cookies (CHIPS):** shipped in 18.4, removed in 18.5 and restored in 26.2. They are opt-in through `Partitioned; SameSite=None; Secure` [15].
- **Partitioned storage:** third-party LocalStorage, IndexedDB, service workers and HTTP cache are separated by first-party site [9]. SessionStorage followed in 16.1 and blob URLs in 17.2 [10].

A partitioned identifier can recognise a visitor within one site, but cannot link visits across sites.

## 4. Intelligent Tracking Prevention (ITP)

**Classification.** On-device logic flags domains that appear across many sites as subresources, iframes or redirects. The label spreads to domains that redirect into flagged ones [9].

**Data deletion.** A classified domain loses its website data after 30 days of browser use without first-party interaction or a Storage Access grant [9].

**Lifetime caps**

| Case | Cap |
|---|---|
| Script-written cookies and storage | 7 days of Safari use without interaction [14] |
| Script-written cookies after click-ID link decoration | 24 hours [9] |
| HTTP cookies from CNAME- or IP-cloaked third parties | 7 days [9] |

Ordinary `Set-Cookie` cookies from a genuine first-party server are not covered by these caps. Two recent fixes corrected over-blocking: 27.2 stopped capping cookies from a top-level navigation on CNAME-hosted sites [2]; 27.3 stopped the IP-cloaking defence from capping `google.com` subdomains [3].

**Bounce tracking.** WebKit can rewrite a redirect tracker's cookies to `SameSite=Strict`, so they are not sent on cross-site navigations. When announced in 2020, the threshold was 10 unique redirect targets and the enforcement list was empty [16]. Current values may differ.

**Query-parameter stripping.** Private Browsing (17.0+) removes known tracking parameters on cross-site navigation, while campaign parameters survive [10]. Do not assume click IDs are stripped in every normal window.

**Referrers.** Cross-site referrers are reduced to the origin [9].

**Storage Access API.** Introduced in Safari 11.1 [17], this is the supported route to unpartitioned third-party cookies. It requires a user gesture in the iframe, first-party interaction with the embedded site in the last 30 days, and a prompt unless the user already allowed that pairing [18]. Safari 26.2 tightened it: cross-origin navigation no longer preserves access, and insecure contexts are refused [15].

## 5. XS-Leaks and login detection

An XS-Leak infers cross-origin state from a side effect rather than by reading data. Login detection is the classic case, and usually depends on the browser attaching the target's cookies.

| Channel | Safari posture | What closes it |
|---|---|---|
| Subresource load/error differences | **Largely closed cross-site** | Third-party cookie blocking; WebKit says this disables login fingerprinting [14] |
| Framed-page state (frame counts, load events) | **Largely closed for cookie-based state** | Cookie blocking, plus `frame-ancestors` |
| Shared HTTP cache probing | **Mostly closed** | Cache keyed by top-frame site and URL [19] |
| Popup/window references (frame count, history length) | **Open unless the target opts out** | COOP, supported since 15.2 [20] |
| Navigation and download side effects | **Partly open** | Server-side isolation policy [21] |
| Network timing, connection-pool contention | **Residual** | Not solved by cache partitioning [19]; use uniform responses |

*The posture column is this chapter's inference from documented features, not Apple's own rating.*

Three points matter to defenders:

1. **Top-level navigation is the main gap.** Third-party blocking does not apply when the target opens as its own page. `Lax` does not cover window-based frame counting, and COOP does not cover iframes [22]. Sites need both.
2. **Fetch Metadata works.** Safari has sent `Sec-Fetch-Site` since 16.4 [23], so servers can reject unexpected cross-site requests before running logged-in logic.
3. **Exceptions reopen paths.** Same-site subdomains and Storage Access grants sit outside the cross-site cookie block.

**Obsolete on current Safari:** silent login probes using third-party images or scripts (since 13.1), and cross-site cache probing in its simple form.

## 6. Federated login

**FedCM is not supported** in any Safari version through 27.3 or in the 27.4 Technology Preview [24]. In 2022 an Apple engineer called WebKit "generally supportive" [25], but that is not a shipping commitment.

Where FedCM does exist, the W3C draft requires user permission before a site learns who the visitor is, and recommends a random delay before errors so timing does not reveal whether an account exists [26].

On Safari, a site can learn a visitor's account through a redirect or popup OAuth/OIDC sign-in the user starts; an embedded provider using the Storage Access API; or passkeys / the Digital Credentials API (26.0+) for identity documents [11]. Each needs a visible user action. There is no supported silent route.

## 7. What a site can legitimately learn

**Without asking the user:** IP address (hence an *approximate* network owner via ASN, WHOIS or reverse DNS); Safari version, broad platform, language, time zone, viewport; origin-only referrer, campaign parameters, on-site behaviour. "Technically available" does not mean "exempt from privacy law."

**iCloud Private Relay** replaces the IP in Safari with a shared one, by default mapped to a city-level region. Apple publishes the egress ranges, and organisations can block Relay on their own networks [27]. For organisation lookup: a Relay address means **unknown organisation**, never "Apple" or the relay operator; home, mobile and VPN addresses also need "unknown"; a match describes the *network*, not the person or their employer.

**With consent:** organisation name or work email typed by the visitor; verified domain through organisational SSO; precise location, camera or microphone, each behind its own prompt. For a consenting-visitor project, asking or using SSO is more accurate than inference.

## 8. Summary and defender's checklist

Safari closes most cookie-dependent cross-site tracking by default and shortens what remains. Its main residual exposures are first-party fingerprinting by unlisted scripts, IP address without Relay, and window-based leaks against sites that have not set COOP. It lacks a `Lax` cookie default and FedCM.

**Site owners**
- [ ] Set `SameSite=Lax` or `Strict`, `Secure` and `HttpOnly` on session cookies.
- [ ] Send `Cross-Origin-Opener-Policy: same-origin` (or `same-origin-allow-popups` for OAuth popups).
- [ ] Send CSP `frame-ancestors` and `X-Frame-Options`.
- [ ] Enforce a Fetch Metadata policy, with a fallback when headers are absent.
- [ ] Make logged-in and logged-out responses alike on cross-site-reachable URLs.
- [ ] Set durable first-party state from the server, not from script.

**Visitor-identification projects**
- [ ] Obtain consent before enrichment, store only organisation-level results.
- [ ] Label Relay, VPN and consumer networks "unknown"; show confidence.
- [ ] Do not fingerprint, probe logins or work around ITP.

## References

1. Apple, Safari 27.0 Release Notes — https://developer.apple.com/documentation/safari-release-notes/safari-27-release-notes
2. Apple, Safari 27.2 Release Notes — https://developer.apple.com/documentation/safari-release-notes/safari-27_2-release-notes
3. Apple, Safari 27.3 Release Notes — https://developer.apple.com/documentation/safari-release-notes/safari-27_3-release-notes
4. Apple, About Background Security Improvements — https://support.apple.com/102657
5. Apple, Alternative browser engines in the EU — https://developer.apple.com/support/alternative-browser-engines/
6. Apple, Alternative browser engines in Japan — https://developer.apple.com/support/alternative-browser-engines-jp
7. Apple, Safari 26.0 Release Notes — https://developer.apple.com/documentation/safari-release-notes/safari-26-release-notes
8. N. Leenheer, UA string of Safari on iOS 26 / macOS 26 (secondary) — https://nielsleenheer.com/articles/2025/the-user-agent-string-of-safari-on-ios-26-and-macos-26/
9. WebKit, Tracking Prevention in WebKit — https://webkit.org/tracking-prevention/
10. WebKit, Private Browsing 2.0 — https://webkit.org/blog/
11. WebKit, Features in Safari 26.0 — https://webkit.org/blog/
12. MDN/caniuse, SameSite Lax default — https://caniuse.com/mdn-http_headers_set-cookie_samesite_lax_default
13. WebKit Bugzilla 279153 — https://bugs.webkit.org/show_bug.cgi?id=279153
14. WebKit, Full Third-Party Cookie Blocking and More — https://webkit.org/blog/10218/
15. WebKit, Features for Safari 26.2 — https://webkit.org/blog/
16. WebKit, CNAME Cloaking and Bounce Tracking Defense — https://webkit.org/blog/11338/
17. WebKit, Introducing Storage Access API (2018) — https://webkit.org/blog/8124/
18. WebKit, Updates to the Storage Access API (2021) — https://webkit.org/blog/11545/
19. XS-Leaks Wiki, Partitioned HTTP Cache — https://xsleaks.dev/docs/defenses/secure-defaults/partitioned-cache/
20. MDN, Cross-Origin-Opener-Policy — https://developer.mozilla.org/docs/Web/HTTP/Reference/Headers/Cross-Origin-Opener-Policy
21. XS-Leaks Wiki / MDN, Navigations & XS-Leaks — https://xsleaks.dev/docs/attacks/navigations/
22. XS-Leaks Wiki, Frame Counting — https://xsleaks.dev/docs/attacks/frame-counting/
23. caniuse, Sec-Fetch-Site — https://caniuse.com/mdn-http_headers_sec-fetch-site
24. caniuse, FedCM — https://caniuse.com/wf-fedcm
25. webkit-dev, Position on FedCM (2022) — https://lists.webkit.org/pipermail/webkit-dev/2022-March/032162.html
26. W3C, Federated Credential Management API — https://www.w3.org/TR/fedcm-1/
27. Apple, Prepare your network for iCloud Private Relay — https://developer.apple.com/icloud/prepare-your-network-for-icloud-private-relay/

*Caveats from research: pages often read as tool summaries — verify exact wording before quoting; the macOS UA-freeze detail rests on a secondary source; bounce-tracking threshold is from 2020; nothing was tested on a real Safari.*
