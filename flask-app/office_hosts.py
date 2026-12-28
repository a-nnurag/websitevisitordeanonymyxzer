"""The office trick: find small offices that have no IP block of their own.

A small office often runs one machine that staff reach from outside, such as erp.acme.in. If that name points to an ordinary
Airtel or Jio line, the line is probably the office's own, and everyone browsing from the office shares its address.

1. names_of()   the company's hostnames, from public certificate logs (crt.sh, or Cert Spotter when crt.sh is down)
2. addresses()  where they point, by normal DNS
3. on_a_line()  drop the ones on hosting companies and clouds; what is left is an office line
4. run()        save them; visits.py compares every visitor with the list

It reads public records only. It never connects to the company's machines.

python3 office_hosts.py --domain acme.in      show the steps for one company, save nothing
python3 office_hosts.py                       check the next companies in companies.txt
python3 office_hosts.py --report              how many companies have an office line
"""
import argparse
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import companies
import store

CRT_SH = "https://crt.sh/?output=json&exclude=expired&q={}"
CERT_SPOTTER = "https://api.certspotter.com/v1/issuances?include_subdomains=true&expand=dns_names&domain={}"
IP_API = "http://ip-api.com/batch?fields=query,status,isp,org,as,mobile,proxy,hosting"
GUESSES = ("vpn", "remote", "erp", "mail", "gateway", "office", "cctv", "nas")
MAX_NAMES = 80       # ip-api takes 100 addresses at once
RECHECK_DAYS = 25    # offices change provider
KEEP_DAYS = 35       # a little longer, so an entry does not vanish while it waits for its next check
PAUSE = 4            # seconds between companies: ip-api allows 15 batches a minute
# ip-api's own "hosting" flag misses some, mostly Indian, hosting companies.
HOSTED = re.compile(r"amazon|aws|google|microsoft|azure|cloud|akamai|fastly|shopify|godaddy|hosting|host\b|hostinger|bigrock|digitalocean"
                    r"|linode|ovh|hetzner|zoho|data ?cent|ctrl ?s|netmagic|e2e|esds|web ?werks|nxtgen|oracle|salesforce|squarespace|wix", re.I)


def get_json(url, data=None, timeout=20):
    request = urllib.request.Request(url, data=data, headers={"User-Agent": "visitor-dashboard-college-project"})
    with urllib.request.urlopen(request, timeout=timeout) as r:
        return json.loads(r.read(20_000_000))


def names_of(domain):
    """Hostnames under the domain that ever had a certificate, plus a few usual names. None if both logs are unavailable."""
    query = urllib.parse.quote
    sources = ((CRT_SH.format(query(f"%.{domain}")), lambda row: row["name_value"].split("\n")),
               (CERT_SPOTTER.format(query(domain)), lambda row: row["dns_names"]))
    for url, names in sources:
        try:
            found = {n.strip().lower() for row in get_json(url) for n in names(row)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # crt.sh is often overloaded
        found = {n for n in found if n.endswith("." + domain) and "*" not in n}
        guesses = {f"{g}.{domain}" for g in GUESSES}
        return sorted(guesses) + sorted(found - guesses, key=lambda n: (n.count("."), n))[:MAX_NAMES - len(guesses)]
    return None


def address(name):
    try:
        return socket.gethostbyname(name)
    except (OSError, UnicodeError):
        return None


def addresses(names):
    """-> [(ip, hostname)] for the names that exist and are public."""
    with ThreadPoolExecutor(16) as pool:
        return [(ip, name) for ip, name in zip(pool.map(address, names), names) if ip and companies.parse_range(ip)]


def on_a_line(pairs):
    """Keep the hostnames on an ordinary internet line. Needs ip-api, so it raises OSError when that is down."""
    if not pairs:
        return []
    ips = sorted({ip for ip, _ in pairs})[:100]
    lines = set()
    for info in get_json(IP_API, json.dumps(ips).encode()):
        owner = " ".join(str(info.get(k) or "") for k in ("isp", "org", "as"))
        if info.get("status") == "success" and not (info["hosting"] or info["proxy"] or info["mobile"]) and not HOSTED.search(owner):
            lines.add(info["query"])
    return [(ip, name) for ip, name in pairs if ip in lines]


def due(con):
    """Companies never checked come first, then the ones checked longest ago."""
    checked = {r["domain"]: r["checked_at"] for r in store.office_checks(con)}
    waiting = [d for d in companies.load_domains() if checked.get(d, "") < store.in_days(-RECHECK_DAYS)]
    return sorted(waiting, key=lambda d: (checked.get(d, ""), d))


def run(limit=100, seconds=600):
    """Check the next companies and save what is found. Stops early when the free services say no."""
    began, done, offices, failures = time.monotonic(), 0, 0, 0
    with store.connect() as con:
        waiting = due(con)
    for domain in waiting[:limit]:
        if time.monotonic() - began > seconds or failures >= 3:
            break
        if done or failures:
            time.sleep(PAUSE)
        try:
            names = names_of(domain)
            found = on_a_line(addresses(names)) if names is not None else None
        except (OSError, ValueError, KeyError, TypeError):
            found = None
        if found is None:
            failures += 1  # not saved, so it is tried again next time
            continue
        failures = 0
        with store.connect() as con:
            store.save_office_check(con, domain, len(names), found, KEEP_DAYS)
        done += 1
        offices += bool(found)
    return f"{done} companies checked, {offices} with an office line, {len(waiting) - done} still waiting"


def report():
    with store.connect() as con:
        checks = store.office_checks(con)
    found = sum(1 for c in checks if c["office_ips"])
    share = f" ({found / len(checks):.0%})" if checks else ""
    return f"{len(checks)} companies checked, {found} have an office line{share}"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--domain")
    p.add_argument("--report", action="store_true")
    p.add_argument("--limit", type=int, default=100)
    a = p.parse_args()
    if a.report:
        print(report())
    elif a.domain:
        names = names_of(a.domain.lower())
        if names is None:
            raise SystemExit("Both certificate logs are unavailable. Try again in a few minutes.")
        pairs = addresses(names)
        kept = on_a_line(pairs)
        print(f"{len(names)} names tried, {len(pairs)} exist")
        for ip, name in pairs:
            print(f"  {name:<40} {ip:<16} {'office line' if (ip, name) in kept else 'hosted, ignored'}")
    else:
        print(run(limit=a.limit))
