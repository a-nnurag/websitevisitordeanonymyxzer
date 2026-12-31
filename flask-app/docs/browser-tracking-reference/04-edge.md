# Chapter 4: Microsoft Edge (Chromium-based)

*Edge is Chromium-based, so engine behaviour is mostly inherited — see Chapter 2 (Chrome). This chapter covers what differs: Tracking Prevention, Microsoft identity integration, and enterprise policy.*

## 1. Relationship to Chromium, cadence and reach

Edge moved to Chromium with version 79 (15 Jan 2020) [1].

- **Cadence:** since Edge 152 (27 Aug 2026), Stable ships a major version every two weeks; Extended Stable (managed) stays on eight weeks [2][3]. Newest Stable confirmed: 159 (10 Dec 2026) [4].
- **Default status:** a fresh Windows 11 install uses Edge as default [5].
- **Share:** ~14.64% desktop (Sep 2026) [6]; ~5.02% all platforms (Nov 2026) [7].

Managed fleets may be on Extended Stable, so expect several supported versions at once.

## 2. Fingerprinting surface

**Inherited (see Chapter 2):** canvas, WebGL, audio, fonts, screen, timezone, language, network-level signals.

**Edge-specific:** brand is `Microsoft Edge` in UA-CH; UA string uses `Edg` (desktop), `EdgA` (Android), `EdgiOS` (iOS) [8]. Brand, mobile and platform hints sent by default over HTTPS; architecture, full version and platform version must be requested; Windows 11 is distinguishable only via platform version (UA string still says Windows NT 10.0) [8]. Microsoft can override the UA per site, so the brand is not fully reliable [8]. None of these name an organisation; "Edge on Windows" is weak evidence of a corporate device because Edge is also the consumer default. [analysis]

## 3. Tracking Prevention

Edge matches third-party hosts against Disconnect's open-source lists, then either denies storage access or blocks the resource before the network [9]. Matching is on-device [10].

| Category | Basic | Balanced (default) | Strict |
|---|---|---|---|
| Advertising | – | Storage | Full block |
| Analytics | – | – | Full block |
| Content | – | Storage | Storage |
| Social / Other | – | Storage | Full block |
| Cryptomining | Full block | Full block | Full block |
| Fingerprinting | Full block | Full block | Full block |

*Source [9]. "Full block" = storage and resource loads.*

Limits: a tracker is blocked under **Fingerprinting** only if it *also* appears on another list — hosts on the fingerprinting list alone are not blocked [9]; **Balanced leaves Analytics alone** [9]; requests between same-organisation domains are exempt [9]; Balanced relaxes enforcement for engaged sites (engagement ≥ 4.1), Strict does not [9]; the system is list-based and third-party-aimed, so unlisted or first-party fingerprinting can escape it [analysis]; InPrivate keeps the normal level unless the user chooses always-Strict, and blocks third-party cookies by default there [11].

**vs Chrome:** Edge's distinguishing feature is a categorised blocklist on by default — *not* a blanket third-party-cookie ban; with no policy set, Edge allows third-party cookies in normal windows subject to user settings [11]. Enterprise `TrackingPrevention` policy can fix the level (not applied to Microsoft-account profiles) [12].

> **Dated:** Microsoft's March 2024 plan to block third-party cookies and ship an Ad Selection API expired (origin trial ended 30 Nov 2025) [13][14]; Google retired Topics/Protected Audience/Related Website Sets on 17 Oct 2025, keeping CHIPS and FedCM [15]. No Edge-specific Topics-removal notice found.

## 4. Microsoft-specific signals

**SmartScreen** checks a local list first; for other pages it sends Microsoft the URL, site info, a device identifier and general location [10]. This goes to **Microsoft, not the visited site** — but keep secrets/personal data out of URLs.

**Profiles**

| Context | Behaviour |
|---|---|
| Entra-joined / hybrid-joined device | Edge signs in with the work account automatically [16] |
| Domain-joined only | No auto sign-in unless policy enables it [16] |
| Windows default is a Microsoft account | Edge signs in with that personal account [16] |
| Edge for Business | Work/personal windows keep separate caches and storage [17] |

**Where organisational identity can surface:** (1) **Entra SSO** — Edge can use the device Primary Refresh Token; Windows releases the resulting credential only for Microsoft identity-provider sign-in pages, TPM-protected, not in InPrivate [18]. An ordinary website does **not** receive it; the site learns the org only when the visitor signs in to an app the user/tenant authorised. (2) **Integrated Windows Authentication** — Edge answers only servers it judges intranet or those in `AuthServerAllowlist`, ignoring internet servers [19], off by default in InPrivate/Guest [20]. **The boundary:** both depend on organisation configuration; a public website should not try to trigger either to identify visitors. For admins, broad allowlist wildcards are the main risk. [analysis]

## 5. Cross-site leaks and login detection

Edge inherits Chromium's defences: **Fetch Metadata** since Edge 79 [21]; **COOP** since Edge 83 [23]; **storage partitioning** on by default (enterprise opt-out stopped working after Edge 145) [24]. Historically mitigated: `:visited` history via styling partitioned in Edge 136 (1 May 2025) [25]; some cache-timing leaks (136) [25]; private-browsing detection via storage quota (136 reports an artificial quota) [25]; cross-site blob URL access partitioned (136/137) [25][26]. Edge-specific: Tracking Prevention may remove listed third parties' storage, but it is not a cross-site-leak defence — services must still protect their own endpoints. [analysis]

## 6. Federated login

**FedCM** inherited, core API since Edge 108 [27]; browser-mediated account selection, no third-party cookies/redirects [28]; spec treats silently learning a visit as unacceptable and notes a residual timing-correlation risk if site and IdP collude [29] (still a W3C working draft). **Microsoft identity:** no documentation found of Entra ID / Microsoft accounts acting as a FedCM provider; Microsoft's SPA guidance is the authorization-code flow with PKCE [30]. After sign-in, the ID token `tid` claim identifies the tenant (personal Microsoft accounts share one fixed value) [31]. For this project: use `tid` as the organisation key mapped to a registered customer; do **not** infer org from `email` (Microsoft warns it can change/be incorrect) [31]; avoid storing `oid`/`sub`/names unless separately needed.

## 7. What a site can legitimately learn

*Analysis; whether consent is legally required depends on jurisdiction.*

| Situation | Available | Organisation confidence |
|---|---|---|
| Ordinary request | IP, brand, platform, language | Low–medium: IP ownership may show a company, ISP, VPN or cloud |
| With analytics consent | First-party session data, requested client hints | Unchanged: more browser detail does not name an employer |
| Visitor states organisation | Self-declared name | Medium |
| Visitor signs in with work account | Verified tenant ID (`tid`) | High |
| Managed intranet site | Integrated auth under company policy | High, internal use only |

A site cannot directly read the Edge profile's account, device join status, or sign-in token.

## 8. Summary and defender's checklist

Edge shares Chrome's engine but adds default blocklist protection and deep Microsoft identity integration. That integration does **not** expose the employer to arbitrary sites. Reliable organisation identification comes from an explicit work sign-in, not fingerprinting.

**Site/service owners**
- [ ] Reject unexpected cross-site requests via Fetch Metadata; set `Vary` correctly.
- [ ] COOP, CORP, framing restrictions, `SameSite` cookies on authenticated pages.
- [ ] Uniform responses whether or not a visitor is signed in; no tokens/personal data in URLs.

**Edge administrators**
- [ ] Tracking Prevention Balanced or Strict.
- [ ] Narrow `AuthServerAllowlist`; ambient auth off in InPrivate.
- [ ] Separate work/personal profiles; review app consent in Entra; patch promptly.

**This project**
- [ ] Consent first; store the organisation, not the person.
- [ ] IP-based results = estimates with confidence; offer work sign-in as an explicit choice.
- [ ] Do not probe other sites for login state; test in Balanced, Strict and InPrivate.

## References

1. Microsoft, Upgrading to the new Edge (15 Jan 2020) — https://blogs.windows.com/msedgedev/2020/01/15/upgrading-new-microsoft-edge-79-chromium/
2. Microsoft, New Edge release cycle (11 Jun 2026) — https://blogs.windows.com/msedgedev/2026/06/11/
3. Microsoft, Edge release schedule — https://learn.microsoft.com/deployedge/microsoft-edge-release-schedule
4. Microsoft, Stable channel release notes — https://learn.microsoft.com/deployedge/microsoft-edge-relnote-stable-channel
5. Windows Central (secondary) — https://www.windowscentral.com/how-set-default-web-browser-windows-11
6. StatCounter desktop (Sep 2026) — https://gs.statcounter.com/browser-market-share/desktop/worldwide/
7. StatCounter all platforms (Nov 2026) — https://gs.statcounter.com/browser-market-share/worldwide
8. Microsoft, User-agent guidance — https://learn.microsoft.com/microsoft-edge/web-platform/user-agent-guidance
9. Microsoft, Tracking prevention — https://learn.microsoft.com/microsoft-edge/web-platform/tracking-prevention
10. Microsoft, Edge privacy whitepaper — https://learn.microsoft.com/microsoft-edge/privacy-whitepaper
11. Microsoft, BlockThirdPartyCookies policy — https://learn.microsoft.com/DeployEdge/microsoft-edge-policies/blockthirdpartycookies
12. Microsoft, TrackingPrevention policy — https://learn.microsoft.com/deployEdge/microsoft-edge-policies/trackingprevention
13. Microsoft, New privacy-preserving ads API (5 Mar 2024) — https://blogs.windows.com/msedgedev/2024/03/05/
14. Microsoft, Edge 143 web platform notes — https://learn.microsoft.com/microsoft-edge/web-platform/release-notes/143
15. Google, Update on Privacy Sandbox (17 Oct 2025) — https://privacysandbox.google.com/blog/update-on-plans-for-privacy-sandbox-technologies
16. Microsoft, Edge identity support — https://learn.microsoft.com/deployedge/microsoft-edge-security-identity
17. Microsoft, Edge for Business — https://learn.microsoft.com/deployedge/microsoft-edge-for-business
18. Microsoft, Primary Refresh Token — https://learn.microsoft.com/entra/identity/devices/concept-primary-refresh-token
19. Microsoft, AuthServerAllowlist policy — https://learn.microsoft.com/deployedge/microsoft-edge-policies/authserverallowlist
20. Microsoft, AmbientAuthenticationInPrivateModesEnabled policy — https://learn.microsoft.com/deployEdge/microsoft-edge-policies/ambientauthenticationinprivatemodesenabled
21. caniuse, Sec-Fetch-Site — https://caniuse.com/mdn-http_headers_sec-fetch-site
22. W3C, Fetch Metadata Request Headers — https://www.w3.org/TR/fetch-metadata/
23. caniuse, Cross-Origin-Opener-Policy — https://caniuse.com/mdn-http_headers_cross-origin-opener-policy
24. Microsoft, DefaultThirdPartyStoragePartitioningSetting policy — https://learn.microsoft.com/deployedge/microsoft-edge-policies/DefaultThirdPartyStoragePartitioningSetting
25. Microsoft, Edge 136 web platform notes — https://learn.microsoft.com/microsoft-edge/web-platform/release-notes/136
26. Microsoft, Edge 137 web platform notes — https://learn.microsoft.com/microsoft-edge/web-platform/release-notes/137
27. caniuse, IdentityCredential — https://caniuse.com/mdn-api_identitycredential
28. MDN, FedCM API — https://developer.mozilla.org/docs/Web/API/FedCM_API
29. W3C, Federated Credential Management API — https://www.w3.org/TR/fedcm-1/
30. Microsoft, Handling third-party cookie blocking (SPAs) — https://learn.microsoft.com/entra/identity-platform/reference-third-party-cookies-spas
31. Microsoft, ID token claims reference — https://learn.microsoft.com/azure/active-directory/develop/id-token-claims-reference

*Caveats from research: Chrome defaults cited here should be checked against Chapter 2; no Microsoft FedCM-provider docs found; statements marked [analysis] are inference.*
