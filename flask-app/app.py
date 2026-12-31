"""Visitor Intelligence Dashboard - a computer networks college project.

Shows what a website can learn about a visitor (with consent):
  server side : IP address, reverse DNS (PTR), IP -> ISP/ASN/location, HTTP headers
  client side : browser fingerprint, WebRTC ICE candidates (VPN leak test)
  combined    : which company the visit may come from, with a confidence and a reason (evidence.py)

app.py     our own pages (this file)         visits.py  look a visit up and turn it into clues
sites.py   other websites that use t.js      store.py   the database

Run:  python app.py   then open http://localhost:5000
"""
import hashlib
import hmac
import ipaddress
import json
import os
import secrets

from flask import Flask, Response, abort, jsonify, redirect, render_template, request, session

import companies
import google_login
import links
import networks
import rdap
import sites
import store
import visits
from web import base_url, client_ip, is_https, rate_limited, read_json, valid_cookie_id

COOKIE, COOKIE_AGE = "vid", store.KEEP_DAYS * 24 * 3600  # first-party visitor ID, set only after consent
MAX_VISITS_A_DAY = 3000  # on our own page, so that nobody can fill the free database


def session_key():
    """Signs the login cookie. Made from the Google secret, so there is one setting less and logins survive a restart."""
    secret = os.environ.get("GOOGLE_CLIENT_SECRET")
    return hmac.new(secret.encode(), b"login cookie", hashlib.sha256).digest() if secret else secrets.token_bytes(32)


app = Flask(__name__)
app.secret_key = session_key()
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")), MAX_CONTENT_LENGTH=100_000)
app.register_blueprint(sites.pages)


# ---- pages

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


@app.get("/privacy")
def privacy():
    return render_template("privacy.html", keep_days=store.KEEP_DAYS, learn_days=store.LEARN_DAYS)


# ---- a visit to our own page

def demo_site(con):
    return store.site_by_key(con, store.DEMO)["id"]


def this_browser(con, site_id):
    return store.find_browser(con, site_id, valid_cookie_id(request.cookies.get(COOKIE)))


@app.post("/collect")
def collect():
    ip = client_ip()
    if rate_limited(ip):  # before the lookups, which are slow and use other people's free services
        abort(429)
    data = read_json(request.get_data(as_text=True))
    if not data:
        abort(400)
    attrs = data.get("attrs") if isinstance(data.get("attrs"), dict) else {}
    if len(json.dumps(attrs)) > 5000:
        attrs = {}
    webrtc_ips = data.get("webrtc_ips") if isinstance(data.get("webrtc_ips"), list) else []
    device = str(data.get("fingerprint") or "")[:64]
    email = str(data.get("email", ""))[:254]
    domain = companies.domain_of(email) if "@" in email else None  # only the company domain is kept, never the address
    link_domain = links.check(data.get("link"), os.environ.get("LINK_SECRET"))

    public_ip, details = visits.look_up(ip, data.get("location"), attrs.get("timezone"))
    details.update(attrs=attrs, webrtc_ips=[str(x)[:100] for x in webrtc_ips[:20]],
                   user_agent=request.headers.get("User-Agent", "")[:500], accept_language=request.headers.get("Accept-Language", "")[:200])

    store.clean_up()
    with store.connect() as con:
        site_id = demo_site(con)
        cookie_id = valid_cookie_id(request.cookies.get(COOKIE))
        if cookie_id and store.was_forgotten(con, site_id, cookie_id):  # "Forget me" was clicked while we were looking things up
            abort(409)
        if store.visits_today(con, site_id) >= MAX_VISITS_A_DAY:
            abort(429)
        cookie_id = cookie_id or secrets.token_urlsafe(16)
        match = None if this_browser(con, site_id) else visits.earlier_browser(con, site_id, attrs)
        browser_id = store.save_browser(con, site_id, cookie_id)
        visit_id = store.save_visit(con, site_id, browser_id, ip, public_ip, details, fingerprint=device, match=match)
        for company, source in ((domain, "email"), (link_domain, "link")):
            if company:
                visits.learn(con, visit_id, browser_id, company, source, public_ip, details["ipinfo"])
        same_device = con.one("SELECT COUNT(*) AS n FROM visits WHERE site_id = ? AND fingerprint = ?", (site_id, device))["n"] if device else 1
        # Built from this browser's own visits only: telling someone what others on their network typed would leak it.
        mine = visits.load(con, site_id, browser_id, use_learned=False)
    response = jsonify(ip=ip, rdns=details["rdns"], ipinfo=details["ipinfo"], visits_by_this_device=same_device, visits_by_this_browser=len(mine),
                       domain=domain, location=details["location"], link_domain=link_domain, recognised_without_cookie=bool(match),
                       can_sign_in=google_login.enabled(), company={k: mine[0]["evidence"][k] for k in ("company", "level", "reasons", "conflict", "ranking")})
    response.set_cookie(COOKIE, cookie_id, max_age=COOKIE_AGE, httponly=True, samesite="Lax", secure=is_https())
    return response


@app.post("/forget")
def forget():
    with store.connect() as con:
        site_id = demo_site(con)
        cookie_id = valid_cookie_id(request.cookies.get(COOKIE))
        if cookie_id:
            store.remember_forgotten(con, site_id, cookie_id)
        browser_id = this_browser(con, site_id)
        if browser_id:
            ips = store.forget_browser(con, browser_id)
            rdap.forget(con, {ip for ip in ips if visits.is_public(ip)})  # cached answers are filed by IP
    response = Response(status=204)
    response.delete_cookie(COOKIE)
    return response


# ---- what the visitor tells us about their company

@app.get("/me")
def me():
    """This browser's own latest visit, and a way to confirm the company."""
    with store.connect() as con:
        site_id = demo_site(con)
        browser_id = this_browser(con, site_id)
        mine = visits.load(con, site_id, browser_id, use_learned=False) if browser_id else []
    if not mine:
        return redirect("/")
    return render_template("me.html", visit=mine[0], can_sign_in=google_login.enabled(), problem=session.pop("problem", None))


@app.post("/me/company")
def name_company():
    name = " ".join(request.form.get("company", "").split())[:80]
    with store.connect() as con:
        site_id = demo_site(con)
        browser_id = this_browser(con, site_id)
        latest = store.visits(con, site_id, browser_id, limit=1) if browser_id else []
        if latest and sum(c.isalnum() for c in name) >= 2:
            store.save_claim(con, latest[0]["id"], browser_id, name, "named")
    return redirect("/me")


@app.get("/login/google")
def login():
    if not google_login.enabled():
        abort(404)
    purpose = "owner" if request.args.get("as") == "owner" else "visitor"
    return redirect(google_login.start(session, purpose, base_url() + "/login/google/callback"))


@app.get("/login/google/callback")
def login_done():
    if not google_login.enabled():
        abort(404)
    back = "/sites" if session.get("google", {}).get("purpose") == "owner" else "/me"
    try:
        purpose, account = google_login.finish(session, request.args, base_url() + "/login/google/callback")
    except google_login.SignInError as e:
        session["problem"] = str(e)
        return redirect(back)
    if purpose == "owner":
        sites.sign_in(account)
    else:
        confirm_company(account)
    return redirect(back)


def confirm_company(account):
    """Only the company is kept from a visitor's sign-in: not the name, the address or the Google ID."""
    with store.connect() as con:
        site_id = demo_site(con)
        browser_id = this_browser(con, site_id)
        latest = store.visits(con, site_id, browser_id, limit=1) if browser_id else []
        if not latest:
            return
        if not account["company"]:
            session["problem"] = "That is a personal account, so it does not show a company. You can type the name below."
            return
        visit, ip = latest[0], client_ip()
        same_line = store.line_of(ip) == store.line_of(visit["ip"])  # signed in from another network: that says nothing about the first address
        visits.learn(con, visit["id"], browser_id, account["company"], account["source"], visit["public_ip"] if same_line else "", visit["ipinfo"])


# ---- our dashboard

@app.get("/dashboard")
def dashboard():
    # Visitor data is personal. With DASHBOARD_PASSWORD set (Render) require it via HTTP Basic auth (any username);
    # otherwise only the machine running the server may view it.
    # ngrok connects from 127.0.0.1 but adds X-Forwarded-For, so a forwarded request is never "local".
    password = os.environ.get("DASHBOARD_PASSWORD")
    if password:
        given = (request.authorization.password or "") if request.authorization else ""
        if not hmac.compare_digest(given.encode(), password.encode()):
            if given and rate_limited(client_ip(), 10, "password "):
                abort(429)
            return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="dashboard"'})
    elif "X-Forwarded-For" in request.headers or not ipaddress.ip_address(request.remote_addr).is_loopback:
        abort(403)
    return render_template("dashboard.html", visits=load_visits())


def load_visits():
    """Every visit to our own page, newest first, with its flags and the combined company answer."""
    with store.connect() as con:
        rows = visits.load(con, demo_site(con))
    devices, browsers = {}, {}
    for v in rows:
        devices[v["fingerprint"]] = devices.get(v["fingerprint"], 0) + 1
        browsers[v["browser_id"]] = browsers.get(v["browser_id"], 0) + 1
    for v in rows:
        # A public WebRTC IP that differs from the HTTP IP means the real IP leaked past a VPN/proxy.
        v["leak"] = [x for x in v["webrtc_ips"] if x not in (v["ip"], v["public_ip"]) and visits.is_public(x)]
        v["device_visits"] = devices[v["fingerprint"]] if v["fingerprint"] else 1  # no fingerprint: can't be linked
        v["browser_visits"] = browsers[v["browser_id"]]
        loc, info = v["location"], v["ipinfo"]
        v["near_office"] = visits.nearby_office(loc)
        v["ip_km"] = (visits.km(loc["lat"], loc["lon"], info["lat"], info["lon"])
                      if loc and info.get("lat") is not None and info.get("lon") is not None else None)
    return rows


if __name__ == "__main__":
    # host 0.0.0.0 so classmates on the same Wi-Fi can visit http://<your-LAN-IP>:5000
    app.run(host="0.0.0.0", port=5000, debug=False)
