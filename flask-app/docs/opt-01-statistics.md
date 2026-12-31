# Chapter 1 — A calibrated evidence core

*Research pass over `evidence.py`, `visits.py`, `evaluate.py`, `store.py`. The combiner was
prototyped outside the repo. The local `visitors.db` has 0 visits/0 claims, so no accuracy
gain is quantified; weights below are starting guesses and gains are directional.*

## 1. What the code does now

- **Levels are guesses.** `LEVELS = {"verified":4,"high":3,"medium":2,"low":1,"possible":0}`; the docstring calls them "starting guesses."
- **Agreement never affects the answer.** `rank()` sorts by `(LEVELS[...], len(g))`, but `decide()` looks only at the top level and returns nothing if any clue there differs.

Cases run against the current code:

| Clues | `decide()` now | Prototype |
|---|---|---|
| 2 medium A (rdns, registry) vs 1 medium B (learned) | conflict (though `rank()` puts A first, untied) | A, 0.76 |
| 1 medium A vs 3 low B | A | withheld (A 0.46, B 0.35) |
| 1 low alone | answered | withheld, 0.35 |
| medium vs medium | conflict | withheld, 0.41 each |

**Correction:** RDAP and Prefix2Org are *not* double-counted — `ip_clues()` takes the first usable holder then `break`s. The live overlaps are registry with ASN owner (`network`), and `rdns` with `hostname` and `dns`. The `break` does hide RDAP/Prefix2Org *disagreement*, which could be a useful warning.

**Three measurement/ranking bugs, confirmed by running the code:**
1. **`--signed-in` can mark right answers wrong.** Truth is only the Google domain, and `score()` uses `same_company()`. "Indian Institute Of Technology, Kharagpur, India" vs `iitkgp.ac.in` scores wrong. `same_clue()` with the company-table name matches it.
2. **`possible` clues count.** Two tied low clues become untied once one side gains a `possible`, because `len(g)` includes it.
3. **Coverage includes wrong answers.** `covered` checks only that an answer exists.

`same_company("acme.com","acme.org")` is also true, and the combiner and scorer share this matcher, so a collision can be scored correct.

## 2. Match weights (Fellegi-Sunter)

Fellegi-Sunter compares how likely an observation is among matches (*m*) vs non-matches (*u*); the log ratio is a weight added to a prior. The rule has two cutoffs with an undecided zone between — which maps to "show the ranking, give no answer." *m*/*u* can't be estimated yet, but source precision *p* can, so use `weight = logit(p) − logit(base)`; a lone clue then returns exactly *p*.

## 3. Correlated clues

Adding weights assumes independence; when it fails, posteriors bias upward (base ~0.1, two 0.70 clues sum to 0.98 even if they always fail together). Discount by family, with fixed discounts until there are labels:

```python
BASE = -2.2                      # logit of ~0.1
P = {"verified": .99, "high": .90, "medium": .70, "low": .35}   # later: per (kind, level)
FAMILY = {"registry":"registry","network":"registry",
          "rdns":"dns","hostname":"dns","dns":"dns",
          "learned":"people","office":"place","referrer":"referrer"}  # others: "self"
WITHIN, ACROSS, ANSWER = .25, .5, .65

def support(group):
    fam = {}
    for c in group:
        if c["level"] != "possible":
            fam.setdefault(FAMILY.get(c["kind"], "self"), []).append(logit(P[c["level"]]) - BASE)
    t = sorted((max(w) + WITHIN*(sum(w)-max(w)) for w in fam.values()), reverse=True)
    return BASE + t[0] + ACROSS*sum(t[1:]) if t else None
# across companies: P(c) = exp(S_c) / (1 + sum(exp(S_k)))   -- the 1 means "none of these"
```

## 4. Conflict and abstention

The formula handles conflict directly: strong rivals lower each other's probability; answer only above a threshold (Chow's rule — if a wrong name costs *C*× an "unknown", threshold = `1 − 1/C`; C=3 → 0.67). Keep Google-verified as a hard override (in the prototype two opposing medium IP clues pulled it to 0.89, and IP evidence shouldn't weaken an identity claim).

## 5. Calibration

Naive-Bayes-style combination is overconfident. Use Platt scaling (better than isotonic below ~1-2k samples) once there is ground truth; report Brier/log-loss plus a 3-5 bin reliability table; skip ECE until there are many samples.

## 6. Small samples

Use Wilson/Jeffreys intervals. At 95%: 10/10 → 72-100%; 18/20 → 70-97%; 29/30 → 83-99%; 95/100 → 89-98%. To *show* ≥90% precision you need ~35/35 (or 52/53 with one error). Visits aren't independent (repeat browsers/offices), so resample whole companies. Two traps: `load()` uses *current* `ip_links` (a later sign-in "predicts" an earlier visit; links also expire at 20 days so scores drift), and `signed_in()` never yields a "none" visit, so correct silence for home users is never tested.

## 7. Ranked changes

| # | Where | Change | Effect | Effort/risk | Data needed |
|---|---|---|---|---|---|
| 1 | `evaluate.signed_in/score` | Add company-table name to truth, match via `same_clue`; report correct coverage + false-answer rate on "none" visits | Makes `--signed-in` trustworthy | S/low | none |
| 2 | `evaluate.score`/printing | Wilson bounds; replace `used<30` with distinct-browser/company counts | Prevents false conclusions | S/low | none |
| 3 | `evidence.rank` | Count only non-`possible` clues in `strength` | Fixes false tie-breaks | XS/low | none |
| 4 | `evaluate.evaluate`,`visits.load` | Score "learned" as-of the visit (rebuild links from *earlier* visits in LEARN_DAYS, excl. same browser) | Removes optimistic bias | M/medium | none |
| 5 | `evidence.decide/rank` | Section-3 scoring behind a flag; shared score; return `probability`; keep verified override | Fewer needless conflicts/weak answers (lone lows go silent → coverage falls) | M/medium | none to shadow; labels to switch on |
| 6 | `evaluate.py` | Compare old vs new on same visits, list only differences; McNemar test | Safest switch basis | S/low | ~10+ differing visits |
| 7 | `visits.ip_clues` | Before `break`, compare RDAP vs Prefix2Org; if different non-operators, drop registry to `low` and say so | Likely precision gain on sublet blocks | S/low | labels to confirm |
| 8 | `evidence.P` | Per-(kind,level) precision with shrinkage `(right+10*p0)/(n+10)` | Main long-term gain | S/medium | ~30+ companies + "none" visits |
| 9 | `evaluate.py` | Risk-coverage at 0.5/0.65/0.8/0.9; pick highest coverage whose Wilson lower bound meets target | Explicit trade-off | S/medium | 50-100 independent answers |
| 10 | new `calibrate.py` | 2-param Platt fit, cross-validated by company; store two constants | Honest percentages | M/medium | 100+ independent answers |

Items 8-10 fit offline in plain Python; Render needs no scikit-learn.

**Order:** now — 1-4, then 5 in shadow mode with 6 (7 optional). Wait for labels — switching 5 on, and 8-10. Until then show words ("likely", "weak"), not percentages. **Do not** import published accuracy as `P` (Prefix2Org's ~99% recall / 67% IPv4 precision measures who *holds* a block, not who *employs* the visitor).

**Open decision for you:** should a lone `low` clue still count as an answer? Item 5 says no.

*Caveats: prototype run only on hand-made clue sets, not real visits or the test suite; some web sources read as abstracts only; leakage and `break` findings are from code reading.*
