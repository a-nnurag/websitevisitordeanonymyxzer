"""Which organisation runs the network (ASN) an IP belongs to, from IPLocate's free daily list. No account needed.

py networks.py                    download today's list and make networks.db (India only; --country US for another)
py networks.py --ip 49.36.0.1     who runs this address's network
py networks.py --company tcs.com  every range a company runs, by domain or name (what asnmap does, but offline)

Only organisations with a network of their own are in here: universities, banks, big IT firms and many ISPs.
IP address data powered by IPLocate.io (https://www.iplocate.io), CC BY-SA 4.0.
"""
import argparse
import csv
import io
import ipaddress
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

import companies
import evidence
import office_hosts
from rdap import ip_key

URL = "https://github.com/iplocate/ip-address-databases/raw/refs/heads/main/ip-to-asn/ip-to-asn.csv.zip"
DB = Path(__file__).with_name("networks.db")
MAX_AGE = 24 * 3600
RETRY = 3600  # after a failed download
_state = {"running": False, "last_try": 0.0}
_lock = threading.Lock()


def download(target, url=URL):
    req = urllib.request.Request(url, headers={"User-Agent": "visitor-dashboard-college-project"})
    with urllib.request.urlopen(req, timeout=60) as r, open(target, "wb") as f:
        shutil.copyfileobj(r, f)


def rows(zip_path, country):
    """Reads line by line: the full list has hundreds of thousands of rows and the free server little memory."""
    with zipfile.ZipFile(zip_path) as z:
        name = next(n for n in z.namelist() if n.endswith(".csv"))
        with z.open(name) as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", newline="")):
                if r["country_code"] == country:
                    net = ipaddress.ip_network(r["network"], strict=False)
                    yield (net.version, ip_key(net[0]), ip_key(net[-1]), str(net), int(r["asn"].upper().removeprefix("AS")),
                           r["org"] or r["name"], r["domain"].lower())


def build(zip_path, db=None, country="IN"):
    db = Path(db or DB)
    temp = Path(f"{db}.tmp")
    temp.unlink(missing_ok=True)
    con = sqlite3.connect(temp)
    try:
        con.execute("CREATE TABLE networks (version INTEGER, start TEXT, end TEXT, network TEXT, asn INTEGER, org TEXT, domain TEXT,"
                    " PRIMARY KEY (version, start, end)) WITHOUT ROWID")
        con.executemany("INSERT OR REPLACE INTO networks VALUES (?,?,?,?,?,?,?)", rows(zip_path, country))
        con.commit()
        count = con.execute("SELECT COUNT(*) FROM networks").fetchone()[0]
    finally:
        con.close()
    if not count:  # the format changed: keep yesterday's list
        temp.unlink()
        raise ValueError(f"no networks for country {country!r} in the download")
    os.replace(temp, db)
    return count


def update(country="IN"):
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "list.zip"
        download(file)
        return build(file, country=country)


def _open():
    return sqlite3.connect(f"{DB.resolve().as_uri()}?mode=ro", uri=True)


def lookup(ip):
    """-> {network, asn, org, domain, operator} or None."""
    if not DB.exists():
        return None
    con = _open()
    try:
        r = con.execute("SELECT end, network, asn, org, domain FROM networks WHERE version = ? AND start <= ? ORDER BY start DESC, end LIMIT 1",
                        (ipaddress.ip_address(ip).version, ip_key(ip))).fetchone()
    finally:
        con.close()
    if not r or r[0] < ip_key(ip):
        return None
    return {"network": r[1], "asn": r[2], "org": r[3], "domain": r[4], "operator": evidence.is_operator(r[3])}


def ranges_of(company):
    if not DB.exists():
        return []
    con = _open()
    try:
        found = con.execute("SELECT network, asn, org, domain FROM networks ORDER BY version, start").fetchall()
    finally:
        con.close()
    return [r for r in found if r[3] == company.lower() or evidence.same_company(company, r[2])]


def refresh_if_old():
    """Called on page views: once a day, download fresh lists in the background, without a redeploy.

    Render's free server sleeps, so a timer would not fire; the first visitor after a day starts it instead.
    Does nothing where the list was never built (your laptop, the tests).
    """
    now = time.time()
    with _lock:
        if _state["running"] or now - _state["last_try"] < RETRY or not DB.exists() or now - DB.stat().st_mtime < MAX_AGE:
            return None
        _state.update(running=True, last_try=now)
    worker = threading.Thread(target=_refresh, daemon=True)
    worker.start()
    return worker


def _refresh():
    import netlists
    try:
        for name, job in (("network list", update), ("tunnel lists", netlists.update), ("startups", companies.add_startups), ("company DNS", companies.update_dns),
                          ("office lines", office_hosts.run)):
            try:
                print(f"daily update, {name}: {job() or 'done'}", flush=True)
            except Exception as e:  # keep yesterday's data; a visitor must never see this
                print(f"daily update, {name} failed: {e!r}", flush=True)
    finally:
        _state["running"] = False


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--country", default="IN")
    p.add_argument("--ip")
    p.add_argument("--company")
    a = p.parse_args()
    if not (a.ip or a.company):
        print(f"{update(a.country.upper())} networks -> {DB.name}")
    elif not DB.exists():
        sys.exit("No list yet. Run this first, with no options: networks.py")
    if a.ip:
        print(json.dumps(lookup(a.ip), indent=1))
    if a.company:
        found = ranges_of(a.company)
        for network, asn, org, domain in found:
            print(f"{network:<22} AS{asn:<8} {org} ({domain})")
        print(f"{len(found)} ranges")
