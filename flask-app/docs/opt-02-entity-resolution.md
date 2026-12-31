# Chapter 2 — Entity resolution, name matching and ontology

*Research pass over `evidence.py` and `companies.py`. "Measured" = ran the current code or a
throwaway prototype on 478 Indian institutions from the Hipo university list (colleges, not
small firms). Other gains are estimates.*

## 1. What the code does now

`evidence.same_company` returns yes/no from:
```python
return x == y or (len(x)>=3 and x==initials(b)) or (len(y)>=3 and y==initials(a))
```

| Test on 478 institutions | Current | Prototype |
|---|---|---|
| Domain matched to its own name | 159 (33%) | 230 (48%), counting only if one listed name fits |
| Wrong matches | 20 wrong domain-name pairs, 15 domains | 5 domains |
| Different institutions judged equal | 160 pairs | 14 pairs (some truly the same body) |

Uniqueness is harder among 104k companies, so expect a lower rate there.

**Observed failures**
- **Suffixes:** `hdfc.bank.in` and `icici.bank.in` both become `bank.in` → same company. `SECOND_LEVEL` lacks `bank` (RBI required banks to move to `.bank.in` by 31 Oct 2025).
- **Initials:** `iitk.ac.in` matches IIT Kanpur *and* IIT Kharagpur; `sap.com` matches "Shree Agro Products."
- **Stripped words:** "Acme Solutions" = "Acme Systems"; "The India Company" = "The Tech Group" (base_name keeps first word "the").
- **Misses:** `bennett.edu.in` vs Bennett University; `hcltech.com` vs HCL Technologies; Laxmi/Lakshmi; Shri/Shree.

## 2. What the research supports

- **Similarity:** SoftTF-IDF (TF-IDF + Jaro-Winkler) strongest overall; Monge-Elkan best edit-distance on average, but no fixed metric wins everywhere. Prefix2Org (closest precedent) beats Levenshtein/Dedupe and merges equal base names only with a shared certificate or ASN cluster. RapidFuzz `token_set_ratio` returns 100 when one name's words are a subset — avoid as a decision rule. In the probe, Jaro-Winkler scored two different "Delhi Public School"s 0.95, *above* the true Laxmi/Lakshmi pair at 0.93 — no single threshold separates them.
- **Rarity:** term-frequency weighting gives rare agreements more weight; names made only of a legal form attract false links.
- **Phonetics:** Soundex high recall/low precision; Indic transliteration is unstandardised. In the probe, Soundex/Metaphone/NYSIIS all merged Kiran/Karan and Mahindra/Mahendra and all missed Gurgaon/Gurugram. **Use phonetics to find candidates, never to accept them.**
- **Blocking:** standard blocking and sorted-neighbourhood fastest; key choice matters more than technique; dropping oversized blocks costs little recall. The live app has no all-pairs compare today — blocking matters for two new jobs: deduplicating the table, and linking a registry name to a website.
- **Operators:** India has ~1,596 reporting ISPs (top 5 = 98.62% of subscribers) — the long tail is where a regex fails. ASdb reports F1 0.81 (ISP) / 0.65 (hosting).

## 3. A small ontology (keep three separate attributes; `is_operator` mixes them today)

| Attribute | Values | Source |
|---|---|---|
| `legal_form` | pvt_ltd, ltd, llp, opc, trust, society | GLEIF ELF list (ISO 20275), Indian rows + variants |
| `org_type` | company, education, healthcare, government, nonprofit, facility | ROR types → schema.org subtypes |
| `network_role` | access_isp, hosting, own_network, unknown | DoT licences, ASdb, then name rules |

For industry prefer India's NIC codes (chars 2-6 of a company's CIN) to NAICS; treat as a hint since a firm's business may have changed.

## 4. Ranked changes

1. **One suffix function** (`companies.main_domain`, `evidence.base_name`) — replace hard-coded suffix sets with the bundled **Public Suffix List**; add `ernet.in`, `<state>.nic.in`, `<state>.gov.in` by hand; re-import any `bank.in` row. *Measured:* wrong domain pairs 160 → 14 (PSL alone reached 158, so hand-adds matter). S/low; false-positive danger falls.
2. **Stop the evaluator marking its own work** (`evaluate.score`) — it calls `same_company`, so a looser matcher raises its own precision. Compare registrable domains, or exact normalised names from `truth.csv` aliases; add ~300 labelled pairs incl. hard negatives. S/low. (Mirrors ch.1 #1.)
3. **Graded match instead of yes/no** (`same_company`,`same_clue`) — add `match(a,b)->(tier,score)`: exact / full (legal-forms only) / base (COMMON words) / acronym / fuzzy. Merge on exact/full; base & acronym only with a second signal; fuzzy = candidate only. Skip a leading "the"; if only generic words remain, compare full names. M/medium (tests expect `acme.in`≈`acme.com`).
4. **Explain the domain from the name** (new `explains(label,name)` in `name_quality`) — ordered word-prefixes allowing tails (univ/tech/india), require one distinctive piece ≥4 letters. *Measured:* recall 33% → 48%, wrong domains 15 → 5. M/medium; needs the uniqueness check (`icfai.org` fits many campuses).
5. **Operator registry before regex** (`is_operator`,`networks.lookup`) — check in order: institution → licensed-ISP name → ASdb category by ASN → `ISP_NAME` as a weak vote; return operator/employer/unsure, cap "unsure" at low. The regex flags Polycab, Juniper, "Cable Corporation of India" yet misses Meghbela, D-VoiS, ONEOTT. Import licensee names only (the DoT PDF holds personal contacts); ASdb states no licence — ask first. M/medium.
6. **Alias table** (`store.py`, `ror_organisation`) — add `company_names(domain,name,kind,source)`; ROR has acronym/alias name types the importer currently drops. Fixes `iitkgp`, `cusat`. M/low.
7. **Blocking index** (new `company_keys(key,domain)`) — key on each rare word, the acronym, a spelling-normalised first word; skip keys with >200 companies. *Measured on 104k synthetic:* 5 MB index, ~120 candidates, 0.1 ms/lookup local SQLite. M/low.
8. **Indian spelling normaliser** (`evidence.words`) — for candidate keys only: shri/shree/sri, laxmi/lakshmi, chaudhary/choudhary, aggarwal/agarwal, old/new city names; drop "M/s". S/low; medium danger if used to *accept*.
9. **Rarity-weighted fuzzy tier** (RapidFuzz) — on blocked candidates only: `token_sort_ratio>=90`, no conflicting city/number, a rare shared word; ~8 MB RAM (fits 512 MB). **High false-positive danger** (Mahindra vs Mahendra Finance score 94) — never merge on this tier alone.
10. **Feed match strength to the stats layer** (`rank`,`decide`) — carry `match_weight = log2(m/u)`; on the college data acronyms ≈11 bits, distinctive words ≈10, blind pick of 104k needs ~17, so neither should name a company alone. M/medium.

**Order:** 1 & 2 now; then 3,4,5 together; then 6,7; do 8-10 only once labels show a remaining recall gap.

*Caveats: Cohen PDF behind a login (abstract + companion only); Christen's* Data Matching *not read in full; longer PDFs read via summariser; Wikidata org classes left out (unverified); IPLocate list unavailable so change 5 has no measured accuracy.*
