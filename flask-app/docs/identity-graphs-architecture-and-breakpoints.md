# Identity Graphs: Architecture, Matching, Evaluation, and Where They Break

*Technical reference for understanding identity-resolution / entity-resolution systems — their
architecture, algorithms, failure modes, and how to evaluate one **safely on synthetic or
consented data**. Descriptive and defensive; not a guide to deanonymizing real, non-consenting
people. Citations [n] map to the Sources list. Several 2026 sources are arXiv preprints — flagged.*

## TL;DR

Identity graphs are reliable at one thing: linking records that share a stable, exclusive,
high-quality key. They break for structural reasons, not just bad tuning. Transitive closure lets
a single wrong edge fuse different people into one cluster; identifiers (cookies, IPs, phones,
fingerprints) are neither stable nor exclusive; pairwise accuracy numbers hide cluster-level
damage. Serious evaluation runs on labeled synthetic or consented data, uses cluster-level
metrics, and injects churn and collisions on purpose.

- **Architecture:** nearly every system runs the same pipeline — normalize → block → score pairs
  → decide → cluster → persist. Splink (Fellegi-Sunter), Zingg (learned blocking), Senzing
  (principle-based), and PII reference graphs (LiveRamp AbiliTec, rebuilt monthly, 2–5% change per
  build) differ mainly in how they score pairs and handle time.
- **Worst failure mode: transitive-merge collapse.** In a 2026 Walmart study, connected-components
  clustering dropped pairwise F1 from 0.540→0.000 on one benchmark and 0.667→0.002 on another [1].
  Then identifier churn (~31% of US users cleared first-party cookies in a month, comScore 2007;
  Safari deletes script storage after 7 days idle) and non-exclusive identifiers (CGNAT, shared
  devices, recycled phones — 66% of sampled recycled numbers still tied to prior owners' accounts).
- **Evaluation & law:** score with B-cubed / cluster metrics + generalized merge distance, not
  pairwise F1 alone; stress-test on synthetic populations with ground truth. Real-person graphs
  fall under GDPR (Criteo €40M, upheld Mar 2026), California's Delete Act (DROP, deletion every 45
  days since Aug 1 2026) and India's DPDP (full duties May 13 2027). Hashing ≠ anonymization (FTC).

## 1. Architecture & data model
Typed multigraph: **nodes** = identifiers (email, HEM, phone, address, CRM ID, cookie, MAID, IP,
fingerprint, login), each with first/last-seen + source; **edges** = "same entity" links with
confidence, evidence, source, validity time; **entities** = derived clusters (connected components
or better), given a persistent ID. Levels matter: LiveRamp separates ConsumerLinks / AddressLinks /
HouseholdLinks [6]. **Maintained vs derived IDs:** a maintained ID matches a reference record; a
derived ID is computed from the input, persistent for the same input but not maintained [7][8].

- **Reference (PII) graphs** (LiveRamp AbiliTec): built offline from compiled sources, rebuilt
  monthly, "2–5% change per build"; >150 sources, 4.5B name/postal records (Cracked Labs) [10][11].
- **Observational / device graphs** (CDPs, ad-tech): built from event streams where identifiers
  co-occur (Adobe Experience Platform) [12].
- **Storage:** union-find / connected components (cheap default, *implements transitive closure by
  construction* [13]); graph DBs (Neo4j, "no golden record") [14]; blocking indexes [15]; namespace
  constraints ("unique per graph", Adobe's Identity Optimization Algorithm replays links) [17-19].
- **Deterministic vs probabilistic:** deterministic = exact key match, cheap, high precision, low
  recall; probabilistic = weighted evidence, handles typos/missing, needs parameter estimation.
  Production cascades both (LiveRamp Default/Strict/LookUp) [20][9].
- **Batch vs streaming:** batch = periodic full rebuild (globally consistent but ID churn);
  incremental (Zingg `runIncremental`); streaming with retroactive correction (Senzing,
  "sequence-neutral") [22][23]. A resolver that can only merge and never split accumulates errors.

## 2. Matching algorithms
- **Blocking** (avoid O(n²)): rule-based/disjunctive (Splink), learned (Zingg, "0.05–1% of all
  pairs"), embedding/ANN (HNSW). Key metric: **pairs completeness** caps recall [24-28].
- **Similarity:** Jaro-Winkler (names), TF-IDF/Jaccard (addresses, orgs) with term-frequency
  adjustment (agreeing on "Smith" < a rare surname); learned matchers (LightGBM, Ditto) [29].
- **Fellegi-Sunter weights:** per field, log2(m_k/u_k); m ≈ data quality, u ≈ coincidence;
  sum + prior → match probability. Core weakness: assumes fields independent given match status —
  "rarely true"; correlated fields (city/postcode/phone-area) double-count and inflate confidence
  [24][30]. Three-way: match / possible / non-match.
- **Clustering (pairs → entities):** connected components (best recall, fragile [33]); center/
  merge-center/star (links don't propagate); Markov/correlation/label-propagation/Leiden (use
  negative evidence — transitive closure was "inferior… especially for precision" [33][34]);
  verified merge (Walmart: score k≤3 reps before merging, one negative blocks it) [1].
- **Resolving a new observation:** normalize → block → score against candidate *entities* →
  attach / create / merge / (ideally) split. Senzing re-evaluates earlier decisions [35].

## 3. Failure modes / breakpoints (the core)
**3.1 Transitive-merge collapse.** One false edge between clusters of size a,b → a·b false pairs
(Draisbach: 238×149 = 35,462). Triggered by **bridge records** (sparse, match everything) and
**hub identifiers** (shared devices, placeholder emails, non-unique phones). Walmart: transitivity
dropped F1 0.540→0.000 (MusicBrainz), 0.667→0.002 (NCV); but *helped* on clean Cora (0.321→0.885).
Rule of thumb: "above 0.9 baseline precision transitivity is safe; below 0.5 it creates
mega-clusters" [1][33][38]. Mitigations: uniqueness/cardinality constraints, hard vetoes (disagreeing
populated keys zero the match — +32.8 purity), sparsity-aware thresholds (+8.4), verified merge,
degree caps on hubs, split capability + provenance.

**3.2 Identifier churn.** Evidence expires → fragmentation (false splits) + ID instability.
Cookies: ~31% of US users cleared monthly (comScore 2007); ad-cookie mean life 279 days (Miller &
Skiera) — churn varies an order of magnitude by identifier. Safari ITP: 7-day script-storage cap;
Chrome 400-day cap. Fingerprints drift hourly-to-daily; FP-Stalker tracked 54 days avg, precision/
recall "drop linearly" as population grows (IMC 2020) [42][46][5][49-51]. Mitigations: anchor on
durable consented first-party keys; time-decay edges; evolution-aware rules; survivorship logic.

**3.3 Threshold trade-off (false-merge vs false-split).** A false positive is "a permanently merged
cluster downstream consumers inherit"; "no single threshold optimizes both." Fix recall at
retrieval, precision with vetoes/clustering [1]. Plot PR at pair *and* cluster level; pick the
operating point from a cost matrix (wrong-person exposure ≫ a missed link).

**3.4 Household / shared-device / shared-IP collisions.** Non-exclusive identifiers treated as
exclusive. CGNAT (RFC 6598, 100.64.0.0/10) shares one public IP across up to ~16 users for ≤24h
(BIPT); attribution needs IP + exact time + source port (RFC 7422), which ad-tech lacks [56][57].
Mitigations: model households as a separate entity level (AbiliTec HouseholdLinks); low weight +
short windows for IPs, never a person-edge alone; detect CGNAT/datacenter/VPN and suppress.

**3.5 Cold start on small graphs.** FS u-values and term frequencies unreliable; learned blocking
overfits; heuristics that work on thousands degrade at millions; clean small-graph metrics hide the
collapse that appears at scale [27][51][1]. Seed from population-scale synthetic data; no transitivity
until precision >0.9; evaluate at target scale.

**3.6 Stale / recycled identifiers.** An identifier keeps old edges after changing owner. Princeton:
of 259 recycled numbers, 171 (66%) still linked to prior owners' accounts [61]. Give edges validity
intervals; treat silence-then-reuse as possible ownership change; down-weight phones vs login keys.

**3.7 Drift.** Field-population rates, source mix, browser share shift; "99% validation precision can
degrade." Monitor block-size distributions, cluster-size tails, merge rate; alert on sudden changes.

**3.8 Metric illusions (meta-failure).** Pairwise metrics over-weight large clusters; an all-in-one
cluster scored 83% precision at 100% recall under MUC but 23% under B-cubed [65]. Always score the
all-singletons and all-one-cluster baselines first and reject any metric either scores well on.

## 4. Evaluation methodology
- **Ground truth:** synthetic populations (exact truth, preferred for failure analysis); consented
  truth sets (authenticated logins, but biased to heavy logged-in users); clerical-review samples
  with estimators. **Split at the entity level** (Walmart protocol) [1].
- **Minimum metrics:** blocking (pairs completeness, reduction ratio, max block size); pair (P/R/F1,
  PR curve); cluster (B-cubed, purity, exact-entity recovery); partition distance (GMD, VI, ARI);
  safety (false-merge rate, giant-component size, uniqueness violations); temporal (ID stability,
  fragmentation); calibration (reliability diagram, Brier/ECE).
- **Synthetic identifier data:** base PII (GeCo-style frequency tables + corruptors) + an identity
  layer GeCo lacks — latent persons/households/devices, identifier lifetimes (cookie deletion
  20–40%/mo, a 7% frequent-resetter cohort, Safari 7-day caps, long-lived ad cookies, fingerprint
  drift), a network layer (stable home IPs, CGNAT pools shared by tens-hundreds, office/VPN egress),
  non-exclusive/bad identifiers, temporal reassignment (phone recycling, moves), and an observation
  model with login events as true anchors.
- **Stress suite (run each):** bridge injection, hub sweep, churn sweep, recycling, drift, scale
  (10⁴/10⁶/10⁸), order-sensitivity (a sequence-neutral resolver gives ~0 GMD across shuffles).
- **Calibration:** estimate probabilities on held-out labels, bin vs observed, recalibrate (isotonic/
  Platt) *per sparsity bin*; separate calibration for IP- or device-only evidence.

## 5. Privacy / legal / platform context
- **GDPR:** cookie IDs / HEMs / device IDs are personal data; Criteo €40M (SAN-2023-009), upheld
  Mar 2026 — every edge needs traceable consent provenance; erasure must cascade through derived
  links. **FTC:** hashing still doesn't anonymize. **California Delete Act / DROP:** brokers delete
  matched data (incl. inferences) every 45 days since Aug 1 2026 — deletion is itself an ER problem.
  **India DPDP Rules 2025:** substantive duties from May 13 2027; purpose-bound edges, withdrawable
  consent through Consent Managers.
- **Browsers:** Safari blocks 3p cookies + caps script storage; Firefox TCP partitions per site;
  Chrome keeps 3p cookies, retired most Privacy Sandbox (kept CHIPS, FedCM). Net: coverage/churn now
  differ by browser — a bias evaluation must model.
- **Detection & defense:** partitioned storage + tracker blocking + regular clearing fragment
  clusters; per-service email aliases + separate recovery numbers deny deterministic anchors;
  fingerprinting-detection tools; GDPR Art.15 / DROP / DPDP withdrawal as audits; for operators —
  purpose limitation per edge, consent provenance per source, don't merge on non-exclusive
  identifiers, propagate deletion, publish false-merge rates not just match rates.

## 6. Synthesis
**Strong at:** deterministic joins on stable exclusive consented keys; fuzzy PII matching on clean
dense records (F1 0.95–1.0 on calibrated benchmarks); scalable candidate generation (>97% pairs at a
fraction of comparisons). **Structurally breaks at:** transitivity (one bad edge → a·b bad pairs,
grows with scale); identifiers ≠ people (time-limited, shared, reassigned); independence assumptions
overstate confidence; time (churn fragments, recycling fuses, drift degrades); measurement (pairwise
/ accuracy claims hide cluster damage). **Evaluate safely:** synthetic or consented data only (never
non-consenting real people); report the full metric set + degenerate baselines; run the stress suite;
no transitivity until precision >0.9; constrained clustering + split + provenance; treat consent,
purpose binding and deletion propagation as schema, not afterthoughts.

## Caveats
Walmart ER study, corporate-family benchmark, "Merge Without Measure", and the health-linkage
clustering work are arXiv preprints (not peer-reviewed); the 66%-error-reduction figure is
abstract-level only. Vendor docs describe intended behavior; "0.05–1%" and "never drifts" are vendor
claims. Device-graph accuracy figures use vendor data and pairwise definitions. comScore cookie
studies are 2007–2011 and commercial — use as stress ranges. Legal summaries are descriptive, not
advice; DPDP duties are not fully in force until May 2027.

## Sources (key)
[1] arxiv.org/pdf/2607.26298 (Walmart ER) · [5] webkit.org/tracking-prevention ·
[6-10] developers/docs.liveramp.com · [11] crackedlabs.org LiveRamp report ·
[12] Adobe Experience Platform identity · [13] pipecode.ai (Splink/dedupe at scale) ·
[20][24][30] moj-analytical-services.github.io/splink · [22][26-28] docs.zingg.ai ·
[23][35][41] senzing.com · [17-19][36][37] experienceleague.adobe.com (graph linking rules) ·
[33][34] Draisbach dissertation (uni-potsdam) · [38] arxiv.org/pdf/2609.04269 ·
[42] kdnuggets comScore 2007 · [46] arxiv.org/pdf/2303.09147 · [49-51] FP-Stalker / IMC 2020 ·
[56] en.wikipedia.org/wiki/IPv4_shared_address_space · [57] RFC 7422 / havenmessenger ·
[61] Princeton recycled-numbers (Gizmodo) · [64] Menestrina et al. VLDB 2010 ·
[65] arxiv.org/pdf/2612.15556 · [72-73] GeCo (dl.acm.org / dmm.anu.edu.au) ·
[76-79] Criteo/CNIL · [80-83] FTC hashing · [84][85] California Delete Act / DROP ·
[86-88] India DPDP Rules 2025. Full URLs in the conversation's research report.
