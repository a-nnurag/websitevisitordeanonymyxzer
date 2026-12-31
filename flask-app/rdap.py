"""RDAP: ask the regional registry who holds the smallest registered block around an IP (the modern WHOIS).

py rdap.py 49.36.0.1        look one address up and print what we would keep

Registry answers also list staff names, emails and phone numbers. We read past those and never return or store them.
"""
import ipaddress
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

import evidence

BOOTSTRAP = "https://data.iana.org/rdap/ipv{}.json"  # which registry serves which addresses (RFC 9224)
FALLBACK = "https://rdap.org/"
CACHE_DAYS = 30
_services = {}  # ip version -> [(network, base url)]
_pause_until = 0.0


def ip_key(ip):
    """Fixed-width text, so SQLite can compare IPv4 and IPv6 addresses (128 bits don't fit its integers)."""
    return f"{int(ipaddress.ip_address(ip)):032x}"


def get_json(url, timeout=4):
    req = urllib.request.Request(url, headers={"Accept": "application/rdap+json, application/json",
                                               "User-Agent": "visitor-dashboard-college-project"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(1_000_000))


def server_for(ip):
    addr = ipaddress.ip_address(ip)
    if addr.version not in _services:
        try:
            _services[addr.version] = [(ipaddress.ip_network(block), next(u for u in urls if u.startswith("https:")))
                                       for blocks, urls in get_json(BOOTSTRAP.format(addr.version))["services"]
                                       for block in blocks if any(u.startswith("https:") for u in urls)]
        except (OSError, ValueError, KeyError, TypeError):
            return FALLBACK  # not remembered, so the next lookup tries the official list again
    hits = [(net.prefixlen, url) for net, url in _services[addr.version] if addr in net]
    return max(hits)[1].rstrip("/") + "/" if hits else FALLBACK


def _registrant(data):
    """Organisation in the 'registrant' role. Entries marked as a person are skipped."""
    for entity in data.get("entities") or []:
        if "registrant" not in (entity.get("roles") or []):
            continue
        card = {item[0]: item[3] for item in (entity.get("vcardArray") or [None, []])[1] if len(item) > 3}
        if card.get("kind") in ("org", "group") and isinstance(card.get("fn"), str):
            return card["fn"].strip()
    return None


PLACE = re.compile(r"\d|\b(road|marg|nagar|street|floor|plot|sector|near|opp|village|district|colony|tower|phase|block|estate|park)\b", re.I)
CERTAIN = evidence.INSTITUTIONS - {"government", "ministry", "academy"} | {"ltd", "limited", "pvt", "llp"}


def _customer(data):
    """Some providers write themselves in the first line and the customer below: 'National Knowledge Network', then the college.
    Only lines that are surely an organisation: the others can be an address or a person."""
    for remark in data.get("remarks") or []:
        if str(remark.get("title", "")).lower() == "description":
            for line in (remark.get("description") or [])[1:5]:
                name = re.sub(r"^\s*(customer|client|name|org(?:anisation|anization)?)\s*[:=-]\s*", "", str(line), flags=re.I).strip()
                if CERTAIN & set(evidence.words(name)) and len(evidence.words(name)) > 1 and not PLACE.search(name) and not evidence.is_operator(name):
                    return name[:120]
    return None


def _description(data):
    """APNIC (so India too) keeps the holder's name in the first 'description' line."""
    for remark in data.get("remarks") or []:
        if str(remark.get("title", "")).lower() == "description":
            lines = remark.get("description") or []
            return str(lines[0]).strip() if lines else None
    return None


def parse(data, ip):
    """Registry JSON -> only the fields we keep; None if it isn't about this address."""
    try:
        start, end = (ipaddress.ip_address(str(data[k]).split("/")[0]) for k in ("startAddress", "endAddress"))
        if not start <= ipaddress.ip_address(ip) <= end:
            return None
    except (KeyError, ValueError, TypeError):
        return None
    kind = str(data.get("type") or "")
    holder = re.sub(r"\s*,\s*", ", ", _description(data) or _registrant(data) or "")[:120]
    size = int(end) - int(start) + 1
    customer = _customer(data) if evidence.is_operator(holder) and size <= (4096 if start.version == 4 else 2 ** 80) else None
    holder = customer or holder
    if holder and not evidence.looks_like_org(holder) and not evidence.is_operator(holder) \
            and size < (256 if start.version == 4 else 2 ** 80):
        holder = ""  # a tiny block with no organisation word may be one person's home line: don't keep the name
    return {"start": str(start), "end": str(end), "size": size, "holder": holder or None, "below": bool(customer),
            "netname": str(data.get("name") or "")[:60] if holder else None, "type": kind[:40],
            "country": str(data.get("country") or "")[:2] or None, "operator": evidence.is_operator(holder)}


def fetch(ip):
    """Look the address up. {} = the registry has nothing; None = failed, so don't cache."""
    global _pause_until
    if time.monotonic() < _pause_until:
        return None
    try:
        return parse(get_json(f"{server_for(ip)}ip/{ip}"), ip) or {}
    except urllib.error.HTTPError as e:
        if e.code == 429:
            _pause_until = time.monotonic() + 60  # asked too often: leave the registry alone for a minute
        return {} if e.code == 404 else None
    except (OSError, ValueError, TypeError, AttributeError, IndexError):
        return None


def reusable(found):
    """Only a small block held by a non-operator is one organisation throughout. A big or ISP block can contain
    smaller registered blocks, so its answer is true for the address we asked about and no other."""
    return bool(found.get("holder")) and not found["operator"] and found["size"] <= (2 ** 80 if ":" in found["start"] else 256)


def lookup(con, ip):
    """Cached fetch(). con comes from store.connect()."""
    key, now = ip_key(ip), datetime.now()
    cutoff = (now - timedelta(days=CACHE_DAYS)).isoformat(timespec="seconds")
    con.execute("DELETE FROM rdap_cache WHERE saved < ?", (cutoff,))
    hit = con.one("SELECT data FROM rdap_cache WHERE first_ip <= ? AND last_ip >= ? ORDER BY first_ip DESC, last_ip LIMIT 1", (key, key))
    con.commit()  # don't keep the database locked while we wait for the registry
    if hit:
        return json.loads(hit["data"])
    found = fetch(ip)
    if found is None:
        return None
    start, end = (ip_key(found["start"]), ip_key(found["end"])) if reusable(found) else (key, key)
    con.execute("INSERT INTO rdap_cache VALUES (?, ?, ?, ?) ON CONFLICT (first_ip, last_ip) DO UPDATE SET saved = excluded.saved, data = excluded.data",
                (start, end, now.isoformat(timespec="seconds"), json.dumps(found)))
    return found


def forget(con, ips):
    for ip in ips:
        con.execute("DELETE FROM rdap_cache WHERE first_ip <= ? AND last_ip >= ?", (ip_key(ip), ip_key(ip)))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for address in sys.argv[1:]:
        result = fetch(address)
        print(address, json.dumps(result, indent=1) if result is not None else "lookup failed (network, or asked too often)")
