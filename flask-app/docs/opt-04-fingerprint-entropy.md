# Chapter 4 — Cookieless same-site matching: entropy and matching

*Research pass over `fingerprint.py` and its callers (`visits.earlier_browser`, `app.collect`).
Scope is strictly **same-site, consented** recognition of a returning browser to carry forward
what it told us — never cross-site tracking or individual deanonymization. `visitors.db` has 0
visits, so nothing is measured on real traffic; "tested" = ran current code on made-up
fingerprints.*

## 1. The current rules

```python
FIXED = ("platform","cookies","doNotTrack","canvas","cpuCores","memoryGB","touchPoints")
SIMILAR = ("userAgent","webgl","languages")   # reject if ratio() <= 0.75
FREE = ("screen","timezone")
return total if total < 2 else None
```
`differences()` also requires same OS and browser family, a version that never decreases, and font lists where one contains the other. `find()` prefers exact matches and returns `None` if several browsers fit. `earlier_browser()` compares each browser's last two fingerprints from the site's newest 2,000 visits. `/collect` calls it only when there's no cookie; stores `matched_browser_id`; never merges. This follows **FP-STALKER** (rule variant tracked ~42 days avg, hybrid ~54).

**Tested behaviour**

| Case | Result |
|---|---|
| Cookie cleared twice (original + its own linked record) | **No match** |
| RTX 3060 → RTX 4090, same canvas | Accepted (one change) |
| Zoom 100% → 125% + version bump | Rejected |
| Font added | Accepted, reported as 0 changes |
| Font list empty → `Arial,Calibri` | Rejected |
| `en-IN` → `en-US`, or canvas noise | Rejected |

The first row matters most: **each successful recognition creates a twin that blocks the next one.**

## 2. Measuring entropy

Per attribute (value shares *p*): Shannon `H=−Σp·log2 p`; normalised `H/log2 N`; min-entropy `−log2(max p)` (worst case); collision entropy `−log2 Σp²` (drives false links); anonymity set (share with set size 1, 2-5, >5). Count each browser once, not each visit. Per-attribute bits can't simply be added (attributes are dependent) — select greedily by `H(X | already chosen)`. Trust an estimate only with ≥30× as many samples as observed values; below that treat canvas/font entropy as unknown.

Published values (survey comparison):

| Attribute | AmIUnique 2016 | Hiding in the Crowd 2018 |
|---|---|---|
| Canvas | 8.28 | 8.55 |
| User agent | 9.78 | 7.15 |
| Fonts | 8.38 | 6.90 |
| WebGL renderer | 3.41 | 5.54 |
| Screen | 4.89 | 4.85 |
| Timezone | 3.34 | 0.16 |
| Platform | 2.31 | 1.20 |
| Do Not Track | 0.94 | 1.92 |
| Cookies enabled | 0.25 | 0.00 |

Timezone shows why you need your own numbers: near-useless when visitors share a country.

## 3. Discriminability vs stability

Entropy alone is the wrong weight (noisy = high entropy, no value). Use the Fellegi-Sunter weight `log2(m/u)`: *m* = how often an outcome recurs for the same browser (from cookie-shared visits); *u* = how often it occurs between different browsers (the value's own frequency, so a rare GPU counts more than a common iPhone; floor very rare values). Score dependent attributes as groups (canvas+GPU, OS+platform, language+timezone) or evidence is double-counted. **"Exactly one match" is not a safety check:** chance of exactly one lookalike ≈ `nc·e^(−nc)`, peaking at 37%; keeping it under 1% needs ~13.3 bits of collision entropy at 100 browsers, 16.6 at 1,000.

## 4. Change over time, and 2026 browsers

Chrome is on a two-week cycle (v153, Sep 2026) — a version bump is expected and shouldn't use the single allowed change; the reduced UA fixes minor version / desktop OS version / Android model. Zoom changes `devicePixelRatio` (inside the `screen` string) — ~17% of user-caused changes. Safari 26 protects against *known* tracking scripts (Private Browsing adds canvas noise); Firefox Private/Strict adds canvas noise, reports 4/8 cores, limits touch points to 0/1/5. **Where a browser adds noise, give no answer** — don't average it out or add audio probes; the visitor chose that protection.

## 5. Ranked changes

1. **Follow `matched_browser_id` to its root; count linked records as one candidate** (`find`,`earlier_browser`) — keep rows separate. Fixes repeat cookie-clearers. Low effort; prototyped:
   ```python
   def root(b, parent):          # parent: {browser_id: matched_browser_id}
       seen = set()
       while parent.get(b) is not None and b not in seen:
           seen.add(b); b = parent[b]
       return b
   ```
2. **New `evaluate_browsers.py`** — replay visits in time order with cookies hidden; two tests: returning visitor (hide cookie, keep earlier visits → right/wrong/no-answer) and new visitor (remove all its records → any answer is a false link). With no false links in *n* trials the 95% upper bound ≈ 3/n, so claiming <1% needs ~300 clean trials; split by browser, report phones separately. Low-medium.
3. **Replace "<2 changes" with a sum of `log2(m/u)` per group**, a tunable threshold and a required lead over the runner-up (`differences`). High gain once data exists; keep the rules until ~300 returning pairs. High effort; tunable false-link danger.
4. **Parse the GPU model from `webgl`** (`differences`) — different model rejects; driver/API text may change. **Reduces false links.** Low.
5. **Send `devicePixelRatio` separately; treat a forward version step as expected** (`index.html attributes()`, `differences`). Medium-high on desktop; pair with #4.
6. **Return "can't tell" when canvas is unstable for that browser family/version** (`find`), learned from same-cookie visits. Honest coverage; medium.
7. **Drop `cookies`/`doNotTrack` from `FIXED`** (and `platform` if its conditional entropy ≈ 0) — a privacy preference shouldn't help recognise someone. Low; very low danger.
8. **Treat an empty font list as missing; count font changes in `total`** (`differences`). Low; reduces false links.
9. **Change "visits from this device" → "visits with an identical fingerprint"** (`app.same_device`, `load_visits`, `dashboard.html`). Removes an existing overclaim. Low.
10. **Fetch last two fingerprints per browser filtered by OS/family**, not the newest 2,000 visits (`earlier_browser`). Medium on busy sites; needs indexed columns.

Decision rule (#3), with π = share of cookieless visitors truly returning:
`score − log2(n) + log2(π/(1−π)) ≥ log2((1−ε)/ε)` — start ε=0.01, then set from the new-visitor test.

**Skip MinHash/LSH for now** — one short font list, 2,000 rows; worst case timed ~190 ms (12 ms when canvases differ). FP-STALKER's rules reportedly ~100 ms at 100k fingerprints.

**Order:** 1, 4, 8, 9 now (no data); then build 2, collect consented visits, use it to judge 5, 6, 7, 10; do 3 last. Keep every lookup `site_id`-filtered, keep the 90-day limit, keep the "possibly" wording (a match is a weak hint, not a claim), keep consent first (UK PECR covers device fingerprinting too).

*Caveats: per-browser anti-fingerprinting facts from outside sources (some qualify the "Safari always noisy" claim); papers read via a page-extraction tool — verify figures before formal citation.*
