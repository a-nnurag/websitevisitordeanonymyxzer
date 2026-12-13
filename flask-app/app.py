"""Visitor Intelligence Dashboard - a computer networks college project.

Shows what a website can learn about a visitor (with consent):
  server side : IP address, reverse DNS (PTR), IP -> ISP/ASN/location, HTTP headers
  client side : browser fingerprint, WebRTC ICE candidates (VPN leak test)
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
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, Response, abort, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

import companies

DB = Path(__file__).with_name("visits.db")
OFFICES = Path(__file__).with_name("offices.csv")  # optional, hand-written: name,lat,lon
COOKIE, COOKIE_AGE = "vid", 90 * 24 * 3600  # first-party visitor ID, set only after consent
app = Flask(__name__)
if os.environ.get("BEHIND_PROXY"):  # set on Render: trust one proxy hop so remote_addr is the real visitor IP
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS visits (
        id INTEGER PRIMARY KEY, time TEXT, ip TEXT, rdns TEXT, ipinfo TEXT,
        user_agent TEXT, accept_language TEXT, fingerprint TEXT, attrs TEXT, webrtc_ips TEXT)""")
    have = [c[1] for c in con.execute("PRAGMA table_info(visits)")]
    for column in ("domain", "location", "visitor_id"):  # databases made before these features
        if column not in have:
            con.execute(f"ALTER TABLE visits ADD COLUMN {column} TEXT")
    return con


def reverse_dns(ip):
    """PTR lookup: IP -> hostname (e.g. 1.2.3.4 -> abts-north-1-2-3-4.airtelbroadband.in)."""
    try:
        return socket.gethostbyaddr(ip)[0]
    except OSError:
        return None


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


def client_ip():
    """Direct peer IP, or the real visitor when the request comes through the local ngrok tunnel."""
    ip = request.remote_addr
    fwd = request.headers.get("X-Forwarded-For")
    if fwd and ipaddress.ip_address(ip).is_loopback:  # only trust the header from our own tunnel
        try:
            return str(ipaddress.ip_address(fwd.split(",")[-1].strip()))
        except ValueError:
            pass
    return ip


def visitor_cookie():
    """The browser's ID, only if it has the shape we issue (cookies are client-controlled)."""
    value = request.cookies.get(COOKIE, "")
    return value if re.fullmatch(r"[A-Za-z0-9_-]{22}", value) else None


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/locate")
def locate():
    return render_template("locate.html")  # IP vs GPS/Wi-Fi comparison; runs only on button click + browser permission


@app.post("/collect")
def collect():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400)
    ip = client_ip()
    webrtc_ips = [str(x)[:100] for x in data.get("webrtc_ips", [])][:20]
    email = str(data.get("email", ""))[:254]
    domain = companies.domain_of(email) if "@" in email else None  # only the company domain is kept, never the address
    attrs = data.get("attrs")
    attrs_json = json.dumps(attrs) if isinstance(attrs, dict) else "{}"
    if len(attrs_json) > 5000:  # cutting the text would store broken JSON and crash the dashboard
        attrs_json = "{}"
    location = device_location(data.get("location"))
    visitor_id = visitor_cookie() or secrets.token_urlsafe(16)
    row = (datetime.now().isoformat(timespec="seconds"), ip, reverse_dns(ip), json.dumps(ip_info(ip)),
           request.headers.get("User-Agent", "")[:500], request.headers.get("Accept-Language", "")[:200],
           str(data.get("fingerprint", ""))[:64], attrs_json, json.dumps(webrtc_ips), domain, json.dumps(location), visitor_id)
    with db() as con:
        con.execute("INSERT INTO visits (time, ip, rdns, ipinfo, user_agent, accept_language, fingerprint, attrs, webrtc_ips, domain, location, visitor_id)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", row)
        seen = con.execute("SELECT COUNT(*) FROM visits WHERE fingerprint = ?", (row[6],)).fetchone()[0]
        by_browser = con.execute("SELECT COUNT(*) FROM visits WHERE visitor_id = ?", (visitor_id,)).fetchone()[0]
    response = jsonify(ip=ip, rdns=row[2], ipinfo=json.loads(row[3]), visits_by_this_device=seen,
                       visits_by_this_browser=by_browser, domain=domain, location=location)
    https = request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"  # ngrok ends TLS before us
    response.set_cookie(COOKIE, visitor_id, max_age=COOKIE_AGE, httponly=True, samesite="Lax", secure=https)
    return response


@app.post("/forget")
def forget():
    visitor_id = visitor_cookie()
    if visitor_id:
        with db() as con:
            con.execute("DELETE FROM visits WHERE visitor_id = ?", (visitor_id,))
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
    with db() as con:
        rows = con.execute("SELECT * FROM visits ORDER BY id DESC").fetchall()
        counts = dict(con.execute("SELECT fingerprint, COUNT(*) FROM visits GROUP BY fingerprint").fetchall())
    ranges = companies.load_ranges()
    # Learned mappings: public IP -> email domains visitors gave from it. Recent only, because addresses get reassigned.
    cutoff = (datetime.now() - timedelta(days=30)).isoformat(timespec="seconds")
    learned = {}
    for r in rows:
        info = json.loads(r["ipinfo"])
        if r["domain"] and r["time"] >= cutoff and not shared_network(info):
            learned.setdefault(info.get("query") or r["ip"], set()).add(r["domain"])
    gave, browser_visits = {}, {}  # cookie ID -> domains it ever gave, and how often it came
    for r in rows:
        if r["visitor_id"]:
            browser_visits[r["visitor_id"]] = browser_visits.get(r["visitor_id"], 0) + 1
            if r["domain"]:
                gave.setdefault(r["visitor_id"], set()).add(r["domain"])
    visits = []
    for r in rows:
        v = dict(r)
        v["ipinfo"] = json.loads(v["ipinfo"])
        v["attrs"] = json.loads(v["attrs"])
        v["webrtc_ips"] = json.loads(v["webrtc_ips"])
        # A public WebRTC IP that differs from the HTTP IP means the real IP leaked past a VPN/proxy.
        known = {v["ip"], v["ipinfo"].get("query")}
        v["leak"] = [x for x in v["webrtc_ips"] if x not in known and _is_public(x)]
        v["device_visits"] = counts.get(v["fingerprint"], 0)
        v["browser_visits"] = browser_visits.get(v["visitor_id"], 0)
        v["known"] = ", ".join(sorted(gave.get(v["visitor_id"], ())))
        loc = json.loads(v["location"] or "null")
        v["location"], v["office"] = loc, nearby_office(loc)
        v["ip_km"] = (km(loc["lat"], loc["lon"], v["ipinfo"]["lat"], v["ipinfo"]["lon"])
                      if loc and v["ipinfo"].get("lat") is not None and v["ipinfo"].get("lon") is not None else None)
        public_ip = v["ipinfo"].get("query") or v["ip"]
        shared = shared_network(v["ipinfo"])
        v["company"] = None if shared else companies.company_for(public_ip, ranges)
        names = learned.get(public_ip, set())  # two different domains on one address: it isn't one company's
        v["learned"] = next(iter(names)) if len(names) == 1 and not shared else None
        visits.append(v)
    return render_template("dashboard.html", visits=visits)


def _is_public(s):
    try:
        return ipaddress.ip_address(s).is_global
    except ValueError:
        return False  # e.g. mDNS names like abcd.local


if __name__ == "__main__":
    # host 0.0.0.0 so classmates on the same Wi-Fi can visit http://<your-LAN-IP>:5000
    app.run(host="0.0.0.0", port=5000, debug=False)
