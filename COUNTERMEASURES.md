# Defending against this (and against Snitcher-style trackers)

Companion to `ANALYSIS.md`. Each row: the technique this project implements, and what actually stops it.

| Technique | Why it works | What defeats it | What doesn't |
|---|---|---|---|
| IP → company/ISP | Office networks often own or lease an identifiable block | VPN, Tor, mobile data, CGNAT; small/home offices are already unidentifiable | Clearing cookies (IP is server-side) |
| Reverse DNS | PTR record sometimes names the org | Same as above | — |
| Canvas/WebGL fingerprint | Rendering differs by GPU/driver/font set, stable across visits | Firefox `privacy.resistFingerprinting=true`; Brave's fingerprint randomization; Tor Browser; `Permissions-Policy` can't block this (it's not a permission-gated API) | Incognito/private mode alone — canvas output is unchanged |
| Device ID (localStorage/cookie) | Survives until cleared | Clear site data, private window, "block third-party cookies" (stops cross-site ID, not first-party) | — |
| Return-visitor linking via fingerprint fallback | Same hardware + browser hashes the same even after clearing storage | Changing browser, a different profile, or the fingerprint defenses above | Just clearing storage |
| Precise GPS location | Only runs if the visitor clicks Allow | Deny/ignore the permission prompt; OS-level "approximate location"; mock location (Android developer options) | — |
| Bot/automation flag | `navigator.webdriver` is set by Selenium/Playwright by default | Real browser, or launch flags that unset it | — |
| Work-email → company linking | Visitor volunteers it | Don't type a work email on a tracked site; use a personal address | — |

## Detecting that you're being fingerprinted (build this as a browser check)
A page can flag likely fingerprinting *on itself* by watching for the same call pattern this project uses:
`HTMLCanvasElement.prototype.toDataURL` / `getImageData` called on a canvas that was never appended to the page and has no visible rect — a strong tell, since a real drawing a user asked for is normally rendered. A short demo script that wraps these methods and logs callers' stack traces makes a good "spot the tracker" artifact for your report.

## Legal baseline (cite this, don't just rely on consent banners)
- IP addresses, device IDs, and fingerprints are personal data under GDPR (Art. 4(1)) and India's DPDP Act, not just "cookies."
- Consent must be specific and freely given — a banner with no real Decline, or one that keeps tracking after Decline, doesn't satisfy this. (Our banner's Decline path is tested in `test.js`.)
- Logging visitor data without disclosing *what* is collected (as the old Snitcher-only setup did) is the dark pattern to call out explicitly in a report.

## The one line nothing in this project crosses
Everything above is a *technical* defense against a *technical* capability. There's a separate, non-technical floor underneath all of it: no tool here, or Snitcher's, can map a home/mobile IP to a named person without a subpoena to the ISP. That's not a gap waiting for better OSINT — it's a legal boundary, explained in full in `OSINT-RESEARCH.md` §4b. Keep that distinction explicit in your report: it's the difference between "this project demonstrates clever, legal data assembly" and "this project would expose people," and it's why company-level identification is where legitimate tools stop.
