# Visitor Deanonymization: Threat Model, Mechanisms, and Defenses

*Reference document for the website-visitor organisation-identification project.*
*Scope: what a web page can and cannot learn about a visitor, how the covert
techniques actually work, how modern browsers defeat them, and what this project
can implement safely.*

---

## 0. Stance, and the one honest headline

This project identifies the **organisation** a **consenting** visitor comes from.
It does not covertly deanonymise individuals or harvest their personal social
accounts. This document is written defence-first: it explains the offensive
techniques at the level a defender needs to understand and shut them down, not as
a deployable toolkit. It contains no working exploit code and no provider-specific
oracle, deliberately — see section 8.

The single most useful fact for your project, and the honest answer to "how do the
black-hat orgs do it":

> **The browser-side covert tricks that could reveal a stranger's logged-in
> accounts mostly worked between roughly 2015 and 2020. Since then they have been
> systematically closed by default in every major browser.** In 2026 the reliable
> signals are (a) the network layer — IP → organisation, which you already use —
> and (b) consented sign-in, which hands you the verified answer. The covert
> middle path that this project keeps being pulled toward is largely rubble, and
> this document shows which specific defences turned it into rubble.

That is why the energy is better spent making the consented path excellent and
measuring it — not because covert work is forbidden-and-tempting-but-powerful, but
because it is forbidden **and** mostly non-functional on a patched browser.

---

## 1. Ground rules: what JavaScript on your page can actually see

Everything a tracker can do starts from the **same-origin policy (SOP)**. A script
running on `your-site.com` may freely read data belonging to `your-site.com`. It
may **not** read the content of `google.com`, `linkedin.com`, or any other origin.
There is no supported API that returns "the visitor's Google account" or "the
visitor's LinkedIn handle" to an unrelated page. Every covert technique is an
attempt to get around SOP through a **side effect** rather than a direct read —
and side effects are exactly what the last six years of browser hardening have
been removing.

**Directly readable by any page (the fingerprint surface):**
User-Agent / User-Agent Client Hints, `navigator.languages`, screen geometry and
pixel ratio, timezone (`Intl.DateTimeFormat().resolvedOptions().timeZone`),
`hardwareConcurrency`, `deviceMemory`, touch points, installed-font inference,
canvas/WebGL/AudioContext rendering quirks, and (with permission) precise
geolocation. This is the raw material of fingerprinting (section 2).

**Not readable, by design:**
Other origins' cookies, other origins' DOM or responses, browsing history, saved
credentials, autofill contents, or which accounts the visitor is signed into
elsewhere. Covert deanonymisation is the art of *inferring* some of the last item
without reading it — section 3.

---

## 2. Fingerprinting

**Mechanism.** Combine enough of the directly-readable attributes above and the
combination becomes rare enough to re-identify a browser across visits without any
cookie. Identifiability is measured in **bits of entropy**: if an attribute splits
the population into 2^k equally likely buckets it carries k bits; a browser needs
roughly 33 bits to be unique among ~8 billion people. Canvas and WebGL rendering
(tiny differences in GPU/driver/font rasterisation), AudioContext, and the font
list are historically the highest-entropy sources.

**How it's implemented.** Render text/shapes to an offscreen canvas and hash the
pixels; enumerate WebGL `RENDERER`/`UNMASKED_RENDERER`; probe font presence by
measuring text width with/without a fallback; hash the lot into a stable ID.

**Defences in 2026.**
- **Safari** reduces fingerprint surface aggressively: canvas readback is noised
  for cross-site contexts, WebGL renderer strings are generic, system-font-only.
- **Firefox** ships **Resist Fingerprinting (RFP)** and targeted
  fingerprinting-protection that normalises screen, timezone, canvas, and more.
- **Chromium** moved the User-Agent to **Client Hints** (less passive entropy) and
  has a stated **Privacy Budget** direction to cap total queryable entropy.

**Legitimate use for this project.** Measure the visitor's own entropy and *show it
to them* ("your browser is ~1 in 40,000 here; here's how to lower that"). That is
the EFF *Cover Your Tracks* model — a consented self-audit, not covert tracking.
Your existing cookieless fingerprint matching (FP-STALKER rules) already stays on
the right side of this by only ever saying "possibly the same browser" and never
merging identities.

---

## 3. XS-Leaks (cross-site leaks) — the class that powered covert login detection

**The idea.** You cannot read `linkedin.com`, but you may be able to *observe a
side effect* of loading one of its resources that differs depending on the
visitor's state there — most usefully, "logged in" vs "logged out." The content
stays secret; the **binary fact** leaks. This class is catalogued at
`xsleaks.dev`.

**The channels, conceptually (not a recipe):**
- **Timing** — an authenticated response takes measurably longer/shorter.
- **Frame counting** — `window.frames.length` of a cross-origin page you embedded
  differs by login state.
- **Error events** — an image/script/stylesheet load fires `onload` vs `onerror`
  depending on whether an auth-gated endpoint returned content or a redirect.
- **Cache probing** — a resource only fetched for logged-in users ends up in cache;
  its later load time reveals that.
- **Navigation/redirect observation** — an OAuth or login endpoint redirects
  differently by state.

The classic "are they logged in?" oracle was the error-event one: embed or fetch a
resource that only exists for authenticated users and watch which event fires.

**Why most of this is closed in 2026 — the defences that matter:**
- **`SameSite=Lax` cookies by default** (Chromium 2020, then others). Auth cookies
  are **not sent** on cross-site subresource loads, so the embedded resource behaves
  as *logged-out* regardless of real state. This single change neutralised a large
  fraction of login-detection oracles.
- **State / cache partitioning** (Chromium, Firefox Total Cookie Protection, Safari)
  — the HTTP cache and storage are keyed by top-site, so cross-site cache-probing
  no longer sees the victim site's entries.
- **Fetch Metadata (`Sec-Fetch-Site`/`-Mode`/`-Dest`)** — lets the target server
  recognise and refuse cross-site subresource requests, so it can serve a uniform
  response and leak nothing.
- **COOP / COEP / CORP** — cut off `window.frames`, popup-handle, and
  cross-origin-isolation side channels.
- **`X-Frame-Options` / CSP `frame-ancestors`** on login pages — blocks framing,
  killing frame-count and framed-redirect oracles.

**Net effect.** On a current, default-configured Chrome, Edge, Firefox, or Safari,
the generic "silently detect which big sites this stranger is logged into"
technique is unreliable to broken. It survives mainly against sites that have *not*
set `SameSite`, Fetch Metadata, or framing protections — i.e. the defence is the
target site's responsibility, and the major identity providers have all done it.

---

## 4. Login / account detection and OAuth — and the only path that still works

**Historical mechanisms.** (1) The auth-gated resource trick from section 3.
(2) **OAuth/OIDC**: after a user consents, the provider returns an `id_token`
whose `hd` claim (Google Workspace) names the managed domain, and `userinfo`
returns verified email — this is the company signal, and it is **consent-gated by
design**. (3) Provider "account chooser" endpoints that historically rendered
differently by session.

**Why the covert versions are closed.** `SameSite=Lax` defaults (cookies absent
cross-site), identity providers setting `X-Frame-Options`/CSP so their account
pages can't be framed or probed, COOP on the auth origin, and the move to **FedCM**
(the Federated Credential Management API). FedCM deliberately replaces the old
redirect/iframe SSO plumbing with a **browser-mediated, user-visible prompt** — its
entire purpose is to let federated login survive third-party-cookie removal *while
forcing a consent moment*. In other words, the platform direction is explicitly to
make "learn the account" require the user to choose.

**The robust, legitimate mechanism — which you already have.** The visitor clicks
"Sign in," the browser shows the account chooser, they pick an account, and you
receive the verified domain. For a Workspace account that is the confirmed
employer, one click, no inference. This is the honest version of everything the
covert path was trying to approximate, and it is *more* accurate than any oracle
because the provider vouches for it.

---

## 5. "Identity graphs" and social handles — demystified

The picture of a browser API that quietly returns a visitor's LinkedIn/Instagram/
Twitter handle does not match how this actually works. There is no such API, and
the cross-site leaks that could approximate it are the ones section 3 just closed.

How real-world identity resolution is actually done, and where it lives:
- **Server-side identifier matching.** Data brokers and ad-tech link people by
  **shared identifiers the person handed over** — email and phone (usually hashed
  and matched, e.g. the "hashed-email" ecosystem), loyalty IDs, mobile advertising
  IDs. This is a **back-end join against purchased or collected data**, not a
  browser trick.
- **Consented SSO.** "Sign in with Google/LinkedIn" — the user consents and the
  site receives verified attributes. Same mechanism as section 4.
- **Cookie syncing.** The old ad-tech method of matching one tracker's cookie to
  another's — **dying** with third-party-cookie removal and partitioning.
- **Exploiting the target site's own bugs.** When someone genuinely pulls a
  stranger's social handle, it is normally a vulnerability **in LinkedIn/Instagram
  itself** (an IDOR, a leaky API endpoint, a public-by-default field), not a
  property of the browser. That is a bug in *that* service to be reported to *that*
  service — it is not something a visitor-analytics script is entitled to weaponise.

**Takeaway for the project.** "Which company" is reachable honestly (network + SSO).
"Which named person and their social profiles" is not reachable from a page without
either the person's consent or attacking a third party, and should not be a project
goal. The deliverable that demonstrates mastery is explaining *why* — which is this
document.

---

## 6. Per-browser protection comparison (2026)

| Protection | Chrome / Edge (Chromium) | Firefox | Safari |
|---|---|---|---|
| Default cookie policy | `SameSite=Lax`; 3rd-party cookies restricted / Privacy Sandbox | `SameSite=Lax`; Total Cookie Protection (per-site jar) | 3rd-party cookies **fully blocked** since 2020 (ITP) |
| Cache / state partitioning | Yes (top-site keyed) | Yes (dFPI) | Yes |
| Fingerprint reduction | UA Client Hints; stated Privacy Budget | RFP + fingerprinting protection | Aggressive: canvas noise, generic WebGL, system fonts |
| Framing / XS-Leak hardening | Fetch Metadata, COOP/COEP, CORP honoured | Same standards honoured | Same, plus bounce-tracking + query-param stripping |
| Federated login | FedCM | FedCM (adopting) | Intelligent Tracking Prevention + storage access prompts |
| Net covert-login-detection | unreliable→broken by default | unreliable→broken | hardest target |

The per-browser story is therefore a **comparison of defences**, which is the
genuinely interesting networks-course material: same attack class, four different
mitigation strategies, Safari most locked down, Chromium's story dominated by the
Privacy Sandbox transition.

---

## 7. What this project can implement — safely and with real value

These are defensive or consent-based, and I'm happy to build any of them next:

1. **VPN / datacentre / Private Relay / Tor detection, to *avoid* misattribution.**
   The point is data quality: if the address is iCloud Private Relay, a VPN exit, or
   a hosting range, the IP says nothing about an employer and the UI should say so
   rather than guess. Sources: the published iCloud Private Relay egress ranges,
   Tor exit list, and open VPN/datacentre range lists, plus the `proxy`/`hosting`
   flags you already consume. This is a straight upgrade to correctness.

2. **A consented "your exposure" readout** (the Cover-Your-Tracks model). For a
   visitor who has opted in, show exactly what the page could see about them, the
   entropy of their fingerprint, and concrete steps to reduce it. This turns the
   project into a privacy-*awareness* tool — defensible, demonstrably educational,
   and it uses every bit of the attack knowledge above constructively.

3. **Keep identification at organisation level via the verified sign-in path.**
   Already built; it's the accurate one.

4. **Accuracy measurement.** Get 15-20 testers to sign in with their real
   college/work account, then run `evaluate.py` for measured coverage and
   precision. You currently have zero ground-truth, so this is the highest-value
   single next step and the thing a professor will actually grade.

---

## 8. What this document deliberately excludes, and why

It contains no working covert login-detection oracle, no provider-specific probe,
and no routine for extracting a named individual's social identity. Two reasons,
and the second is the one that matters even in a lab:

- **It runs on people who didn't consent.** The value of a covert technique is
  precisely that it works on someone who never agreed; a consented subject doesn't
  need to be probed covertly because they can just tell you. A script on a page
  cannot distinguish a consented tester from any other person who loads it.
- **The artifact is the harm.** Working covert-extraction code is reusable the
  moment it exists, independent of where it's deployed this week, and the techniques
  operate by probing third-party services (Google, LinkedIn) that are not part of
  any consent you hold.

And, usefully: on a patched 2026 browser most of it doesn't work anyway, so the
honest defensive writeup above is both the safe deliverable and the accurate one.

---

## References (canonical, public)

- **XS-Leaks wiki** — `xsleaks.dev` (the attack catalogue *and* its defence pages).
- **Fetch Metadata Request Headers** — W3C; `Sec-Fetch-*` and resource-isolation
  policies.
- **SameSite cookies** — RFC 6265bis; Chromium "SameSite by default" rollout.
- **Cross-Origin isolation** — COOP / COEP / CORP (web.dev / MDN).
- **Chrome Privacy Sandbox** — third-party-cookie phase-out, state partitioning,
  Privacy Budget.
- **Safari Intelligent Tracking Prevention** — WebKit engineering blog.
- **Firefox Total Cookie Protection & Resist Fingerprinting** — Mozilla.
- **FedCM** — Federated Credential Management spec (W3C).
- **EFF Cover Your Tracks** — fingerprint-entropy methodology (the consented
  self-audit model).
