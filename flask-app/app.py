"""Visitor Intelligence Dashboard - a computer networks college project.

Shows what a website can learn about a visitor (with consent):
  server side : IP address, reverse DNS (PTR), IP -> ISP/ASN/location, HTTP headers
  client side : browser fingerprint, WebRTC ICE candidates (VPN leak test)
Run:  python app.py   then open http://localhost:5000
"""
import hmac
import ipaddress
import json
import os
import socket
import sqlite3
import urllib.request
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, abort, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

DB = Path(__file__).with_name("visits.db")
app = Flask(__name__)
if os.environ.get("BEHIND_PROXY"):  # set on Render: trust one proxy hop so remote_addr is the real visitor IP
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS visits (
        id INTEGER PRIMARY KEY, time TEXT, ip TEXT, rdns TEXT, ipinfo TEXT,
        user_agent TEXT, accept_language TEXT, fingerprint TEXT, attrs TEXT, webrtc_ips TEXT)""")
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
    url = f"http://ip-api.com/json/{ip if public else ''}?fields=status,message,query,country,regionName,city,isp,org,as,mobile,proxy,hosting"
    try:
        with urllib.request.urlopen(url, timeout=4) as r:
            info = json.load(r)
    except Exception as e:  # network down / rate-limited: the visit is still saved
        return {"error": str(e)}
    if not public:
        info["note"] = f"{ip} is a private/local address, so this is your network's public IP instead"
    return info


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
    row = (datetime.now().isoformat(timespec="seconds"), ip, reverse_dns(ip), json.dumps(ip_info(ip)),
           request.headers.get("User-Agent", "")[:500], request.headers.get("Accept-Language", "")[:200],
           str(data.get("fingerprint", ""))[:64], json.dumps(data.get("attrs", {}))[:5000], json.dumps(webrtc_ips))
    with db() as con:
        con.execute("INSERT INTO visits (time, ip, rdns, ipinfo, user_agent, accept_language, fingerprint, attrs, webrtc_ips)"
                    " VALUES (?,?,?,?,?,?,?,?,?)", row)
        seen = con.execute("SELECT COUNT(*) FROM visits WHERE fingerprint = ?", (row[6],)).fetchone()[0]
    return jsonify(ip=ip, rdns=row[2], ipinfo=json.loads(row[3]), visits_by_this_device=seen)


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
