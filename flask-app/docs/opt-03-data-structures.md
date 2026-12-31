# Chapter 3 — IP lookup, storage and latency

*Research pass over `store.py`, `companies.py`, `networks.py`, `prefix2org.py`, `netlists.py`,
`rdap.py`. Sandbox: 2 CPU / Python 3.13 / SQLite 3.55 (Render Free gives 0.1 CPU / 512 MB, so
trust ratios not absolutes). VPN/datacentre/Tor lists were real; Prefix2Org and visits data
were synthetic; Neon was not queried.*

**Headline: the IP-lookup structures are not the bottleneck.** The three local lookups cost
well under 1 ms together. `visits.look_up` can wait up to 9 s on the network, and `/collect`
pulls large result sets from Neon. Compact the local datasets anyway — mainly because
`netlists.lookup` returns some wrong answers.

## What runs when

| Code | When | Current shape |
|---|---|---|
| `netlists.lookup` | per lookup | `WHERE version=? AND start<=? ORDER BY start DESC LIMIT 1`, new connection each call |
| `networks.lookup` | per lookup | same, `WITHOUT ROWID` |
| `prefix2org.lookup` | per lookup | loops `/32`→`/8`: `WHERE start=? AND len=?` |
| `rdap.lookup` | per lookup, Neon | expiry `DELETE`, then `first_ip<=? AND last_ip>=?` |
| `visits.load` | per `/collect` & dashboard (not `/t/visit`) | rebuilds `range_index(company_ranges(con))` |
| build fns, `update_dns` | deploy / daily refresh | bulk |

Range datasets live in local SQLite files, not Neon — moving them to Neon would swap a microsecond lookup for a network round trip.

## Choosing a structure

**Use sorted, disjoint intervals with binary search** — flatten nested prefixes at build time so the narrowest wins; a lookup is one O(log n) predecessor search. Rejected for this traffic: DIR-24-8 (~33 MB for ns gains Python hides), LC-trie/Poptrie (router-scale), Bloom/binary-fuse filters (the exact packed table is already 0.37 MB), Roaring (loses the `kind` label), MMDB (needs a writer+reader), `mmap_size` (7.0→6.3 µs, and turns I/O errors into signals — skip). **Keep `companies.range_index`** (one dict probe per distinct prefix length; `company_for` took 3.2 µs) — the problem is how often it's rebuilt.

## Key encoding
The hex key is 32 bytes of text; IPv4 fits a native integer, IPv6 a 16-byte BLOB (SQLite compares bytewise). Postgres `inet` is 7/19 bytes; Neon supports ip4r 2.4 — but only `rdap_cache` would benefit and it breaks SQLite parity, so not worth adopting.

## Free-tier limits that matter
Neon Free = 1 GB storage + 5 GB egress/month (exceeding egress suspends compute). At `MAX_VISITS_A_DAY=3000`, 90 days × ~2.5 KB/visit ≈ 675 MB. **Visits, not IP ranges, threaten the 1 GB.**

## Ranked changes

1. **Cache the company range index** (`visits.load`, `store.company_ranges`) — every `/collect` runs `SELECT domain,ranges … WHERE ranges IS NOT NULL`, parses JSON, rebuilds the dict (97 ms for 20k synthetic domains; far slower on 0.1 CPU). Keep one module-level index with a lock + 1-hour lifetime; add a partial index `companies(domain) WHERE ranges IS NOT NULL`. ~8 MB. Low/low; ranges can be an hour stale.
2. **Stop fetching 2,000 full visits** (`visits.earlier_browser`) — it `SELECT *`s 2,000 rows per cookieless `/collect` but uses only the last two `attrs` per browser (~5 MB/call; ~1,000 calls ≈ whole monthly egress). Store `attrs` in its own column; select with `ROW_NUMBER() OVER (PARTITION BY browser_id ORDER BY id DESC) <= 2`. Medium/low (needs backfill).
3. **Reuse & parallelise lookups** (`app.collect`, `visits.look_up`) — `/collect` doesn't call `recent_lookup` (so repeat visits re-hit external IP lookups); `names_on_line` and `rdap.lookup` run serially outside the 9 s deadline. Use `recent_lookup` in `/collect`; submit both slow calls to `POOL` under the shared deadline (don't hold a DB connection while waiting on RDAP). Low/medium.
4. **Add missing visit indexes** (`store.SCHEMA`) — `visits_today` walks the site's whole history; FKs on `visits.matched_browser_id` and `ip_links.browser_id` have no index. Add `visits(site_id,time,ip)`, `visits(site_id,fingerprint)`, `visits(matched_browser_id)`, `ip_links(browser_id)`. *Measured (90k rows, SQLite):* daily count 88 → 0.02 ms; deleting one browser 155 → <0.4 ms; +4.4 MB for three. Low/low.
5. **Flatten & pack the tunnel list** (`netlists.build/lookup`) — the query checks only the nearest `start`, so a small nested range hides the larger one around it. Build disjoint segments; hold IPv4 as `array('I')` starts/ends + a kind byte, searched with `bisect`; IPv6 separate with 16-byte keys. *Measured:* ~1% of covered IPv4 (203/20,000) currently missed; 7.59 → 0.37 MB (9 B/segment); 67 → 1.9 µs. `networks.lookup` has the same weakness. **Also:** the three lists total 59,108 ranges (matches "~59k"), so **Apple Private Relay is missing from the build**, and `update()` drops a kind entirely when its download fails. Medium/low.
6. **Integer segments for Prefix2Org** (`prefix2org.build/lookup`) — up to 25 probes for IPv4; IPv6 makes 121 probes against an IPv4-only file and always misses. `seg(start INTEGER PRIMARY KEY,end,len,holder)` + a deduped `holders` table; return early for IPv6. *Measured (synthetic):* 47.3 → 12.7 MB; 134 → 52 µs (8.6 µs with kept connection); IPv6 538 µs wasted. Medium/low (keep on disk to protect RAM).
7. **Make the daily refresh survive sleep** (`networks.refresh_if_old`) — freshness is the local file mtime, but Render discards local changes on spin-down (15 idle min), so each wake can restart all five jobs (incl. up to 9,000 DNS checks). Record last-run in `imports`; store the packed tunnel list as a Neon blob (~0.4 MB), load only if newer. Medium/medium (confirm in Render logs).
8. **Pool Neon connections** (`store.connect`) — new connection per block (~4 per uncached `/t/visit`). Use `psycopg_pool` (`min_size=0`, small `max_size`, `check_connection`); keep `prepare_threshold=None`. Low/medium (Postgres only).
9. **Store IP facts once** (`store.save_visit`) — every visit copies all `NETWORK_FACTS` into `details`. Add `ip_facts(id,ip,looked_up_at,facts)` referenced by visits (insert a new row per lookup so history stays accurate). High/medium ("forget me" must delete unreferenced facts).
10. **Bound the RDAP cache search** (`rdap.lookup`) — a miss walks every earlier key and each lookup scans for expired rows. Add `AND first_ip>=?` (key−255 for IPv4, key−(2^80−1) for IPv6; `reusable()` already caps block sizes so results are identical); move expiry into `store.clean_up`. *Measured (50k, SQLite):* miss 1.0 ms, expiry scan 7 ms → bounded ~0.006 ms. Low/low.

**Order:** 1, 4, 10 first (small, safe); then 2 & 3 (egress/latency); then 5 (correctness).

*Open: real row counts / `details` sizes / query plans on Neon; real Prefix2Org segment counts; whether the Private Relay download succeeds in production.*
