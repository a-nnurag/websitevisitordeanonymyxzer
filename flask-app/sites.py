"""Other websites that use our script.

An owner signs in with Google, adds a website, and pastes one line into it. static/t.js then asks each visitor, and only
after "Accept" sends their page views here. An owner sees the visits to their own sites only, without IP addresses.

Anyone with a Google account can be an owner, within the limits below. Two settings, both comma separated:
OWNER_EMAILS     our own team. Only their websites may skip the question for invited testers (data-consent="given").
BLOCKED_EMAILS   accounts that may not use this any more.
"""
import os
import secrets
from urllib.parse import urlsplit

from flask import Blueprint, Response, abort, current_app, redirect, render_template, request, session

import companies
import google_login
import links
import rdap
import store
import visits
from web import SCRIPT_LIMIT, base_url, client_ip, rate_limited, read_json, valid_cookie_id

pages = Blueprint("sites", __name__)


MAX_SITES = 5              # per owner
MAX_VISITS_A_DAY = 1000    # per website, so that one busy website cannot fill the free database
MAX_FROM_ONE_IP = 400      # of those, so that one computer cannot use them all up; a whole college can share one address


# ---- owners

def listed(email, setting):
    return (email or "").lower() in {e.strip().lower() for e in os.environ.get(setting, "").split(",") if e.strip()}


def may_own(email):
    return bool(email) and not listed(email, "BLOCKED_EMAILS")


def sign_in(account):
    if not may_own(account["email"]):
        session["problem"] = "This Google account cannot be used here."
        return
    with store.connect() as con:
        owner_id = store.save_owner(con, account["google_id"], account["email"])
    session.clear()
    session.update(owner_id=owner_id, email=account["email"])


def owner():
    """The signed-in owner's id. Checked every time, so blocking an email locks that person out at once."""
    return session.get("owner_id") if may_own(session.get("email")) else None


def own_site(con, site_id):
    site = next((s for s in store.sites_of(con, owner() or 0) if s["id"] == site_id), None)
    return site or abort(404)


@pages.get("/sites")
def list_sites():
    mine = []
    if owner():
        with store.connect() as con:
            mine = store.sites_of(con, owner())
    return render_template("sites.html", sites=mine, email=session.get("email") if owner() else None, base=base_url(),
                           can_sign_in=google_login.enabled(), problem=session.pop("problem", None))


@pages.post("/sites")
def add_site():
    if not owner():
        abort(403)
    typed = request.form.get("domain", "").strip().lower()
    domain = "localhost" if typed.split(":")[0] == "localhost" else companies.domain_of(typed)
    if not domain:
        session["problem"] = "Please type a website address such as shop.com."
        return redirect("/sites")
    with store.connect() as con:
        if len(store.sites_of(con, owner())) >= MAX_SITES:
            session["problem"] = f"You can add up to {MAX_SITES} websites. Delete one first."
            return redirect("/sites")
        store.add_site(con, owner(), domain, "pk_" + secrets.token_urlsafe(12))
    return redirect("/sites")


@pages.get("/sites/<int:site_id>")
def show_site(site_id):
    with store.connect() as con:
        site = own_site(con, site_id)
        rows = visits.load(con, site_id)
    return render_template("site.html", site=site, visits=rows, known=sum(v["evidence"]["known"] for v in rows))


@pages.post("/sites/<int:site_id>/delete")
def delete_site(site_id):
    with store.connect() as con:
        own_site(con, site_id)
        con.execute("DELETE FROM sites WHERE id = ?", (site_id,))  # its visits go too
    return redirect("/sites")


@pages.post("/logout")
def logout():
    session.clear()
    return redirect("/sites")


# ---- the script and what it sends

@pages.get("/t.js")
def script():
    response = current_app.send_static_file("t.js")
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


def from_script():
    """Check a request from t.js. -> (site, cookie id, data). The key is public, so the browser's Origin must fit the site too."""
    if rate_limited(client_ip(), SCRIPT_LIMIT):
        abort(429)
    data = read_json(request.get_data(as_text=True))  # sent as text/plain, which needs no extra CORS request
    cookie_id = valid_cookie_id(data.get("id")) if data else None
    if not cookie_id or data.get("key") == store.DEMO:
        abort(400)
    with store.connect() as con:
        site = store.site_by_key(con, str(data.get("key")))
    try:
        host = urlsplit(request.headers.get("Origin", "")).hostname or ""
    except ValueError:
        abort(403)
    if not site or not (host == site["domain"] or host.endswith("." + site["domain"])):
        abort(403)
    return site, cookie_id, data


def done():
    return Response(status=204, headers={"Access-Control-Allow-Origin": request.headers["Origin"], "Vary": "Origin"})


@pages.post("/t/visit")
def visit():
    site, cookie_id, data = from_script()
    if data.get("invited") and not listed(site["owner_email"], "OWNER_EMAILS"):
        abort(403)  # only our own experiment has testers who agreed beforehand
    ip = client_ip()
    with store.connect() as con:
        if store.visits_today(con, site["id"]) >= MAX_VISITS_A_DAY or store.visits_today(con, site["id"], ip) >= MAX_FROM_ONE_IP:
            return done()
        known = store.recent_lookup(con, ip)
    public_ip, facts = known or visits.look_up(ip)
    details = {"location": None, "office": None, **facts, "attrs": {}, "webrtc_ips": []}
    store.clean_up()
    with store.connect() as con:
        if store.was_forgotten(con, site["id"], cookie_id):  # while we were looking things up
            return done()
        browser_id = store.save_browser(con, site["id"], cookie_id)
        visit_id = store.save_visit(con, site["id"], browser_id, ip, public_ip, details,
                                    page=str(data.get("page") or "/")[:300], referrer=str(data.get("referrer") or "")[:200])
        company = links.check(data.get("link"), os.environ.get("LINK_SECRET"))
        if company:
            visits.learn(con, visit_id, browser_id, company, "link", "", facts["ipinfo"])
    return done()


def this_visit(con, site, cookie_id, data, hours):
    """The visit a location or company belongs to: this browser's newest one on the page that sent it. None if it was too long ago."""
    browser_id = store.find_browser(con, site["id"], cookie_id)
    recent = [v for v in store.visits(con, site["id"], browser_id, limit=30) if v["time"] > store.in_days(-hours / 24)] if browser_id else []
    page = data.get("page")
    return next((v for v in recent if page and v["page"] == page), recent[0] if recent and not page else None)


@pages.post("/t/location")
def location():
    """The visitor pressed a "Share my location" button on the website, and allowed it in the browser."""
    site, cookie_id, data = from_script()
    if rate_limited(client_ip(), 20, "location "):  # it uses free services with a daily limit
        abort(429)
    with store.connect() as con:
        if not this_visit(con, site, cookie_id, data, hours=1):
            return done()
    place, office = visits.look_up_place(data.get("location"), data.get("zone"))
    with store.connect() as con:
        visit = this_visit(con, site, cookie_id, data, hours=1)  # again: it can be forgotten by now
        if place and visit:
            store.add_location(con, visit, place, office)
    return done()


@pages.post("/t/company")
def company():
    """The website's own form got a work email. The script cuts it down to the domain before sending."""
    site, cookie_id, data = from_script()
    domain = companies.domain_of(str(data.get("company", ""))[:254])
    with store.connect() as con:
        v = this_visit(con, site, cookie_id, data, hours=24)
        if domain and v:
            same_line = store.line_of(v["ip"]) == store.line_of(client_ip())
            visits.learn(con, v["id"], v["browser_id"], domain, "email", v["public_ip"] if same_line else "", v["ipinfo"])
    return done()


@pages.post("/t/forget")
def forget():
    site, cookie_id, _ = from_script()
    with store.connect() as con:
        store.remember_forgotten(con, site["id"], cookie_id)
        browser_id = store.find_browser(con, site["id"], cookie_id)
        if browser_id:
            rdap.forget(con, {ip for ip in store.forget_browser(con, browser_id) if visits.is_public(ip)})
    return done()
