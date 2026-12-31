"""Addresses that belong to a VPN, a datacentre, Tor, or Apple's Private Relay, so the IP never names an employer.

A small office on an ordinary Airtel or Jio line is what this project looks for. A VPN exit, a cloud server, a Tor
relay or an iCloud Private Relay hop is the opposite: the address says where the tunnel comes out, not where the
visitor works. ip-api already flags many of these; these public lists catch the ones it misses, so we do not pin a
company on someone browsing through a tunnel.

py netlists.py                 download the lists and build netlists.db
py netlists.py --ip 1.2.3.4    say whether an address is a tunnel, and of what kind

Sources (all public, fetched over https):
  VPN and datacentre : github.com/X4BNet/lists_vpn   (ipv4 CIDR lists)
  Tor exit nodes     : github.com/SecOps-Institute/Tor-IP-Addresses
  Private Relay      : mask-api.icloud.com/egress-ip-ranges.csv   (Apple publishes it to identify relay traffic)
"""
import argparse
import ipaddress
import os
import sqlite3
import sys
import threading
import time
import urllib.request
from pathlib import Path

from rdap import ip_key

SOURCES = {
    "vpn": ("https://raw.githubusercontent.com/X4BNet/lists_vpn/main/output/vpn/ipv4.txt", "cidr"),
    "datacenter": ("https://raw.githubusercontent.com/X4BNet/lists_vpn/main/output/datacenter/ipv4.txt", "cidr"),
    "tor": ("https://raw.githubusercontent.com/SecOps-Institute/Tor-IP-Addresses/master/tor-exit-nodes.lst", "ip"),
    "private_relay": ("https://mask-api.icloud.com/egress-ip-ranges.csv", "relay"),
}
DB = Path(__file__).with_name("netlists.db")
MAX_AGE = 24 * 3600
RETRY = 3600
_state = {"running": False, "last_try": 0.0}
_lock = threading.Lock()


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "visitor-dashboard-college-project"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(40_000_000).decode("utf-8", "replace")


def rows(text, shape):
    """Each line -> (version, first ip key, last ip key, kind). Bad lines are skipped."""
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        token = line.split(",")[0].strip() if shape == "relay" else line  # the CSV's first column is the CIDR
        try:
            net = ipaddress.ip_network(token, strict=False) if "/" in token or shape != "ip" else ipaddress.ip_network(token + "/32")
        except ValueError:
            continue
        yield net.version, ip_key(net[0]), ip_key(net[-1])


def build(texts, db=None):
    """texts: {kind: file text}. Builds a fresh database and returns how many ranges it holds."""
    db = Path(db or DB)
    temp = Path(f"{db}.tmp")
    temp.unlink(missing_ok=True)
    con = sqlite3.connect(temp)
    try:
        con.execute("CREATE TABLE ranges (version INTEGER, start TEXT, end TEXT, kind TEXT)")
        for kind, text in texts.items():
            con.executemany("INSERT INTO ranges VALUES (?, ?, ?, ?)", ((v, a, b, kind) for v, a, b in rows(text, SOURCES[kind][1])))
        con.execute("CREATE INDEX ranges_by_start ON ranges (version, start)")
        con.commit()
        count = con.execute("SELECT COUNT(*) FROM ranges").fetchone()[0]
    finally:
        con.close()
    if not count:
        temp.unlink()
        raise ValueError("no ranges in the downloaded lists")
    os.replace(temp, db)
    return count


def update():
    texts = {}
    for kind, (url, _) in SOURCES.items():
        try:
            texts[kind] = fetch(url)
        except OSError as e:
            print(f"netlists: {kind} not fetched: {e!r}", flush=True)  # one missing list must not lose the others
    if not texts:
        raise OSError("no lists could be downloaded")
    return build(texts)


def _open():
    return sqlite3.connect(f"{DB.resolve().as_uri()}?mode=ro", uri=True)


def lookup(ip):
    """-> 'vpn' | 'datacenter' | 'tor' | 'private_relay' | None. A tunnel's kind, or None for an ordinary address."""
    if not DB.exists():
        return None
    try:
        key, version = ip_key(ip), ipaddress.ip_address(ip).version
    except ValueError:
        return None
    con = _open()
    try:
        row = con.execute("SELECT end, kind FROM ranges WHERE version = ? AND start <= ? ORDER BY start DESC LIMIT 1", (version, key)).fetchone()
    finally:
        con.close()
    return row[1] if row and row[0] >= key else None


def refresh_if_old():
    """Like networks.refresh_if_old: the first visitor after a day rebuilds the lists in the background."""
    now = time.time()
    with _lock:
        if _state["running"] or now - _state["last_try"] < RETRY or (DB.exists() and now - DB.stat().st_mtime < MAX_AGE):
            return None
        _state.update(running=True, last_try=now)
    worker = threading.Thread(target=_refresh, daemon=True)
    worker.start()
    return worker


def _refresh():
    try:
        print(f"daily update, tunnel lists: {update()} ranges", flush=True)
    except Exception as e:
        print(f"daily update, tunnel lists failed: {e!r}", flush=True)
    finally:
        _state["running"] = False


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ip")
    a = p.parse_args()
    if a.ip:
        if not DB.exists():
            sys.exit("No lists yet. Run this first, with no options: netlists.py")
        print(lookup(a.ip) or "not a known tunnel")
    else:
        print(f"{update()} ranges -> {DB.name}")
