"""Offline IP -> organisation lookup from the Prefix2Org dataset (Gouda, Dainotti, Testart, IMC 2025).

1. pip install pyarrow
2. py prefix2org.py --latest --rir APNIC                      download the newest monthly file (over 100 MB) and make
                                                              prefix2org.db: IPv4, Asia-Pacific registry only
   py prefix2org.py file.parquet                              or use a file you already have, all registries
3. py prefix2org.py --ip 49.36.0.1                            try it

The licence does not let us pass the data on: never commit the file or the database. Publications must cite the dataset
(the citation is in its README) and be reported to iss-gt-info@cc.gatech.edu.

Only pyarrow's reader is needed to build; the app itself uses the standard library.
"""
import argparse
import ipaddress
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import evidence

DB = Path(os.environ.get("PREFIX2ORG_DB") or Path(__file__).with_name("prefix2org.db"))
URL = "https://github.com/ISS-GT/Prefix2Org/raw/refs/heads/main/data/prefix2org_{}-{:02}-01.parquet"
OWNER, CUSTOMERS, GROUP = "Direct Owner (DO)", "Delegated Customer(s) (DC)", "Cluster Org Name"


def rows(path, rir=None, v6=False):
    import pyarrow.parquet as pq
    for batch in pq.ParquetFile(path).iter_batches(columns=["prefix", "RIR", OWNER, CUSTOMERS, GROUP]):
        for r in batch.to_pylist():
            if rir and str(r["RIR"]).upper() != rir.upper():
                continue
            net = ipaddress.ip_network(r["prefix"], strict=False)
            if (net.version == 6) != v6:
                continue
            chain = r[CUSTOMERS] if isinstance(r[CUSTOMERS], (list, tuple)) else []
            # The chain runs from the owner's direct customer down, so the last one is closest to the real user.
            yield (f"{int(net.network_address):032x}", net.prefixlen, r[OWNER], chain[-1] if chain else None, r[GROUP])


def build(path, db=DB, rir=None, v6=False):
    temp = Path(str(db) + ".tmp")
    temp.unlink(missing_ok=True)
    con = sqlite3.connect(temp)
    con.execute("CREATE TABLE prefixes (start TEXT, len INTEGER, owner TEXT, customer TEXT, grp TEXT, PRIMARY KEY (start, len)) WITHOUT ROWID")
    con.executemany("INSERT OR REPLACE INTO prefixes VALUES (?,?,?,?,?)", rows(path, rir, v6))
    con.commit()
    count = con.execute("SELECT COUNT(*) FROM prefixes").fetchone()[0]
    con.close()
    os.replace(temp, db)  # a failed build never leaves a half-written file behind
    return count


def recent_months(today, count=4):
    """This month first. A month is sometimes missing, so look back a few."""
    n = today.year * 12 + today.month - 1
    return [((n - i) // 12, (n - i) % 12 + 1) for i in range(count)]


def build_latest(rir=None, today=None):
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "data.parquet"
        for year, month in recent_months(today or date.today()):
            try:
                with urllib.request.urlopen(URL.format(year, month), timeout=60) as r, open(file, "wb") as f:
                    shutil.copyfileobj(r, f)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    continue
                raise
            count = build(file, rir=rir)
            if not count:
                raise ValueError(f"no prefixes for registry {rir!r}")
            return f"{count} prefixes from {year}-{month:02}"
    raise ValueError("no recent Prefix2Org file found")


def lookup(ip, db=None):
    """Longest prefix match, as a router does it. None if there is no database or no match."""
    db = db or DB
    if not Path(db).exists():
        return None
    addr = ipaddress.ip_address(ip)
    bits = addr.max_prefixlen
    con = sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)
    try:
        for length in range(bits, 7, -1):
            start = int(addr) >> (bits - length) << (bits - length)
            r = con.execute("SELECT owner, customer, grp FROM prefixes WHERE start = ? AND len = ?", (f"{start:032x}", length)).fetchone()
            if r:
                holder = r[1] or r[0]
                return {"prefix": f"{ipaddress.ip_address(start) if bits == 32 else ipaddress.IPv6Address(start)}/{length}", "owner": r[0],
                        "holder": holder, "group": r[2], "operator": evidence.is_operator(holder)}
    finally:
        con.close()
    return None


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("parquet", nargs="?")
    p.add_argument("--rir", help="keep one registry: APNIC, ARIN, RIPE, LACNIC or AFRINIC")
    p.add_argument("--v6", action="store_true", help="IPv6 instead of IPv4")
    p.add_argument("--ip")
    p.add_argument("--latest", action="store_true", help="download the newest file first")
    a = p.parse_args()
    if a.latest:
        print(f"{build_latest(rir=a.rir)} -> {DB}")
    elif a.parquet:
        print(f"{build(a.parquet, rir=a.rir, v6=a.v6)} prefixes -> {DB}")
    if a.ip:
        print(json.dumps(lookup(a.ip), indent=1))
    if not (a.latest or a.parquet or a.ip):
        p.print_help()
