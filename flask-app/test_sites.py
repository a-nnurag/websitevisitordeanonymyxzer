"""Run: python test_sites.py  (no network needed). Google sign-in, websites that use t.js, the office trick, and clean-up."""
import base64
import json
import os
import time
from urllib.parse import parse_qs, urlsplit

import app
import companies
import evaluate
import google_login
import office_hosts
import rdap
import sites
import store
import visits
import web
from testing import everything_stored, new_database

IP = {"ip": "203.0.113.7", "mobile": False}
visits.reverse_dns, rdap.fetch = lambda ip: None, lambda ip: None
visits.ip_info = lambda ip: {"query": ip if ip != "127.0.0.1" else IP["ip"], "mobile": IP["mobile"], "city": "Noida", "isp": "Airtel"}
body = {"fingerprint": "abc", "attrs": {}, "webrtc_ips": []}
new = lambda: app.app.test_client()
text = lambda r: r.get_data(as_text=True)


# ---- Google sign-in
new_database("google")
c = new()
assert c.get("/login/google").status_code == 404 and c.get("/login/google/callback").status_code == 404  # no settings: no sign-in
assert c.post("/collect", json=body).json["can_sign_in"] is False
os.environ.update(GOOGLE_CLIENT_ID="our-app", GOOGLE_CLIENT_SECRET="hidden", OWNER_EMAILS="Me@college.ac.in, other@x.in", BLOCKED_EMAILS="Stranger@y.in")

reply = {}  # what "Google" will answer


def fake_exchange(code, return_url):
    assert code == "one-time" and return_url == "http://localhost/login/google/callback"
    part = base64.urlsafe_b64encode(json.dumps(reply).encode()).decode().rstrip("=")
    return {"id_token": f"header.{part}.signature"}


google_login.exchange = fake_exchange


def sign_in(client, purpose="visitor", state=None, code="one-time", **claims):
    r = client.get(f"/login/google?as={purpose}")
    sent = {k: v[0] for k, v in parse_qs(urlsplit(r.location).query).items()}
    assert r.location.startswith("https://accounts.google.com/") and sent["scope"] == "openid email" and "hidden" not in r.location
    reply.clear()
    reply.update(iss="https://accounts.google.com", aud="our-app", exp=time.time() + 60, nonce=sent["nonce"], sub="g-1", email_verified=True)
    reply.update(claims)
    return client.get("/login/google/callback", query_string={"state": state or sent["state"], **({"code": code} if code else {})})


c = new()
c.post("/collect", json=body)
assert sign_in(c, email="priya@acme.in", hd="acme.in").location == "/me"
page = text(c.get("/me"))
assert "1. acme.in" in page and ">verified<" in page and "Sign in with your work" not in page
with store.connect() as con:
    assert store.companies(con, ["acme.in"])["acme.in"]["sources"] == "visitor"  # confirmed by Google, so it joins the company list
assert "priya" not in everything_stored() and "g-1" not in everything_stored()  # a visitor's identity is not kept
assert "acme.in" in text(c.get("/dashboard")) and ">verified<" in text(c.get("/dashboard"))

neighbour = new()  # same office connection, says nothing
assert neighbour.post("/collect", json=body).json["company"]["ranking"] == []  # must not be told what others gave
assert "Another visitor on this IP gave this company" in text(c.get("/dashboard"))
truth = evaluate.signed_in(app.load_visits())
assert list(truth.values()) == [["acme.in"]]

for wrong in ({"aud": "another-app"}, {"iss": "https://evil.in"}, {"exp": 1}, {"nonce": "old"}, {"sub": ""}):
    v = new()
    v.post("/collect", json=body)
    sign_in(v, **{"email": "x@evil.in", "hd": "evil.in", **wrong})
    assert "did not match" in text(v.get("/me")), wrong
v = new()
v.post("/collect", json=body)
sign_in(v, state="forged", hd="evil.in")
assert "expired" in text(v.get("/me"))
sign_in(v, code=None)
assert "cancelled" in text(v.get("/me"))
assert v.get("/login/google/callback?state=x&code=one-time").location == "/me"  # nothing was started
assert "evil.in" not in everything_stored()

new_database("gmail")
v = new()
assert v.get("/me").location == "/"  # nothing to show before a visit
v.post("/collect", json=body)
sign_in(v, email="priya@gmail.com")
assert "personal account" in text(v.get("/me"))
sign_in(v, email="priya@beta.in", email_verified=False)
assert "beta.in" not in everything_stored()  # Google did not confirm it
v.post("/me/company", data={"company": "  <b>Beta   Foods</b> "})
page = text(v.get("/me"))
assert "&lt;b&gt;Beta Foods" in page and "<b>Beta" not in page and "medium confidence" in page
v.post("/me/company", data={"company": " - "})
assert "Beta Foods" in text(v.get("/me"))  # an empty answer changes nothing
with store.connect() as con:
    assert con.all("SELECT * FROM ip_links") == []  # a typed name says nothing about the address

# signed in from another connection: the company counts, the first address is not learned
v.get("/login/google")
sign_in(v, email="a@gamma.in")
with store.connect() as con:
    assert [x["company"] for x in con.all("SELECT * FROM ip_links")] == ["gamma.in"]
new_database("moved")
IP["ip"] = "203.0.113.7"
v = new()
v.post("/collect", json=body, environ_base={"REMOTE_ADDR": "198.51.100.1"})
sign_in(v, email="a@gamma.in")
assert "gamma.in" in text(v.get("/me"))
with store.connect() as con:
    assert con.all("SELECT * FROM ip_links") == []


# ---- owners and their websites
new_database("sites")
owner, stranger = new(), new()
assert "Sign in with Google" in text(owner.get("/sites")) and owner.post("/sites", data={"domain": "a.in"}).status_code == 403
sign_in(stranger, "owner", sub="g-9", email="stranger@y.in")
assert "cannot be used here" in text(stranger.get("/sites")) and stranger.post("/sites", data={"domain": "a.in"}).status_code == 403
sign_in(owner, "owner", sub="g-2", email="me@college.ac.in", hd="college.ac.in")
owner.post("/sites", data={"domain": "not a domain"})
assert "such as shop.com" in text(owner.get("/sites"))
owner.post("/sites", data={"domain": "https://www.Shop.com/home"})
page = text(owner.get("/sites"))
key = page.split("data-key=&#34;")[-1].split("&#34;")[0] if "&#34;" in page else page.split('data-key="')[1].split('"')[0]
assert key.startswith("pk_") and "http://localhost/t.js" in page and "shop.com" in page

a, b = "A" * 22, "B" * 22
shop = {"Origin": "https://www.shop.com"}


def send(what, origin=shop, ip="203.0.113.50", **data):
    return new().post(f"/t/{what}", data=json.dumps({"key": key, "id": a, **data}), content_type="text/plain", headers=origin,
                      environ_base={"REMOTE_ADDR": ip})


r = send("visit", page="/pricing", referrer="google.com")
assert r.status_code == 204 and r.headers["Access-Control-Allow-Origin"] == "https://www.shop.com" and "Set-Cookie" not in r.headers
for origin in ({}, {"Origin": "https://evil.com"}, {"Origin": "https://evilshop.com"}, {"Origin": "https://shop.com.evil.com"}, {"Origin": "null"}):
    assert send("visit", origin).status_code == 403, origin
assert send("visit", key="pk_wrong").status_code == 403 and send("visit", key=store.DEMO).status_code == 400
assert send("visit", id="<script>").status_code == 400 and new().post("/t/visit", data="junk", headers=shop).status_code == 400
assert new().post("/t/visit", data="[1]", headers=shop).status_code == 400

asked = []
visits.ip_info, normal = lambda ip: asked.append(ip) or normal(ip), visits.ip_info
send("visit", page="/contact")
assert asked == []  # the address was looked up for the page before
visits.ip_info = normal

visits.reverse_geocode, visits.office.lookup = lambda lat, lon: "Tower B, Sector 135, Noida, Uttar Pradesh, India", lambda *a: None
send("location", location={"lat": 28.5, "lon": 77.4, "accuracy": 12}, zone="Asia/Kolkata")
for bad in (None, "x", {"lat": 999, "lon": 1, "accuracy": 1}, {"lat": 1}):
    assert send("location", location=bad).status_code == 204  # ignored, and the good one stays
assert send("location", id="C" * 22, location={"lat": 1, "lon": 1, "accuracy": 1}).status_code == 204  # no visit: ignored
with store.connect() as con:
    newest, older = store.visits(con, 2)
    assert newest["location"]["accuracy"] == 12 and newest["ipinfo"]["city"] == "Noida" and older["location"] is None
    newest, older = visits.load(con, 2)
    assert newest["place"] == older["place"] == newest["location"]  # same browser, same hour
    far = [{"browser_id": 1, "time": "2026-01-01T10:00:00", "location": {"lat": 1}}, {"browser_id": 1, "time": "2026-01-01T12:00:00", "location": None},
           {"browser_id": 2, "time": "2026-01-01T10:00:00", "location": None}]
    visits.places(far)
    assert [v["place"] for v in far] == [{"lat": 1}, None, None]  # too long ago, or somebody else
page = text(owner.get("/sites/2"))
assert "Tower B, Sector 135, Noida, Uttar Pradesh<small>shared by the visitor, within 12 m" in page and "guessed from the IP address" in page

send("company", id=b, company="nobody.in")  # no visit yet: ignored
send("company", company="gmail.com")
send("visit", id=b, page="/<img>")
send("company", company="acme.in")
site_page = text(owner.get("/sites/2"))
assert site_page.count("Another visitor on this IP") == 1  # the first browser learns it from the second, not the second from itself
assert "acme.in" in site_page and "/pricing" in site_page and "google.com" in site_page and "&lt;img&gt;" in site_page
assert "Another visitor on this IP gave this company" in site_page and "nobody.in" not in site_page and "203.0.113.50" not in site_page
assert "pricing" not in text(c.get("/dashboard"))  # our own page shows only its own visits

second = new()
sign_in(second, "owner", sub="g-3", email="second@x.in")
for r in (second.get("/sites/2"), second.post("/sites/2/delete"), new().get("/sites/2"), owner.get("/sites/1"), owner.post("/sites/1/delete")):
    assert r.status_code == 404  # someone else's website, or our own page
os.environ["BLOCKED_EMAILS"] = "me@college.ac.in"
assert owner.get("/sites/2").status_code == 404  # blocked: locked out at once
os.environ["BLOCKED_EMAILS"] = ""

for n in range(6):  # anyone may add websites, up to five
    second.post("/sites", data={"domain": f"shop{n}.in"})
page = text(second.get("/sites"))
assert "shop4.in" in page and "shop5.in" not in page and "up to 5 websites" in page
key, mine = page.split('data-key="')[1].split('"')[0], key
theirs = {"Origin": "https://shop0.in"}
assert send("visit", theirs, invited=True).status_code == 403 and send("visit", theirs).status_code == 204  # not our team: must ask
key = mine
assert send("visit", invited=True, page="/tester").status_code == 204  # our team's own experiment
sites.MAX_VISITS_A_DAY = 3
assert send("visit", page="/too-many").status_code == 204
with store.connect() as con:
    assert [v["page"] for v in store.visits(con, 2)] == ["/tester", "/<img>", "/contact", "/pricing"]
sites.MAX_VISITS_A_DAY = 1000

assert send("forget").status_code == 204
with store.connect() as con:
    assert [v["page"] for v in store.visits(con, 2)] == ["/<img>"] and con.all("SELECT * FROM ip_links") == con.all("SELECT * FROM claims") == []
owner.post("/sites/2/delete")
with store.connect() as con:
    assert store.visits(con, 2) == [] and len(con.all("SELECT * FROM sites")) == 6  # our own page and the other owner's five
owner.post("/logout")
assert "Sign in with Google" in text(owner.get("/sites"))

script = new().get("/t.js")
assert script.status_code == 200 and "javascript" in script.content_type and "max-age=3600" in script.headers["Cache-Control"]
assert "20 days" in text(new().get("/privacy"))
web.hits.clear()
web.time.monotonic = lambda: 5000.0
assert [send("visit", key="x").status_code for _ in range(301)][-2:] == [403, 429]


# ---- office trick
new_database("offices")
with store.connect() as con:
    store.save_companies(con, [companies.company("acme.in"), companies.company("beta.in")], "test")
office_hosts.PAUSE = 0
LOG = [{"name_value": "erp.acme.in\n*.acme.in\nwww.acme.in"}, {"name_value": "vpn2.acme.in\nother.com\nnotacme.in"}]
DNS = {"erp.acme.in": "49.36.1.2", "vpn2.acme.in": "49.36.1.2", "www.acme.in": "52.1.1.1", "mail.acme.in": "8.8.8.8", "nas.acme.in": "192.168.0.4"}
OWNERS = {"49.36.1.2": "Airtel Broadband", "52.1.1.1": "Amazon.com", "8.8.8.8": "Google LLC"}


def fake_get(url, data=None, timeout=20):
    if data:
        return [{"query": ip, "status": "success", "isp": OWNERS[ip], "mobile": False, "proxy": False, "hosting": False} for ip in json.loads(data)]
    if "beta.in" in url:
        raise OSError("bad gateway")
    return LOG


office_hosts.get_json, office_hosts.address = fake_get, DNS.get
names = office_hosts.names_of("acme.in")
assert {"erp.acme.in", "vpn2.acme.in", "vpn.acme.in"} <= set(names) and "other.com" not in names and "notacme.in" not in names
found = office_hosts.on_a_line(office_hosts.addresses(names))
assert sorted(found) == [("49.36.1.2", "erp.acme.in"), ("49.36.1.2", "vpn2.acme.in")]  # clouds and private addresses are dropped
assert office_hosts.names_of("beta.in") is None  # both logs down is not "no names"
assert office_hosts.run() == "1 companies checked, 1 with an office line, 1 still waiting"
assert office_hosts.report() == "1 companies checked, 1 have an office line (100%)"
with store.connect() as con:
    assert store.due_for_office(con, office_hosts.RECHECK_DAYS) == ["beta.in"]
answer = new().post("/collect", json=body, environ_base={"REMOTE_ADDR": "49.36.1.2"}).json["company"]
assert answer["company"] == "acme.in" and answer["level"] == "medium" and "erp.acme.in, vpn2.acme.in" in answer["reasons"][0]
IP["mobile"] = True
assert new().post("/collect", json=body, environ_base={"REMOTE_ADDR": "49.36.1.2"}).json["company"]["ranking"] == []
IP["mobile"] = False


# ---- old data is deleted
with store.connect() as con:
    first = con.one("SELECT MIN(id) AS id FROM visits")["id"]
    con.execute("UPDATE visits SET time = ? WHERE id = ?", (store.in_days(-91), first))
    con.execute("UPDATE ip_links SET expires_at = ?", (store.in_days(-1),))
    assert store.links_for(con, 1) == []  # an expired link is not used even before it is deleted
store._last_clean_up = 0
store.clean_up()
with store.connect() as con:
    assert con.one("SELECT COUNT(*) AS n FROM visits")["n"] == 1 and con.all("SELECT * FROM ip_links") == []

print("all site tests passed")
