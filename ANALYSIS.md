# How Snitcher Radar works (static analysis of their public script)

Source: the install snippet plus `https://cdn.snitcher.com/releases/latest/radar.min.js` (about 91 KB, minified). Analysis was static (reading and searching the code); the script was not executed against a real site. Counts below are string matches, so treat them as pointers, not proof of behaviour.

## 1. Loader (the pasted snippet)
- Creates `window.Snitcher` as a command queue: calls made before the library loads (`track`, `page`, `identify`, `company`, `group`, `giveCookieConsent`, `denyCookieConsent`...) are stored and replayed.
- Injects an async `<script id="__radar__">` for `cdn.snitcher.com/releases/latest/radar.min.js`, passing config (`apiEndpoint`, `cdn`, `namespace`, `profileId`) in a `data-settings` attribute.
- `latest` means Snitcher can change what runs on a page without the site owner redeploying.

## 2. What the library collects
| Area | Evidence in the script |
|---|---|
| Events sent to | `radar.snitcher.com`, path `/tracker/event`, delivered with `sendBeacon` (9 matches) with retries and a circuit breaker |
| Identity | `device_id`, anonymous ID, `user_properties`; `identify`/`alias`/`group` link visits to known users |
| Storage | cookies (24 refs), `localStorage` (16), `sessionStorage` (31), IndexedDB (2); probes the top-level domain to set a cookie across subdomains (`__sn_tld_probe`) |
| Fingerprint | canvas `toDataURL` hash, WebGL vendor/renderer (`WEBGL_debug_renderer_info`), `OfflineAudioContext`, `navigator.plugins`, `deviceMemory`, `hardwareConcurrency`, languages, screen size, timezone offset |
| Behaviour | click, form start/update/submit/abandon events, pageviews, `recording_start` (session recording support) |
| Not found | `geolocation`, WebRTC / `RTCPeerConnection`, `getBattery` (0 matches) |

Location is not collected in the browser. The company and city come from the server matching the visitor IP, as in this demo.

## 2b. Algorithms read from the code (SDK version 1.22.23)

Tools: REA `analyze_javascript_application` parsed the file (24,038 AST nodes, no parse failures) but its semantic coverage was partial on minified code and it resolved no network requests; the details below come from reading the code at the relevant spots.

- **Fingerprint:** a 240x60 canvas drawing -> `toDataURL` -> SHA-256 via `crypto.subtle`; WebGL unmasked vendor/renderer; font list; audio; media device counts.
- **Stable hashing:** objects are serialised with sorted keys before hashing, so key order cannot change the hash.
- **Device ID:** `device_id`, cookie lifetime 1 year (`31536e6` ms), migrated between storage types.
- **Sessions:** expire after 30 minutes of inactivity (`18e5` ms).
- **Delivery:** priority queue (max 200), batches of 25 or every 5 s, `sendBeacon` with a `fetch keepalive` fallback, `credentials: "omit"`.
- **Bot signals:** `navigator.webdriver`, user-agent vs platform mismatch.
- **Company reveal:** a client call to `{apiEndpoint}/bp/{profileId}/organisation`; the matching itself is on their servers.

This project now implements the device ID, 30-minute sessions, canvas/GPU fingerprint, `webdriver` flag, reverse DNS and a keyword-based company/ISP/cloud classifier.

## 3. Consent handling
- Built-in `giveCookieConsent` / `denyCookieConsent`, plus listeners for Cookiebot, OneTrust and CookieYes. Events such as `consent_denied` suggest it holds back or drops data without consent.
- This site loads Snitcher only after the visitor clicks Allow, then calls `giveCookieConsent`.

## 4. How company identification works (server side, not visible in the script)
IP address seen by `radar.snitcher.com` -> IP-to-company database (WHOIS/RDAP, ASN, reverse DNS, confirmed matches) -> firmographic enrichment -> account list in their dashboard/CRM. Residential, mobile, VPN and cloud IPs usually resolve to an ISP or nothing, so the person stays anonymous unless `identify` is called with an email or user ID.

## 5. Compared with this project
| | This demo | Snitcher Radar |
|---|---|---|
| IP and org lookup | ipinfo.io | proprietary IP-to-company data |
| Fingerprint | canvas, WebGL, screen, hardware | canvas, WebGL, audio, fonts, hardware |
| Cookies / IDs | device ID in localStorage (per site) | first-party cookies and device ID across subdomains |
| Behaviour | pageviews only | clicks, forms, optional recordings |
| Precise location | opt-in browser Geolocation | not collected |

## Limits and ethics
IP addresses and fingerprints are personal data under GDPR. Collect only after consent, honour refusals, and delete test data afterwards.
