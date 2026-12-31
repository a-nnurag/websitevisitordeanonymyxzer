"""One visit: look everything up, store it, and turn it into clues about the company.

look_up()        what the network says about an address (ISP, reverse DNS, who holds the IP block, ...)
company_clues()  the clues for one visit, which evidence.py combines into a ranking

Clues are worked out when a visit is shown, not stored, so a better rule also improves the visits already collected.
"""
import csv
import ipaddress
import json
import math
import re
import socket
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as LookupTimeout
from datetime import datetime
from pathlib import Path

import companies
import evidence
import fingerprint
import netlists
import networks
import office
import prefix2org
import rdap
import store

OFFICES = Path(__file__).with_name("offices.csv")  # optional, hand-written: name,lat,lon
POOL = ThreadPoolExecutor(12)  # lookups for one visit run side by side
PLACES = ThreadPoolExecutor(6)  # apart from the others, so slow DNS cannot lose a location that someone shared
WAIT = 9  # seconds: a slow DNS server must not hold the page up


# ---- lookups

def reverse_dns(ip):
    """PTR lookup: IP -> hostname (e.g. 1.2.3.4 -> abts-north-1-2-3-4.airtelbroadband.in)."""
    try:
        return socket.gethostbyaddr(ip)[0]
    except OSError:
        return None


def forward_confirmed(host, ip):
    """Anyone can point their IP's PTR record at someone else's name; only the name's owner can point it back."""
    try:
        return ipaddress.ip_address(ip) in {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, None)}
    except (OSError, ValueError, UnicodeError):
        return False


def confirmed_reverse_dns(ip):
    host = reverse_dns(ip)
    return host, bool(host) and forward_confirmed(host, ip)


def ip_info(ip):
    """IP -> country/city/ISP/org/ASN, plus proxy/hosting flags, via the free ip-api.com service.
    Private/loopback IPs (local testing) look up the server's own public IP instead."""
    public = ipaddress.ip_address(ip).is_global
    url = f"http://ip-api.com/json/{ip if public else ''}?fields=status,message,query,country,regionName,city,district,zip,lat,lon,isp,org,as,mobile,proxy,hosting"
    try:
        with urllib.request.urlopen(url, timeout=4) as r:
            info = json.load(r)
    except Exception as e:  # network down / rate-limited: the visit is still saved
        return {"error": str(e)}
    if not public:
        info["note"] = f"{ip} is a private/local address, so this is your network's public IP instead"
    return info


def reverse_geocode(lat, lon):
    """Coordinates -> nearest street address via OpenStreetMap Nominatim."""
    # shortcut: no throttle or cache; Nominatim allows 1 request/second, add both if visits arrive faster
    req = urllib.request.Request(f"https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat={lat}&lon={lon}",
                                 headers={"User-Agent": "visitor-dashboard-college-project"})
    try:
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r).get("display_name")
    except (OSError, ValueError):
        return None


def valid_location(loc):
    """Check the browser's fix and add its likely source; None if not shared or malformed."""
    try:
        lat, lon, accuracy = (float(loc[k]) for k in ("lat", "lon", "accuracy"))
    except (TypeError, KeyError, ValueError, OverflowError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= accuracy < 1e8):  # NaN fails these too
        return None
    # The browser never says which sensor it used, so this is inferred from the accuracy radius.
    source = "likely GPS" if accuracy < 30 else "likely Wi-Fi positioning" if accuracy < 300 else "likely cell tower / coarse"
    return {"lat": lat, "lon": lon, "accuracy": round(accuracy), "source": source, "address": None}


def km(lat1, lon1, lat2, lon2):
    """Haversine distance."""
    a, b, c, d = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def nearby_office(loc):
    """Name of an office the fix falls in; coarse fixes (over 500 m) are too vague to say."""
    if not loc or loc["accuracy"] > 500 or not OFFICES.exists():
        return None
    with OFFICES.open(encoding="utf-8-sig", newline="") as f:
        for office in csv.DictReader(f):
            if km(loc["lat"], loc["lon"], float(office["lat"]), float(office["lon"])) * 1000 <= max(200, loc["accuracy"]):
                return office["name"]


def companies_near(lat, lon, metres):
    """Names in our companies table within this distance, nearest first."""
    up = metres / 111_000
    side = up / max(0.1, math.cos(math.radians(lat)))
    with store.connect() as con:
        rows = store.companies_in_box(con, lat - up, lat + up, lon - side, lon + side)
    near = sorted((km(lat, lon, r["lat"], r["lon"]) * 1000, r["name"]) for r in rows)
    return [name for distance, name in near if distance <= metres]


def is_public(ip):
    try:
        return ipaddress.ip_address(ip).is_global
    except ValueError:
        return False  # e.g. mDNS names like abcd.local


def shared_network(info):
    """Datacentre, VPN, Tor, Private Relay and mobile addresses say nothing about an employer. When the lookup failed we cannot tell: see unsure()."""
    return any(info.get(k) for k in ("hosting", "proxy", "mobile", "tunnel"))


def unsure(info):
    return bool(info.get("error"))


NAMES_URL = "https://internetdb.shodan.io/"


def names_on_line(ip):
    """Hostnames that Shodan has seen on this address, such as erp.acme.in, and that still point to it.
    Its answer also lists open ports and weak spots: we drop those unread. Free for projects that are not commercial."""
    request = urllib.request.Request(NAMES_URL + ip, headers={"User-Agent": "visitor-dashboard-college-project"})
    try:
        with urllib.request.urlopen(request, timeout=4) as r:
            names = json.loads(r.read(1_000_000)).get("hostnames") or []
    except (OSError, ValueError, AttributeError):  # 404: it knows nothing about this address
        return []
    names = [n.lower().rstrip(".") for n in names if isinstance(n, str) and evidence.is_domain(n)][:5]
    return [n for n in names if forward_confirmed(n, ip)]


def look_up(ip, location=None, zone=None):
    """Everything we can find out about an address and, if shared, a location. -> (public ip, details)"""
    jobs = {"rdns": (POOL.submit(confirmed_reverse_dns, ip), (None, False)),
            "ipinfo": (POOL.submit(ip_info, ip), {"error": "lookup timed out"})}
    found, deadline = {"looked_up_at": store.now()}, time.monotonic() + WAIT
    found["location"], found["office"] = look_up_place(location, zone)
    for name, (job, if_late) in jobs.items():
        try:
            found[name] = job.result(timeout=max(0, deadline - time.monotonic()))
        except LookupTimeout:
            found[name] = if_late
    found["rdns"], found["rdns_ok"] = found["rdns"]
    public_ip = found["ipinfo"].get("query") or ip
    if is_public(public_ip) and (kind := netlists.lookup(public_ip)):  # a VPN, cloud, Tor or Private Relay address is not an office line
        found["ipinfo"]["tunnel"] = kind
    found.update(prefix2org=None, network=None, rdap=None, hostnames=[])
    if not shared_network(found["ipinfo"]) and is_public(public_ip):
        found["hostnames"] = names_on_line(public_ip)
        found["prefix2org"] = prefix2org.lookup(public_ip)
        found["network"] = networks.lookup(public_ip)
        with store.connect() as con:
            found["rdap"] = rdap.lookup(con, public_ip) or None
    return public_ip, found


def look_up_place(location, zone):
    """Check a shared location, and find its street address and the office there. -> (location, office)"""
    place = valid_location(location)
    if not place:
        return None, None
    address = PLACES.submit(reverse_geocode, place["lat"], place["lon"])
    at_office = PLACES.submit(office.lookup, location, zone, nearby_office, companies_near)
    wait([address, at_office], timeout=WAIT)
    place["address"] = address.result() if address.done() else None  # the point is kept even without its address
    return place, at_office.result() if at_office.done() else None


def places(rows):
    """Set v["place"]: the location shared on this visit, or by the same browser within an hour of it. None if there is none.
    v["place_minutes"] says how far apart the two are."""
    shared = {}
    for v in rows:
        if v["location"]:
            shared.setdefault(v["browser_id"], []).append((datetime.fromisoformat(v["time"]), v["location"]))
    for v in rows:
        then = datetime.fromisoformat(v["time"])
        near = [(abs((then - when).total_seconds()) / 60, place) for when, place in shared.get(v["browser_id"], [])]
        minutes, place = min(near, key=lambda n: n[0], default=(None, None))
        if v["location"]:
            minutes, place = 0, v["location"]
        v["place"], v["place_minutes"] = (place, round(minutes)) if place and minutes <= 60 else (None, None)


def earlier_browser(con, site_id, attrs):
    """No cookie: does this fingerprint fit exactly one earlier browser? -> (browser id, number of changes) or None.
    Compares each browser's last two visits, as FP-STALKER does."""
    known = {}
    for v in store.visits(con, site_id, limit=2000):
        if len(known.setdefault(v["browser_id"], [])) < 2:
            known[v["browser_id"]].append(v.get("attrs") or {})
    return fingerprint.find(attrs, known)


# ---- clues

def load(con, site_id, browser_id=None, use_learned=True):
    """Visits, newest first, each with v["claims"] and v["evidence"].

    use_learned=False is for pages a visitor sees: what other people on their network typed must not leak to them.
    """
    rows = store.visits(con, site_id, browser_id)
    claims = store.claims_of_site(con, site_id, browser_id)
    places(rows)
    by_visit, by_browser, links, office_days = {}, {}, {}, {}
    for c in claims:
        by_visit.setdefault(c["visit_id"], []).append(c)
        by_browser.setdefault(c["browser_id"], []).append(c)
    for link in store.links_for(con, site_id):
        if use_learned or link["source"] == "hostname":  # hostnames come from public DNS, so anyone may see those
            links.setdefault(link["ip"], []).append(link)
    for v in rows:
        if v["office"] and v["office"]["name"]:
            office_days.setdefault((v["browser_id"], v["office"]["name"]), set()).add(v["time"][:10])
    context = {"claims": by_browser, "links": links, "office_days": office_days,
               "ranges": companies.range_index(store.company_ranges(con)), "domains": store.companies(con, domains_seen(rows))}
    for v in rows:
        v["claims"] = by_visit.get(v["id"], [])
        v["clues"] = company_clues(v, context)
    known = store.companies(con, [c["company"] for v in rows for c in v["clues"] if evidence.is_domain(c["company"])])
    for v in rows:
        clues = [c for c in v.pop("clues") if c["kind"] not in ("rdns", "dns", "hostname", "referrer") or not is_provider(c["company"], known, v["ipinfo"])]
        for c in clues:
            if c["company"] in known and known[c["company"]]["name_from"] != "guess":
                c["name"], c["official"] = known[c["company"]]["name"], known[c["company"]]["name_from"] == "official"
        v["evidence"] = evidence.decide(clues)
        v["evidence"]["known"] = any(c["level"] != "possible" for c in v["evidence"]["ranking"])
        for c in v["evidence"]["ranking"]:
            c["about"] = about(known.get(c["website"]), c["company"])
    return rows


def domains_seen(rows):
    """Every website name around these visits that could be a company in our table."""
    seen = set()
    for v in rows:
        seen.update(parents(v["rdns"]) if v["rdns_ok"] else ())
        seen.update(d for name in v.get("hostnames") or () for d in parents(name))
        seen.update(parents(v["referrer"]))
        seen.add((v["network"] or {}).get("domain") or "")
    return seen


def is_provider(domain, known, ipinfo):
    """Internet providers are in our companies table too, but their customers do not work for them."""
    names = [domain, (known.get(domain) or {}).get("name") or ""]
    if any(evidence.INSTITUTIONS & set(evidence.words(n)) for n in names) or domain.endswith(ACADEMIC):
        return False
    return any(n and (evidence.is_operator(n) or evidence.same_company(n, ipinfo.get("isp"))) for n in names)


def about(company, shown):
    """A short line about a company in our table: 'Acme Foods, Food production, 11-50 people, Noida'."""
    if not company:
        return None
    size = f"{company['size']} people" if company["size"] else None
    other = company["domain"] if shown == company["name"] else company["name"]
    return ", ".join(x for x in (other, company["industry"], size, company["city"]) if x)


def parents(host):
    """'gw.delhi.acme.in' -> ['gw.delhi.acme.in', 'delhi.acme.in', 'acme.in']"""
    parts = (host or "").lower().rstrip(".").split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


def company_clues(v, context):
    """Every clue for one visit. See evidence.py for how they are combined."""
    clues = claim_clues(v, context["claims"].get(v["browser_id"], []))
    if v["office"]:  # from the device, so it also works on mobile data
        clues += office_clues(v, context["office_days"])
    clues += referrer_clues(v, context)
    if not shared_network(v["ipinfo"]):  # otherwise the address says nothing about an employer
        found = ip_clues(v, context)
        if unsure(v["ipinfo"]):  # this may be a VPN or a mobile address
            found = [{**c, "level": "low"} if c["level"] == "medium" else c for c in found]
        clues += found
    return clues


INSIDE = {"intranet", "webmail", "mail", "erp", "owa", "sharepoint", "wiki", "jira", "hrms", "portal", "lms", "moodle", "eoffice"}


def referrer_clues(v, context):
    """They came from a page that mostly staff or students use, such as webmail.acme.in."""
    host = (v["referrer"] or "").lower()
    if host.split(".")[0] not in INSIDE:
        return []
    domain = next((d for d in parents(host)[1:] if d in context["domains"]), None) or academic(host)
    return [evidence.clue(domain, "low", "referrer", f"Came from {host}, which mostly its own people use")] if domain else []


# source of the claim -> (confidence, on this visit, on another visit of the same browser)
CLAIMS = {
    "google": ("verified", "Signed in with a Google account that {} manages", "signed in with a {} account"),
    "google_email": ("high", "Signed in with Google using an email at {}", "signed in with an email at {}"),
    "email": ("high", "Gave an email at {} (unverified)", "gave {}"),
    "link": ("high", "Came through the link sent to {} (may be forwarded)", "used the link for {}"),
    "named": ("medium", "Said they work at {}", "named {}"),
}


def claim_clues(v, all_claims):
    """What this visitor told us now, then what the same browser told us on other visits."""
    clues = []
    for c in v["claims"]:
        level, here, _ = CLAIMS[c["source"]]
        clues.append(evidence.clue(c["company"], level, c["source"], here.format(c["company"])))
    told = {c["company"] for c in v["claims"]}
    for c in reversed(all_claims):  # newest first: people change jobs
        if c["company"] not in told:
            told.add(c["company"])
            level, _, elsewhere = CLAIMS[c["source"]]
            level = "high" if level == "verified" else level  # the browser may be shared
            if not evidence.one_company(told):
                level = "low"  # they named another company more recently
            clues.append(evidence.clue(c["company"], level, "cookie", f"Same browser {elsewhere.format(c['company'])} on another visit"))
    return clues


def office_clues(v, office_days):
    name = v["office"]["name"]
    if not name:
        return [evidence.clue(n, "possible", "office", f"One of {v['office']['count']} organisations around the shared location")
                for n in v["office"]["nearby"]]
    days = len(office_days[(v["browser_id"], name)])
    often = f" on {days} different days" if days > 1 else ""
    return [evidence.clue(name, "medium" if days >= 3 else "low", "office",
                          f"Shared a location at {name} in working hours{often} ({v['office']['source']})")]


ACADEMIC = (".ac.in", ".edu.in", ".res.in")  # only institutions can register these, so they need not be in our table
PROVIDER_NAME = re.compile(r"\d+[.-]\d+[.-]\d+|dynamic|broadband|dsl|pool|ftth|pppoe|dhcp")  # how providers name their customers' lines


def academic(host):
    domain = companies.main_domain(host)
    return domain if domain and domain.endswith(ACADEMIC) else None


def own_network(name, v, context):
    """The address belongs to the visitor's internet provider itself. That says who sells the line, not who uses it, unless the
    'provider' is a university, or a company we know that runs its own network."""
    if not evidence.same_company(name, v["ipinfo"].get("isp")) or evidence.INSTITUTIONS & set(evidence.words(name)):
        return False
    return (v["network"] or {}).get("domain") not in context["domains"]


def ip_clues(v, context):
    clues = []
    add = lambda *a: clues.append(evidence.clue(*a))
    host = (v["rdns"] or "").lower().rstrip(".")
    if v["rdns_ok"]:
        domain = next((d for d in parents(host) if d in context["domains"]), None) or academic(host)
        if domain and PROVIDER_NAME.search(host.removesuffix(domain)) and not domain.endswith(ACADEMIC):
            add(domain, "possible", "rdns", f"The internet line has a name under {domain}, which may only be the provider")
        elif domain:
            add(domain, "medium", "rdns", f"Reverse DNS name {host} belongs to {domain}")
    # RDAP sees blocks too small for Prefix2Org, so it speaks first; they are one kind of evidence (registry records).
    for found, source in ((v["rdap"], "RDAP"), (v["prefix2org"], "Prefix2Org")):
        if found and found.get("holder") and not found["operator"]:
            if own_network(found["holder"], v, context):
                add(found["holder"], "possible", "registry", f"IP block registered to {found['holder']}, which is probably the internet provider ({source})")
            else:
                add(found["holder"], "low" if found.get("below") else "medium", "registry", f"IP block registered to {found['holder']} ({source})")
            break
    links = context["links"].get(store.line_of(v["public_ip"]), [])
    people = [x for x in links if x["source"] != "hostname"]
    someone_else = any(x["browser_id"] != v["browser_id"] for x in people)  # repeating oneself is not a second opinion
    named = list(dict.fromkeys(x["company"] for x in people if x["browser_id"] != v["browser_id"]))
    same = evidence.one_company({x["company"] for x in people})
    if someone_else and same:  # one person can also be at home, where the family shares the line
        sure = len({x["browser_id"] for x in people}) > 1 or any(x["source"] == "google" for x in people)
        add(same, "medium" if sure else "low", "learned", "Another visitor on this IP gave this company")
    else:  # two companies on one address: it isn't one company's
        for company in named[:3]:
            add(company, "possible", "learned", "Another visitor on this IP gave this company, but others gave a different one")
    hosts = [x for x in links if x["source"] == "hostname"]
    hosts += [{"company": d, "hostname": n} for n in v.get("hostnames") or () if n not in {x["hostname"] for x in hosts} and n != host
              and not PROVIDER_NAME.search(n) and (d := next((d for d in parents(n) if d in context["domains"]), None) or academic(n))]
    sharing = sorted({x["company"] for x in hosts})
    if len(sharing) > 1 and not evidence.one_company(sharing):  # usually a software company that runs machines for all of them
        for company in sharing[:3]:
            add(company, "possible", "hostname", f"One of {len(sharing)} organisations with a server on this internet connection")
    elif hosts:
        names = ", ".join(sorted(x["hostname"] for x in hosts)[:3])
        add(hosts[0]["company"], "medium" if len(hosts) > 1 else "low", "hostname", f"On the same internet connection as {names}")
    # Low: a network of one's own is rare for a company, and a small ISP can slip past the name filter.
    if v["network"] and v["network"]["org"] and not v["network"]["operator"] and not own_network(v["network"]["org"], v, context):
        add(v["network"]["org"], "low", "network", f"Runs the network this IP is in (AS{v['network']['asn']})")
    domain = companies.company_for(v["public_ip"], context["ranges"])
    if domain:
        add(domain, "low", "dns", "IP is in a range the company publishes in DNS")
    return clues


def learn(con, visit_id, browser_id, company, source, public_ip, ipinfo):
    """Keep a claim and, on an ordinary connection, remember the IP for the company's next visitor."""
    store.save_claim(con, visit_id, browser_id, company, source)
    if source in ("google", "google_email", "email") and public_ip and not shared_network(ipinfo) and not unsure(ipinfo):
        store.learn_ip(con, public_ip, company, source, browser_id)
    row = companies.company(company) if source == "google" else None
    if row:  # Google confirmed that an organisation runs this domain, so it is a company and not a person's own site
        store.save_companies(con, [row], "visitor")
