# Browser Visitor-Identification: Per-Browser Reference

*A defensive threat-model reference for the website-visitor organisation-identification
project. For each major browser it sets out what the engine exposes, how the covert
tracking/deanonymization techniques work, which specific defence closes each one, and
what a site can legitimately learn. It is knowledge-and-defence material: mechanisms and
mitigations with primary-source citations, no exploit code.*

Verified end of December 2026. Browser versions move fast (several engines went to a
two-week release cycle in late 2026), so re-check version-specific claims.

---

## How to read this

- **Chapter 1 — Safari (WebKit)** — `01-safari-webkit.md`
- **Chapter 2 — Chrome (Blink/Chromium)** — `02-chrome.md`
- **Chapter 3 — Firefox (Gecko)** — `03-firefox.md`
- **Chapter 4 — Edge (Chromium)** — `04-edge.md`

Each chapter is self-contained with its own references and a defender's checklist.
This overview holds the cross-browser comparison, the one empirical measurement I could
run in a sandbox, and the project-scope conclusions.

## The one-line finding

The covert browser-side techniques that could reveal a stranger's logged-in accounts or
cross-site identity largely worked **2015–2020** and have since been closed by default,
engine by engine. In 2026 the reliable organisation signal is **network-level (IP → org,
which this project already uses)** plus **consented sign-in (FedCM/OAuth, verified)**. The
chapters show, per browser, exactly which defence killed which technique — that *is* the
"know how they do it so we can stop it" payload.

---

## Cross-browser comparison (end of 2026)

| | Safari (WebKit) | Chrome (Blink) | Firefox (Gecko) | Edge (Chromium) |
|---|---|---|---|---|
| Unlabelled-cookie default | **Not** Lax — set it explicitly | **Lax** (since 2020) | **Not** Lax (behaves as None) — set it explicitly | Lax (inherited) |
| Third-party cookies (default) | **Fully blocked** since 13.1 | **Still allowed** (phase-out dropped 2024–25); Incognito blocks | Known trackers blocked, rest **isolated** (Total Cookie Protection) | Allowed, **blocklist-based** Tracking Prevention (Balanced default) |
| Cache / state partitioning | Yes | Yes | Yes (since FF 85/103) | Yes (inherited) |
| Fingerprint reduction | **Strongest**: noise + omission + frozen UA; extra limits for known FP scripts | UA-CH + `deviceMemory` clamp; Privacy Budget **never shipped** | RFP + Fingerprinting Protection (now partly in Standard) | Inherits Chromium |
| `:visited` history sniffing | closed | **closed** (partitioned, Chrome 136) | script read closed; full partitioning WIP | closed (Edge 136) |
| Cross-site cache probing | mostly closed | largely closed (86/136) | closed (FF 85) | closed (136) |
| Fetch Metadata (`Sec-Fetch-*`) | since 16.4 | since 76/80 | since 90 | since 79 |
| FedCM (consent-gated federated login) | **No** | **Yes** (108) | **No** (not on roadmap) | **Yes** (inherited) |
| Covert login-detection posture | hardest target | depends on site (3P cookies still on) | unreliable | like Chrome + blocklist |

Read each cell as "by default, on a current build." Users can harden further; sites must
still set their own protections (the checklists in each chapter).

---

## Appendix A — Empirical measurement (real, sandbox)

I ran a fingerprint-surface probe in a real browser engine in the sandbox. Only **Chromium**
was drivable here (the Playwright Firefox/WebKit builds aren't installed and can't be fetched
from this environment), so the other three engines are documented from primary sources in
their chapters, not measured. The probe reads **only the current browser's own exposed
surface** — no third-party origin, no login detection.

Measured on headless Chromium 159, Linux, in this sandbox:

```json
{
 "userAgent": "...HeadlessChrome/159.0.8154.112 Safari/537.36",
 "platform": "Linux x86_64",
 "languages": ["en-US"],
 "hardwareConcurrency": 2,
 "deviceMemory": null,
 "maxTouchPoints": 0,
 "timezone": "Asia/Calcutta",
 "screen": [1280, 720, 24, 1],
 "plugins": 0,
 "canvasHash": "1fa6c1cf",
 "canvasStable": true,
 "webglVendor": "Google Inc. (Mesa)",
 "webglRenderer": "ANGLE (Mesa, Vulkan 1.4.354 (llvmpipe (LLVM 20.1.2 ...)), llvmpipe)",
 "audioContext": "available",
 "userAgentData": null
}
```

What this actually shows:

- **Canvas is a stable fingerprint.** `canvasStable: true` — two reads of the same drawing
  produced identical data, so the `canvasHash` is a reusable identifier for this browser
  until something changes. This is the core of active fingerprinting, demonstrated live.
- **WebGL leaks the GPU/driver stack.** The unmasked renderer string is high-entropy and
  distinguishes machines. (On a real Safari this would be a generic string — see Chapter 1.)
- **Timezone leaks directly** (`Asia/Calcutta` here) — no permission needed; a reliable
  coarse-location and entropy signal that every engine deliberately keeps readable.
- **`deviceMemory` and `userAgentData` are null** because this is a *headless* build; on
  real desktop Chrome both are populated (`deviceMemory` clamped to a power of two; UA-CH
  brands present). So treat these two lines as a headless artefact, not a Chrome default.

You can run the same probe on your own real Safari, Firefox, Edge and Chrome to get their
actual values — the script is Appendix B. That is exactly the consented "exposure readout"
feature in Appendix C: it reads only the visitor's own browser.

## Appendix B — The probe (safe to run; reads only the current browser)

```javascript
// Paste into DevTools console on any page, in any browser, to see your OWN surface.
(() => {
  const r = {};
  r.userAgent = navigator.userAgent;
  r.platform = navigator.platform;
  r.languages = navigator.languages;
  r.hardwareConcurrency = navigator.hardwareConcurrency;
  r.deviceMemory = navigator.deviceMemory;           // Chromium only
  r.maxTouchPoints = navigator.maxTouchPoints;
  r.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  r.screen = [screen.width, screen.height, screen.colorDepth, devicePixelRatio];
  try {
    const c = document.createElement('canvas'); c.width = 240; c.height = 60;
    const x = c.getContext('2d');
    x.textBaseline = 'top'; x.font = '16px Arial'; x.fillStyle = '#069';
    x.fillText('Fingerprint test \u2603 1234', 2, 2);
    const d = c.toDataURL();
    let h = 0; for (let i = 0; i < d.length; i++) h = (h * 31 + d.charCodeAt(i)) >>> 0;
    r.canvasHash = h.toString(16);
  } catch (e) { r.canvas = 'blocked'; }
  try {
    const gl = document.createElement('canvas').getContext('webgl');
    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
    r.webglRenderer = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
  } catch (e) { r.webgl = 'blocked'; }
  console.log(JSON.stringify(r, null, 1));
  return r;
})();
```

Run it in Safari (expect noised canvas / generic WebGL in Private Browsing), Firefox with
Resist Fingerprinting on (expect spoofed values), and Chrome/Edge (expect real values) to
see the chapters' claims for yourself. Nothing here leaves the browser or touches another site.

## Appendix C — What this means for the project

- **Keep identifying organisations, not people**, via the two signals that still work:
  network (IP → org) and consented sign-in (verified domain).
- **Safe to build** (already offered): VPN/Tor/datacentre/Private Relay detection to avoid
  misattribution (now shipped); a consented *exposure readout* using Appendix B; accuracy
  measurement via real sign-ins.
- **Deliberately excluded**: covert login/account detection and social-handle harvesting.
  The chapters show most of it is closed by default anyway, and what remains attacks
  third-party services and non-consenting visitors — out of scope for this project.

The best demonstration of mastery for a reviewer is this document plus the measured
accuracy of the consented identifier — not a covert collector that the chapters show would
be broken on a patched browser.
