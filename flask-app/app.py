"""Visitor Intelligence Dashboard - a computer networks college project.

Shows what a website can learn about a visitor (with consent):
  server side : IP address, reverse DNS (PTR), IP -> ISP/ASN/location, HTTP headers
  client side : browser fingerprint, WebRTC ICE candidates (VPN leak test)
  combined    : which company the visit may come from, with a confidence and a reason (evidence.py)
Run:  python app.py   then open http://localhost:5000
"""
import csv
import hmac
import ipaddress
import json
import math
import os
import re
import secrets
import socket
import sqlite3
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as LookupTimeout
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, Response, abort, jsonify, render_template, request

import companies
import evidence
import fingerprint
import links
import networks
import office
import prefix2org
import rdap

DB = Path(__file__).with_name("visits.db")
OFFICES = Path(__file__).with_name("offices.csv")  # optional, hand-written: name,lat,lon
COOKIE, COOKIE_AGE = "vid", 90 * 24 * 3600  # first-party visitor ID, set only after consent
RATE_LIMIT = 30  # /collect posts per minute per IP, same as the Node app
POOL = ThreadPoolExecutor(8)  # lookups for one visit run side by side
app = Flask(__name__)


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS visits (
        id INTEGER PRIMARY KEY, time TEXT, ip TEXT, rdns TEXT, ipinfo TEXT,
        user_agent TEXT, accept_language TEXT, fingerprint TEXT, attrs TEXT, webrtc_ips TEXT)""")
    have = [c[1] for c in con.execute("PRAGMA table_info(visits)")]
    for column in ("domain", "location", "visitor_id", "link_domain", "rdns_ok", "rdap", "prefix2org", "network", "office", "fp_match"):  # databases made before these features
        if column not in have:
            con.execute(f"ALTER TABLE visits ADD COLUMN {column} TEXT")
    return con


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
    url = f"http://ip-api.com/json/{ip if public else ''}?fields=status,message,query,country,regionName,city,lat,lon,isp,org,as,mobile,proxy,hosting"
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


def device_location(loc):
    """Validate the browser's fix and add its likely source and address; None if not shared or malformed."""
    try:
        lat, lon, accuracy = (float(loc[k]) for k in ("lat", "lon", "accuracy"))
    except (TypeError, KeyError, ValueError, OverflowError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= accuracy < 1e8):  # NaN fails these too
        return None
    # The browser never says which sensor it used, so this is inferred from the accuracy radius.
    source = "likely GPS" if accuracy < 30 else "likely Wi-Fi positioning" if accuracy < 300 else "likely cell tower / coarse"
    return {"lat": lat, "lon": lon, "accuracy": round(accuracy), "source": source, "address": reverse_geocode(lat, lon)}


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


def parse_ip(text):
    try:
        ip = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def client_ip():
    """Direct peer IP, or the real visitor when the request comes through Render or the local ngrok tunnel."""
    ip = request.remote_addr
    if os.environ.get("BEHIND_PROXY"):
        # Render has several hops (its edge plus internal 10.x proxies), so counting hops can land on a private address.
        # Prefer the edge's own header, then the rightmost public X-Forwarded-For entry (visitors can add fake ones on
        # the left). Only safe where the edge sets these headers: never set BEHIND_PROXY on a directly exposed server.
        h = request.headers
        hops = [h.get("CF-Connecting-IP", ""), h.get("True-Client-IP", ""), *reversed(h.get("X-Forwarded-For", "").split(","))]
        return next((str(a) for a in map(parse_ip, hops) if a and a.is_global), ip)
    fwd = request.headers.get("X-Forwarded-For")
    if fwd and ipaddress.ip_address(ip).is_loopback:  # only trust the header from our own tunnel
        try:
            return str(ipaddress.ip_address(fwd.split(",")[-1].strip()))
        except ValueError:
            pass
    return ip


hits = {}  # ip -> posts in the current minute


def rate_limited(ip):
    # shortcut: per-process fixed window, fine for one gunicorn worker; use a shared store to scale out
    minute = int(time.monotonic() // 60)
    if hits.get("minute") != minute:
        hits.clear()
        hits["minute"] = minute
    hits[ip] = hits.get(ip, 0) + 1
    return hits[ip] > RATE_LIMIT


def visitor_cookie():
    """The browser's ID, only if it has the shape we issue (cookies are client-controlled)."""
    value = request.cookies.get(COOKIE, "")
    return value if re.fullmatch(r"[A-Za-z0-9_-]{22}", value) else None


@app.get("/")
def index():
    networks.refresh_if_old()
    return render_template("index.html")


@app.get("/locate")
def locate():
    return render_template("locate.html")  # IP vs GPS/Wi-Fi comparison; runs only on button click + browser permission


@app.get("/history")
def history():
    return render_template("history.html")  # a game with invented people; runs in the browser, sends nothing


@app.post("/collect")
def collect():
    ip = client_ip()
    if rate_limited(ip):  # before the lookups, which are slow and use other people's free services
        abort(429)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400)
    webrtc_ips = data.get("webrtc_ips")
    webrtc_ips = [str(x)[:100] for x in webrtc_ips[:20]] if isinstance(webrtc_ips, list) else []
    email = str(data.get("email", ""))[:254]
    domain = companies.domain_of(email) if "@" in email else None  # only the company domain is kept, never the address
    attrs = data.get("attrs")
    attrs_json = json.dumps(attrs) if isinstance(attrs, dict) else "{}"
    if len(attrs_json) > 5000:  # cutting the text would store broken JSON and crash the dashboard
        attrs_json = "{}"
    jobs = [(POOL.submit(confirmed_reverse_dns, ip), (None, False)), (POOL.submit(ip_info, ip), {"error": "lookup timed out"}),
            (POOL.submit(device_location, data.get("location")), None),
            (POOL.submit(office.lookup, data.get("location"), attrs.get("timezone") if isinstance(attrs, dict) else None, nearby_office), None)]
    lookups, deadline = [], time.monotonic() + 9  # a slow DNS server must not hold the page (or the only worker) up
    for job, missing in jobs:
        try:
            lookups.append(job.result(timeout=max(0, deadline - time.monotonic())))
        except LookupTimeout:
            lookups.append(missing)
    location = lookups[2]
    link_domain = links.check(data.get("link"), os.environ.get("LINK_SECRET"))
    (rdns, rdns_ok), info = lookups[0], lookups[1]
    returning = visitor_cookie()
    visitor_id = returning or secrets.token_urlsafe(16)
    visit = {"time": datetime.now().isoformat(timespec="seconds"), "ip": ip, "rdns": rdns, "rdns_ok": int(rdns_ok),
             "ipinfo": info, "user_agent": request.headers.get("User-Agent", "")[:500],
             "accept_language": request.headers.get("Accept-Language", "")[:200],
             "fingerprint": str(data.get("fingerprint") or "")[:64], "attrs": json.loads(attrs_json), "webrtc_ips": webrtc_ips,
             "domain": domain, "location": location, "visitor_id": visitor_id, "link_domain": link_domain,
             "rdap": None, "prefix2org": None, "network": None, "office": lookups[3], "fp_match": None}
    if not shared_network(info) and _is_public(public_ip(visit)):
        visit["prefix2org"] = prefix2org.lookup(public_ip(visit))
        visit["network"] = networks.lookup(public_ip(visit))
        with db() as con:
            visit["rdap"] = rdap.lookup(con, public_ip(visit)) or None
    with db() as con:
        if not returning:
            visit["fp_match"] = earlier_browser(con, visit["attrs"])
        stored = {k: json.dumps(x) if isinstance(x, (dict, list)) else x for k, x in visit.items()}
        con.execute(f"INSERT INTO visits ({', '.join(stored)}) VALUES ({', '.join('?' * len(stored))})", tuple(stored.values()))
        seen = con.execute("SELECT COUNT(*) FROM visits WHERE fingerprint = ?", (visit["fingerprint"],)).fetchone()[0] if visit["fingerprint"] else 1
        mine = [unpack(r) for r in con.execute("SELECT * FROM visits WHERE visitor_id = ?", (visitor_id,))]
    # Built from this browser's own visits only: telling someone what others on their network typed would leak it.
    context = company_context(mine)
    context["learned"] = {}
    guess = evidence.decide(company_clues(visit, context))
    response = jsonify(ip=ip, rdns=rdns, ipinfo=info, visits_by_this_device=seen, visits_by_this_browser=len(mine),
                       domain=domain, location=location, link_domain=link_domain, recognised_without_cookie=bool(visit["fp_match"]),
                       company={k: guess[k] for k in ("company", "level", "reasons", "conflict", "ranking")})
    https = request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"  # ngrok ends TLS before us
    response.set_cookie(COOKIE, visitor_id, max_age=COOKIE_AGE, httponly=True, samesite="Lax", secure=https)
    return response


def earlier_browser(con, attrs):
    """No cookie: does this fingerprint fit exactly one earlier browser? Compares each browser's last two, as FP-STALKER does."""
    cutoff = (datetime.now() - timedelta(days=90)).isoformat(timespec="seconds")
    known = {}
    for r in con.execute("SELECT visitor_id, attrs FROM visits WHERE visitor_id IS NOT NULL AND time >= ? ORDER BY id DESC LIMIT 2000", (cutoff,)):
        if len(known.setdefault(r["visitor_id"], [])) < 2:
            known[r["visitor_id"]].append(json.loads(r["attrs"]))
    match = fingerprint.find(attrs, known)
    return {"visitor_id": match[0], "changes": match[1]} if match else None


@app.post("/forget")
def forget():
    visitor_id = visitor_cookie()
    if visitor_id:
        with db() as con:
            mine = [unpack(r) for r in con.execute("SELECT * FROM visits WHERE visitor_id = ?", (visitor_id,))]
            rdap.forget(con, {public_ip(v) for v in mine if _is_public(public_ip(v))})  # cached answers are filed by IP
            con.execute("DELETE FROM visits WHERE visitor_id = ?", (visitor_id,))
            con.execute("UPDATE visits SET fp_match = NULL WHERE json_extract(fp_match, '$.visitor_id') = ?", (visitor_id,))
    response = Response(status=204)
    response.delete_cookie(COOKIE)
    return response


def shared_network(info):
    """Datacentre, VPN, mobile or unknown addresses say nothing about an employer."""
    return any(info.get(k) for k in ("hosting", "proxy", "mobile", "error"))


@app.get("/dashboard")
def dashboard():
    # Visitor data is personal. With DASHBOARD_PASSWORD set (Render) require it via HTTP Basic auth (any username);
    # otherwise only the machine running the server may view it.
    # ngrok connects from 127.0.0.1 but adds X-Forwarded-For, so a forwarded request is never "local".
    password = os.environ.get("DASHBOARD_PASSWORD")
    if password:
        given = (request.authorization.password or "") if request.authorization else ""
        if not hmac.compare_digest(given.encode(), password.encode()):
            return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="dashboard"'})
    elif "X-Forwarded-For" in request.headers or not ipaddress.ip_address(request.remote_addr).is_loopback:
        abort(403)
    return render_template("dashboard.html", visits=load_visits())


def load_visits():
    """Every stored visit, newest first, with its flags and the combined company answer."""
    with db() as con:
        rows = [unpack(r) for r in con.execute("SELECT * FROM visits ORDER BY id DESC")]
    context = company_context(rows)
    counts, browser_visits = {}, {}
    for v in rows:
        counts[v["fingerprint"]] = counts.get(v["fingerprint"], 0) + 1
        browser_visits[v["visitor_id"]] = browser_visits.get(v["visitor_id"], 0) + 1
    for v in rows:
        # A public WebRTC IP that differs from the HTTP IP means the real IP leaked past a VPN/proxy.
        known = {v["ip"], v["ipinfo"].get("query")}
        v["leak"] = [x for x in v["webrtc_ips"] if x not in known and _is_public(x)]
        v["device_visits"] = counts[v["fingerprint"]] if v["fingerprint"] else 1  # no fingerprint: can't be linked
        v["browser_visits"] = browser_visits[v["visitor_id"]] if v["visitor_id"] else 0
        loc, info = v["location"], v["ipinfo"]
        v["near_office"] = nearby_office(loc)
        v["ip_km"] = (km(loc["lat"], loc["lon"], info["lat"], info["lon"])
                      if loc and info.get("lat") is not None and info.get("lon") is not None else None)
        v["evidence"] = evidence.decide(company_clues(v, context))
    return rows


def unpack(row):
    v = dict(row)
    for column, empty in (("ipinfo", "{}"), ("attrs", "{}"), ("webrtc_ips", "[]"), ("location", "null"),
                          ("rdap", "null"), ("prefix2org", "null"), ("network", "null"), ("office", "null"), ("fp_match", "null")):
        v[column] = json.loads(v[column] or empty)
    return v


def public_ip(v):
    return v["ipinfo"].get("query") or v["ip"]


def company_context(rows):
    """What other visits teach us. Recent only for IPs, because addresses get reassigned."""
    cutoff = (datetime.now() - timedelta(days=30)).isoformat(timespec="seconds")
    learned, gave, office_days = {}, {}, {}  # public IP -> email domains given from it; cookie ID -> domains that browser ever showed
    for v in rows:
        if v["domain"] and v["time"] >= cutoff and not shared_network(v["ipinfo"]):
            learned.setdefault(public_ip(v), set()).add(v["domain"])
        if v["visitor_id"] and v["office"]:
            office_days.setdefault((v["visitor_id"], v["office"]["name"]), set()).add(v["time"][:10])
        if v["visitor_id"]:
            for kind, domain in (("email", v["domain"]), ("link", v["link_domain"])):
                if domain:
                    gave.setdefault(v["visitor_id"], {}).setdefault(domain, set()).add(kind)
    return {"learned": learned, "gave": gave, "office_days": office_days, "ranges": companies.load_ranges(), "domains": companies.load_domains()}


def company_clues(v, context):
    """Every clue for one visit, strongest first. See evidence.py for how they are combined."""
    clues, ip = [], public_ip(v)
    add = lambda *a: clues.append(evidence.clue(*a))
    if v["link_domain"]:
        add(v["link_domain"], "high", "link", f"Came through the link sent to {v['link_domain']} (may be forwarded)")
    if v["domain"]:
        add(v["domain"], "high", "email", f"Gave an email at {v['domain']} (unverified)")
    for domain, kinds in sorted(context["gave"].get(v["visitor_id"], {}).items()):
        if domain not in (v["domain"], v["link_domain"]):
            how = "gave" if "email" in kinds else "used the link for"
            add(domain, "high", "cookie", f"Same browser {how} {domain} on another visit")
    if v["office"]:  # from the device, so it also works on mobile data
        name = v["office"]["name"]
        days = len(context["office_days"].get((v["visitor_id"], name), ()))
        often = f" on {days} different days" if days > 1 else ""
        add(name, "medium" if days >= 3 else "low", "office", f"Shared a location at {name} in working hours{often} ({v['office']['source']})")
    if shared_network(v["ipinfo"]):
        return clues  # the address says nothing about an employer
    host = (v["rdns"] or "").lower().rstrip(".")
    if v["rdns_ok"]:
        domain = next((".".join(host.split(".")[i:]) for i in range(host.count(".")) if ".".join(host.split(".")[i:]) in context["domains"]), None)
        if domain:
            add(domain, "medium", "rdns", f"Reverse DNS name {host} belongs to {domain}")
    # RDAP sees blocks too small for Prefix2Org, so it speaks first; they are one kind of evidence (registry records).
    for found, source in ((v["rdap"], "RDAP"), (v["prefix2org"], "Prefix2Org")):
        if found and found.get("holder") and not found["operator"]:
            add(found["holder"], "medium", "registry", f"IP block registered to {found['holder']} ({source})")
            break
    names = context["learned"].get(ip, set())
    if len(names) == 1 and not v["domain"]:  # two different domains on one address: it isn't one company's
        add(next(iter(names)), "medium", "learned", "Another visitor on this IP gave an email there")
    # Low: a network of one's own is rare for a company, and a small ISP can slip past the name filter.
    if v["network"] and v["network"]["org"] and not v["network"]["operator"]:
        add(v["network"]["org"], "low", "network", f"Runs the network this IP is in (AS{v['network']['asn']})")
    domain = companies.company_for(ip, context["ranges"])
    if domain:
        add(domain, "low", "dns", "IP is in a range the company publishes in DNS")
    return clues


def _is_public(s):
    try:
        return ipaddress.ip_address(s).is_global
    except ValueError:
        return False  # e.g. mDNS names like abcd.local


if __name__ == "__main__":
    # host 0.0.0.0 so classmates on the same Wi-Fi can visit http://<your-LAN-IP>:5000
    app.run(host="0.0.0.0", port=5000, debug=False)
