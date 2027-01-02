# Optimisation & Hardening Report

*A research report on where this project can be improved — statistics/calibration,
entity resolution, data structures, fingerprint entropy, and security — produced by five
focused research passes, each reading the actual code and the literature. These are
**recommendations**, not applied changes. Nothing here was measured on real traffic,
because the database currently holds 0 visits; gains are directional until there is
ground truth.*

Chapters:
- `opt-01-statistics.md` — calibrated evidence combination
- `opt-02-entity-resolution.md` — name matching & organisation ontology
- `opt-03-data-structures.md` — IP lookup, storage, latency within the free tiers
- `opt-04-fingerprint-entropy.md` — cookieless same-site matching
- `opt-05-owasp-hardening.md` — securing the app's own attack surface

---

## Cross-cutting findings (what several passes agreed on)

1. **Nothing can be measured yet — collect ground truth first.** The DB has 0 visits/0
   claims, so every accuracy claim is directional. The highest-value next step is
   collecting consented sign-ins from 15-20 different organisations (plus some
   home/mobile visitors labelled "none"), then running the evaluator.

2. **The evaluator currently grades its own work.** `evaluate.py` scores answers with the
   same `same_company()` matcher the pipeline uses, so loosening the matcher inflates its
   own score. It also has a data-leak: it scores old visits using IP links learned
   *later*, and `--signed-in` can mark correct answers wrong (truth is only the Google
   domain). **Fix evaluation before trusting any number.**

3. **Concrete bugs that need no data and are safe to fix now:**
   - `netlists.lookup` misses ~1% of covered IPv4 (a nested small range hides the larger
     one); fixing it also shrinks the file 7.6 MB → 0.37 MB and speeds it 67 µs → 1.9 µs.
     Same weakness in `networks.lookup`.
   - Apple Private Relay ranges aren't actually in the tunnel build (download fails
     silently) — so Relay users aren't flagged.
   - Fingerprint matching writes a linked "twin" record on each recognition, and the twin
     then blocks the next match, so repeat cookie-clearers stop matching.
   - `bank.in` is missing from the domain-suffix list, so `hdfc.bank.in` and
     `icici.bank.in` both collapse to `bank.in` and count as the same company.
   - `possible` clues wrongly affect ranking tie-breaks.
   - Missing DB indexes make per-visit queries scan (a daily-count query 88 ms → 0.02 ms
     with an index).
   - The daily refresh re-runs all jobs every time Render wakes from sleep.

4. **Egress and storage are the real scaling risk, not lookup speed.** All local IP
   lookups are sub-millisecond. The threats to the free tiers are: fetching 2,000 full
   visit rows on every cookieless `/collect` (~5 MB/call; ~1,000 calls ≈ the whole monthly
   Neon egress), and 90 days of visits approaching the 1 GB storage cap.

5. **Security: two structural items dominate.** The `/t/*` endpoints are gated only by a
   public key + spoofable `Origin` header (any server, not just a browser, can inject
   visits/claims), and there are no CSRF tokens on owner forms. Everything else
   (security headers, session key coupled to the OAuth secret, plain-HTTP ip-api) is
   hardening around those.

6. **The big upgrade path (needs ground truth):** replace the hand-set
   verified/high/medium/low levels with calibrated probabilities (Fellegi-Sunter match
   weights combined in log-odds, with discounting for correlated clues), graded entity
   matching, and entropy-weighted fingerprint matching.

---

## Suggested order of work

**Phase 1 — make it measurable (no data needed).** Fix the evaluator (ch.1 #1-2, ch.2 #2):
compare registrable domains / a fixed labelled set, add Wilson confidence intervals,
remove the learned-IP leak.

**Phase 2 — safe bug fixes (no data needed).** netlists/networks nested-range + Private
Relay (ch.3 #5), fingerprint twin-blocking (ch.4 #1), `bank.in`/Public Suffix List
(ch.2 #1), `possible`-clue tie-break (ch.1 #3), DB indexes (ch.3 #4), refresh-on-wake
(ch.3 #7), cache the range index (ch.3 #1).

**Phase 3 — security quick wins.** Security headers + `frame-ancestors` (ch.5 #5),
CSRF tokens (ch.5 #2), dedicated `SECRET_KEY` (ch.5 #3), HTTPS/again-provider for ip-api
(ch.5 #4), remove the public dashboard footer link (ch.5 #8), treat `/t/*` claims as
low-trust (ch.5 #1).

**Phase 4 — collect ground truth.** 15-20 consented sign-ins across different
organisations + some "none" visits.

**Phase 5 — the calibration/ER/entropy upgrades**, now measurable: calibrated probability
combination (ch.1 #5,8-10), graded entity matching + operator registry (ch.2 #3-5),
entropy-weighted fingerprint matching (ch.4 #3).

---

*See also `deanonymization-threat-model.md` and `browser-tracking-reference/` for the
defensive threat model these optimisations sit alongside, and the industry/technique research:
`industry-visitor-identification.md` (how B2B/B2C visitor-ID vendors work),
`corporate-vpn-egress.md` (when corporate VPN/SASE egress identifies a company), and
`identity-graphs-architecture-and-breakpoints.md` (identity-resolution architecture, failure
modes, and how to evaluate one safely on synthetic/consented data).*
