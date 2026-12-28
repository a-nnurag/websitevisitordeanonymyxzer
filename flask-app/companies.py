"""Company list -> the IP ranges those companies publish in DNS, for the dashboard.

py companies.py                 add YC's 2026 Indian startups, then look up every domain in companies.txt
py companies.py data.csv ...    also import CSVs (MCA data from data.gov.in, or any dataset with website/email columns)
After that it also updates the network owner list (networks.py) and, on Render, the Prefix2Org data (prefix2org.py).
Add your own domains (e.g. your college's) to companies.txt, one per line.
"""
import csv
import ipaddress
import json
import os
import re
import socket
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

LIST = Path(__file__).with_name("companies.txt")
RANGES = Path(__file__).with_name("company_ranges.json")
YC_URL = "https://yc-oss.github.io/api/companies/all.json"
FREE_MAIL = {"gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "outlook.com", "hotmail.com", "live.com",
             "rediffmail.com", "icloud.com", "protonmail.com", "proton.me", "aol.com", "zoho.com"}


def domain_of(value):
    """'https://www.Acme.com/x' or 'priya@acme.com' -> 'acme.com'; None for junk and free mail providers."""
    value = (value or "").strip().lower()
    try:
        host = value.rsplit("@", 1)[1] if "@" in value else urlparse(value if "//" in value else "//" + value).hostname
    except ValueError:
        return None
    host = (host or "").removeprefix("www.")
    ok = re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", host)
    return host if ok and host not in FREE_MAIL else None


def yc_domains():
    with urllib.request.urlopen(YC_URL, timeout=60) as r:
        companies = json.load(r)
    return {domain_of(c.get("website")) for c in companies
            if "2026" in c["batch"] and "India" in (c["all_locations"] or "")} - {None}


def csv_domains(path):
    """A row's website/domain column wins; otherwise its email column."""
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        columns = [c for keys in (("website", "domain"), ("email",))
                   for c in reader.fieldnames or [] if any(k in c.lower() for k in keys)]
        if not columns:
            sys.exit(f"{path}: no website, domain or email column, so there is nothing to look up")
        return {next((d for d in (domain_of(row[c]) for c in columns) if d), None) for row in reader} - {None}


def parse_range(text):
    """CIDR or address -> network string; None if invalid, private, or too wide to mean one company."""
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError:
        return None
    return str(net) if net.is_global and net.prefixlen >= (16 if net.version == 4 else 32) else None


def company_ranges(domain):
    found = []
    for host in ("vpn", "mail", "remote", "gateway"):
        try:
            found.append(socket.gethostbyname(f"{host}.{domain}"))
        except (OSError, UnicodeError):
            pass  # that hostname doesn't exist
    try:
        with urllib.request.urlopen(f"https://dns.google/resolve?name={domain}&type=TXT", timeout=4) as r:
            for answer in json.load(r).get("Answer", []):
                record = answer["data"].replace('" "', "")  # long records arrive in quoted chunks
                if "v=spf1" in record:
                    found += re.findall(r"ip[46]:([0-9a-fA-F.:/]+)", record)
    except (OSError, ValueError) as e:
        print(f"{domain}: SPF lookup failed: {e}")
    return sorted({parse_range(x) for x in found} - {None})


def company_for(ip, table):
    """Domains whose published ranges contain ip (several means a shared provider, so no answer)."""
    addr = ipaddress.ip_address(ip)
    hits = [d for d, nets in table.items() if any(addr in ipaddress.ip_network(n) for n in nets)]
    return hits[0] if len(hits) == 1 else None


def load_ranges():
    return json.loads(RANGES.read_text(encoding="utf-8")) if RANGES.exists() else {}


def load_domains():
    return set(LIST.read_text(encoding="utf-8").split()) if LIST.exists() else set()


def main(csv_paths):
    old = LIST.read_text(encoding="utf-8").split() if LIST.exists() else []
    domains = {domain_of(x) for x in old} - {None}
    for path in csv_paths:
        domains |= csv_domains(path)
    try:
        domains |= yc_domains()
    except (OSError, ValueError) as e:
        print(f"YC list not fetched: {e}")
    domains = sorted(domains)
    LIST.write_text("\n".join(domains) + "\n", encoding="utf-8")
    with ThreadPoolExecutor(16) as ex:
        table = {d: nets for d, nets in zip(domains, ex.map(company_ranges, domains)) if nets}
    RANGES.write_text(json.dumps(table, indent=1), encoding="utf-8")
    print(f"{len(domains)} domains in {LIST.name}; {len(table)} publish usable ranges -> {RANGES.name}")


def update_other_lists():
    """One command refreshes everything, so Render's build command never has to change. A failed list never stops a deploy."""
    import networks  # here, because these modules import this one
    import office_hosts
    import prefix2org
    jobs = [("network owners", networks.update)]
    if os.environ.get("RENDER"):  # over 100 MB, so not on every run on a laptop: use prefix2org.py --latest there
        jobs.append(("Prefix2Org", lambda: prefix2org.build_latest(rir="APNIC")))
    jobs.append(("office lines", lambda: office_hosts.run(limit=20, seconds=90)))  # a few now, the rest in the daily update
    for name, job in jobs:
        try:
            print(f"{name}: {job()}")
        except Exception as e:
            print(f"{name} not updated: {e!r}")


if __name__ == "__main__":
    main(sys.argv[1:])
    update_other_lists()
