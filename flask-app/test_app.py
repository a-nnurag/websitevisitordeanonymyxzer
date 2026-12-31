"""Run: python test_app.py  (no network needed; lookups are stubbed)."""
import tempfile
from pathlib import Path

import app
import companies
import rdap
import store
import visits
import web
from testing import everything_stored, new_database

new_database("test")
visits.reverse_dns = lambda ip: "host.example"
rdap.fetch = lambda ip: None
visits.forward_confirmed = lambda host, ip: False
visits.ip_info = lambda ip: {"query": "203.0.113.5", "city": "Lucknow", "isp": "TestISP"}
c = app.app.test_client()

body = {"fingerprint": "abc", "attrs": {"screen": "1920x1080"}, "webrtc_ips": ["8.8.4.4", "x.local", "203.0.113.5"]}
r = c.post("/collect", json=body)
assert r.status_code == 200 and r.json["visits_by_this_device"] == 1, r.json
assert c.post("/collect", json=body).json["visits_by_this_device"] == 2
assert c.post("/collect", data="junk").status_code == 400

page = c.get("/dashboard").get_data(as_text=True)
assert "Lucknow" in page and "Extra public IP via WebRTC: 8.8.4.4" in page  # 203.0.113.5 is the known public IP, not a leak
assert "2 visit(s) from this device" in page
assert c.get("/dashboard", environ_base={"REMOTE_ADDR": "192.168.1.20"}).status_code == 403
fwd = {"X-Forwarded-For": "198.51.100.9"}
assert c.get("/dashboard", headers=fwd).status_code == 403  # tunnelled request must not reach the dashboard
assert c.post("/collect", json=body, headers=fwd).json["ip"] == "198.51.100.9"  # real visitor IP via ngrok
assert c.post("/collect", json=body, headers=fwd, environ_base={"REMOTE_ADDR": "192.168.1.20"}).json["ip"] == "192.168.1.20"  # header ignored from non-tunnel peers
assert "sends your coordinates to OpenStreetMap" in c.get("/locate").get_data(as_text=True)  # third party is disclosed
# company matching
tmp = Path(tempfile.mkdtemp())
assert companies.domain_of("https://www.Acme.com/x") == "acme.com" and companies.domain_of("a@acme.in") == "acme.in"
assert companies.domain_of("a@gmail.com") is None and companies.domain_of("n/a") is None and companies.domain_of("http://[") is None
assert companies.parse_range("8.8.8.0/24") == "8.8.8.0/24" and companies.parse_range("8.0.0.0/8") is None
assert companies.parse_range("10.0.0.1") is None and companies.parse_range("junk") is None
assert companies.company_for("8.8.8.8", companies.range_index({"a.com": ["8.8.8.0/24"], "b.com": ["8.8.8.8/32"]})) is None  # shared provider
with store.connect() as con:
    store.save_companies(con, [companies.company("acme.test")], "test")
    store.save_dns(con, "acme.test", None, None, ["203.0.113.0/24"])
assert "1. acme.test" in c.get("/dashboard").get_data(as_text=True)
visits.ip_info = lambda ip: {"query": "203.0.113.5", "mobile": True}
new_database("mobile")
with store.connect() as con:
    store.save_companies(con, [companies.company("acme.test")], "test")
    store.save_dns(con, "acme.test", None, None, ["203.0.113.0/24"])
c.post("/collect", json=body)
assert "confidence" not in c.get("/dashboard").get_data(as_text=True)  # mobile network: no label
assert "City unsure" in c.get("/dashboard").get_data(as_text=True)  # a mobile IP shows where the network connects, not the visitor

# learned mappings
c = app.app.test_client(use_cookies=False)
new_database("learned")
visits.ip_info = lambda ip: {"query": "203.0.113.7"}
label = "1. beta.in"
assert c.post("/collect", json=body).json["domain"] is None
assert c.post("/collect", json={**body, "email": "a@gmail.com"}).json["domain"] is None
assert c.post("/collect", json={**body, "email": "priya@beta.in"}).json["domain"] == "beta.in"
page = c.get("/dashboard").get_data(as_text=True)
assert "Gave an email at beta.in" in page and label in page and "low confidence" in page and "priya" not in page
assert "priya" not in everything_stored()  # the address itself is never stored
c.post("/collect", json={**body, "email": "x@other.io"})
assert "medium confidence" not in c.get("/dashboard").get_data(as_text=True)  # two domains on one IP: no guess
new_database("shared")
visits.ip_info = lambda ip: {"query": "203.0.113.8", "mobile": True}
c.post("/collect", json={**body, "email": "priya@beta.in"})
c.post("/collect", json=body)
assert "medium confidence" not in c.get("/dashboard").get_data(as_text=True)  # nothing is learned from a mobile address
home = c.get("/").get_data(as_text=True)
assert home.index('field.value = ""') < home.index("  loadSnitcher();\n  const attrs".replace("\n", "\r\n" if "\r\n" in home else "\n"))

page = c.get("/history").get_data(as_text=True)
assert "history.js" in page and "/collect" not in page and "fetch(" not in page  # the game sends nothing

# device location
new_database("loc")
visits.reverse_geocode = lambda lat, lon: "Test Road, Lucknow"
visits.ip_info = lambda ip: {"query": "203.0.113.9", "lat": 26.9, "lon": 80.9}
visits.OFFICES = tmp / "offices.csv"
visits.OFFICES.write_text("name,lat,lon\nTest College,26.8468,80.9463\n", encoding="utf-8")
fix = {"lat": 26.8467, "lon": 80.9462, "accuracy": 12}
r = c.post("/collect", json={**body, "location": fix})
assert r.json["location"]["source"] == "likely GPS" and r.json["location"]["address"] == "Test Road, Lucknow"
page = c.get("/dashboard").get_data(as_text=True)
assert "At office: Test College" in page and "km from the IP guess" in page and "Test Road" in page
for bad in (None, "x", {}, {"lat": "nan", "lon": 1, "accuracy": 1}, {"lat": 91, "lon": 1, "accuracy": 1}, {"lat": 10 ** 400, "lon": 1, "accuracy": 1}):
    assert c.post("/collect", json={**body, "location": bad}).json["location"] is None, bad
assert visits.nearby_office({"lat": 26.8467, "lon": 80.9462, "accuracy": 5000}) is None  # too coarse to claim
assert c.post("/collect", json={**body, "attrs": {"x": "A" * 6000}}).status_code == 200
assert c.post("/collect", json={**body, "attrs": "junk"}).status_code == 200
assert c.get("/dashboard").status_code == 200  # oversized or odd attrs no longer break it

# cookie
new_database("cookie")
visits.ip_info = lambda ip: {"query": "203.0.113.10"}
me, other = app.app.test_client(), app.app.test_client()
r = me.post("/collect", json=body)
cookie = r.headers["Set-Cookie"]
assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Max-Age=7776000" in cookie and "Secure" not in cookie
assert "Secure" in other.post("/collect", json=body, headers={"X-Forwarded-Proto": "https"}).headers["Set-Cookie"]
assert me.post("/collect", json={**body, "email": "a@delta.in"}).json["visits_by_this_browser"] == 2
assert "Same browser gave delta.in" in me.get("/dashboard").get_data(as_text=True)  # the earlier anonymous visit is linked
forged = app.app.test_client(use_cookies=False).post("/collect", json=body, headers={"Cookie": "vid=<script>"})
assert "script" not in forged.headers["Set-Cookie"]
assert me.post("/forget").status_code == 204
assert "delta.in" not in me.get("/dashboard").get_data(as_text=True)
with store.connect() as con:
    assert con.one("SELECT COUNT(*) AS n FROM visits")["n"] == 2  # only my rows were deleted

# visitor IP behind Render's proxies
import os
web.hits.clear()
new_database("proxy")
os.environ["BEHIND_PROXY"] = "1"
def seen_ip(**headers):
    return c.post("/collect", json=body, headers={k.replace("_", "-"): v for k, v in headers.items()},
                  environ_base={"REMOTE_ADDR": "10.0.0.7"}).json["ip"]
assert seen_ip(X_Forwarded_For="49.36.1.2, 10.1.1.1, 10.2.2.2") == "49.36.1.2"  # internal hops are skipped
assert seen_ip(X_Forwarded_For="8.8.8.8, 49.36.1.2, 10.1.1.1") == "49.36.1.2"  # a faked entry on the left loses
assert seen_ip(CF_Connecting_IP="49.36.1.2", X_Forwarded_For="8.8.8.8, 1.1.1.1") == "49.36.1.2"
assert seen_ip(X_Forwarded_For="junk, ") == "10.0.0.7" and seen_ip() == "10.0.0.7"
del os.environ["BEHIND_PROXY"]

# blank fingerprints are not the same device, and null fields don't crash
new_database("blank")
for blank in ("", None):
    r = c.post("/collect", json={"fingerprint": blank, "webrtc_ips": None})
    assert r.status_code == 200 and r.json["visits_by_this_device"] == 1
assert "2 visit(s) from this device" not in c.get("/dashboard").get_data(as_text=True)

# rate limit, per IP
web.hits.clear()
web.time.monotonic = lambda: 1000.0  # freeze the clock so the minute can't roll over mid-test
codes = [c.post("/collect", json=body).status_code for _ in range(31)]
assert codes == [200] * 30 + [429]
assert c.post("/collect", json=body, environ_base={"REMOTE_ADDR": "192.168.1.20"}).status_code == 200
web.time.monotonic = lambda: 1060.0
assert c.post("/collect", json=body).status_code == 200  # next minute

print("all tests passed")
