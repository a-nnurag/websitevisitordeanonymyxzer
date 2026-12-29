"""Run: python test_company.py  (no network needed). Tests for the company evidence modules and how app.py uses them."""
import io
import json
import os
import tempfile
import urllib.error
from pathlib import Path

import app
import companies
import evaluate
import evidence
import fingerprint
import links
import networks
import office
import prefix2org
import rdap
import store
import visits
import web
from testing import everything_stored, new_database

tmp = Path(tempfile.mkdtemp())

# ---- evidence
assert evidence.base_name("ACME Technologies (India) Pvt. Ltd.") == evidence.base_name("www.acme.co.in".removeprefix("www.")) == "acme"
assert evidence.same_company("tcs.com", "Tata Consultancy Services Limited")
assert not evidence.same_company("acme.com", "Apex Ltd") and not evidence.same_company("", "")
assert evidence.is_operator("Bharti Airtel Ltd., Telemedia Services") and evidence.is_operator("Reliance Jio Infocomm Limited")
assert evidence.is_operator("Bharat Sanchar Nigam Ltd") and evidence.is_operator("") and evidence.is_operator("Private Customer")
assert not evidence.is_operator("Infosys Limited") and not evidence.is_operator("Indian Institute of Technology Kanpur")
C = lambda company, level: evidence.clue(company, level, "x", f"{level} {company}")
assert evidence.decide([])["company"] is None and not evidence.decide([])["conflict"]
d = evidence.decide([C("beta.in", "high"), C("Acme Ltd", "medium"), C("Beta Pvt Ltd", "low")])
assert d["company"] == "beta.in" and d["level"] == "high" and d["reasons"] == ["high beta.in", "low Beta Pvt Ltd"]
d = evidence.decide([C("beta.in", "medium"), C("Acme Ltd", "medium")])
assert d["company"] is None and d["conflict"]
assert [(r["rank"], r["company"], r["tied"]) for r in d["ranking"]] == [(1, "beta.in", True), (2, "Acme Ltd", True)]
r = evidence.rank([C("Low Ltd", "low"), C("beta.in", "medium"), C("Acme Ltd", "medium"), C("acme.com", "low"), C("Zeta", "low")])
assert [x["company"] for x in r] == ["Acme Ltd", "beta.in", "Low Ltd"]  # more clues break a tie; three at most
assert [x["tied"] for x in r] == [False, False, True] and r[0]["reasons"] == ["medium Acme Ltd", "low acme.com"]
assert evidence.rank([]) == []

for name in ("Sahaj Network Pvt. Ltd.", "Blazenet Pvt Ltd", "AMARNATH INFOLINK PVT LTD", "Shree Omkar Infocom Pvt Ltd", "IRG WIFI Service Pvt. Ltd."):
    assert evidence.is_operator(name), name
for name in ("Reserve Bank of India", "Cabinet Secretariat", "Planet Labs", "Uber India Systems Private Limited", "Pine Labs Pvt. Ltd."):
    assert not evidence.is_operator(name), name

# ---- network owners (made-up rows in the published format)
import os
import zipfile
networks.DB = tmp / "networks.db"
assert networks.lookup("203.0.114.9") is None and networks.refresh_if_old() is None  # no list: nothing happens
def make_zip(path, body):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ip-to-asn.csv", "network,asn,country_code,name,org,domain\n" + body)
make_zip(tmp / "a.zip", """203.0.114.0/24,64501,IN,ACME-AS,"Acme Technologies, Pvt Ltd",Acme.in
203.0.116.0/22,64502,IN,FOO,Foo Broadband Pvt Ltd,foo.in
2400:cb00::/32,64501,IN,ACME-AS,"Acme Technologies, Pvt Ltd",acme.in
8.8.8.0/24,15169,US,GOOGLE,Google LLC,google.com
""")
assert networks.build(tmp / "a.zip") == 3
found = networks.lookup("203.0.114.255")
assert found["org"] == "Acme Technologies, Pvt Ltd" and found["domain"] == "acme.in" and found["asn"] == 64501 and not found["operator"]
assert networks.lookup("203.0.119.255")["operator"] and networks.lookup("2400:cb00::1")["asn"] == 64501
assert [networks.lookup(x) for x in ("203.0.115.0", "203.0.113.255", "8.8.8.8", "::1")] == [None] * 4
assert len(networks.ranges_of("acme.in")) == 2 and len(networks.ranges_of("Acme Ltd")) == 2 and not networks.ranges_of("other.in")
make_zip(tmp / "empty.zip", "")
try:
    networks.build(tmp / "empty.zip")
    raise SystemExit("an empty list was accepted")
except ValueError:
    assert networks.lookup("203.0.114.9")  # yesterday's list survives
# daily update: only when a day old, once at a time, and a failure is retried after an hour
ran = []
networks.office_hosts.run = lambda: ran.append("offices")
networks.update, networks.companies.add_startups = lambda: ran.append("net"), lambda: 1 / 0
networks.companies.update_dns = lambda: ran.append("dns")
assert networks.refresh_if_old() is None
os.utime(networks.DB, (1, 1))
worker = networks.refresh_if_old()
worker.join()
assert ran == ["net", "dns", "offices"] and not networks._state["running"] and networks.refresh_if_old() is None
networks._state["last_try"] = 0
networks.refresh_if_old().join()
assert ran == ["net", "dns", "offices"] * 2
networks.DB = tmp / "no-networks.db"
from datetime import date
assert prefix2org.recent_months(date(2026, 2, 5)) == [(2026, 2), (2026, 1), (2025, 12), (2025, 11)]

# ---- links
SECRET, now = "s" * 32, 1_800_000_000
token = links.make("https://www.Acme.com/x", 30, SECRET, now)
assert links.check(token, SECRET, now) == "acme.com"
assert links.check(token, SECRET, now + 31 * 86400) is None  # expired
assert links.check(token.replace("acme", "evil"), SECRET, now) is None and links.check(token, "t" * 32, now) is None
assert links.check(token.replace("_1", "_9", 1), SECRET, now) is None  # a longer expiry breaks the signature
for bad in (None, 5, "", "a_b_c", "_" * 2, "x" * 999, "\u0967_\u0967_\u0967", ["a"]):
    assert links.check(bad, SECRET, now) is None, bad
assert links.check(token, None, now) is None and links.check(token, "", now) is None
for args in (("gmail.com", 30, SECRET), ("acme.com", 30, "short"), ("acme.com", 30, None)):
    try:
        links.make(*args)
        raise SystemExit(f"accepted {args[:2]}")
    except ValueError:
        pass

# ---- fingerprint
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{}.0.0.0 Safari/537.36"
F = {"userAgent": UA.format(140), "platform": "Win32", "languages": "en-IN,en", "timezone": "Asia/Kolkata", "screen": "1920x1080x24 @1",
     "cpuCores": 8, "memoryGB": 8, "touchPoints": 0, "cookies": True, "doNotTrack": None, "canvas": "abc", "webgl": "Intel | UHD 620", "fonts": "Arial,Calibri"}
diff = lambda **k: fingerprint.differences(F, {**F, **k})
assert diff() == 0 and diff(connection="4g") == 0
assert diff(userAgent=UA.format(141)) == 1 and diff(userAgent=UA.format(139)) is None  # versions only go up
assert diff(screen="2560x1440x24 @1") == 1 and diff(fonts="Arial,Calibri,Menlo") == 0
assert diff(userAgent=UA.format(141), screen="2560x1440x24 @1") is None  # two changes
assert diff(canvas="zzz") is None and diff(cpuCores=4) is None and diff(fonts="Arial,Menlo") is None
assert diff(userAgent=UA.format(140) + " Edg/140.0") is None and diff(languages="hi-IN") is None
assert fingerprint.browser("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile Safari/604.1") == ("iPhone", "Safari", (18, 0))
assert fingerprint.differences({}, {}) is None and fingerprint.differences(F, {**F, "canvas": 5}) is None
assert fingerprint.find(F, {"a": [F], "b": [{**F, "canvas": "q"}]}) == ("a", 0)
assert fingerprint.find(F, {"a": [F], "b": [F]}) is None  # two identical phones: don't guess
assert fingerprint.find({**F, "userAgent": UA.format(141)}, {"a": [F]}) == ("a", 1)

# ---- RDAP parsing: shapes of the APNIC and ARIN answers
person = {"roles": ["administrative"], "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Priya Sharma"], ["kind", {}, "text", "individual"], ["email", {}, "text", "priya@acme.in"]]]}
apnic = {"startAddress": "49.36.1.0", "endAddress": "49.36.1.63", "name": "ACME-IN", "type": "ASSIGNED NON-PORTABLE", "country": "IN",
         "remarks": [{"title": "description", "description": ["Acme Technologies Pvt Ltd", "12 MG Road"]}], "entities": [person]}
got = rdap.parse(apnic, "49.36.1.5")
assert got["holder"] == "Acme Technologies Pvt Ltd" and got["size"] == 64 and not got["operator"]
assert "Priya" not in json.dumps(got) and "MG Road" not in json.dumps(got)  # no staff details, no address
assert rdap.parse(apnic, "49.36.2.5") is None and rdap.parse({}, "49.36.1.5") is None
home = {**apnic, "remarks": [{"title": "description", "description": ["Rahul Verma"]}], "name": "RAHUL"}
assert rdap.parse(home, "49.36.1.5")["holder"] is None and "RAHUL" not in json.dumps(rdap.parse(home, "49.36.1.5")).upper()
arin = {"startAddress": "63.80.52.0", "endAddress": "63.80.52.255", "type": "REASSIGNMENT", "entities": [
    {"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", "Ceva Inc"], ["kind", {}, "text", "org"]]]}, person]}
assert rdap.parse(arin, "63.80.52.9")["holder"] == "Ceva Inc"
maintainer = {**arin, "entities": [{**person, "roles": ["registrant"]}]}
assert rdap.parse(maintainer, "63.80.52.9")["holder"] is None

# ---- RDAP requests, cache and failures
real_get = rdap.get_json
asked = []
def fake_get(url, timeout=4):
    asked.append(url)
    if "iana" in url:
        return {"services": [[["49.0.0.0/8"], ["http://plain/", "https://rdap.apnic.net/"]], [["63.0.0.0/8"], ["https://rdap.arin.net/registry"]]]}
    return apnic
rdap.get_json = fake_get
assert rdap.server_for("49.36.1.5") == "https://rdap.apnic.net/" and rdap.server_for("63.80.52.9") == "https://rdap.arin.net/registry/"
assert rdap.server_for("8.8.8.8") == rdap.FALLBACK
assert rdap.fetch("49.36.1.5")["holder"] == "Acme Technologies Pvt Ltd" and asked[-1] == "https://rdap.apnic.net/ip/49.36.1.5"
def open_new(name):
    """A connection kept open over several lines (normally: with store.connect() as con)."""
    new_database(name)
    with store.connect():
        pass  # creates the tables
    return store._open(os.environ.get("DATABASE_URL"))


con = open_new("rdap1")
asked.clear()
rdap.lookup(con, "49.36.1.5"); rdap.lookup(con, "49.36.1.60")
assert len(asked) == 1  # same office block: one request
isp = {**apnic, "startAddress": "49.36.0.0", "endAddress": "49.36.255.255", "remarks": [{"title": "description", "description": ["Reliance Jio Infocomm Limited"]}]}
con = open_new("rdap2")
rdap.get_json = lambda url, timeout=4: isp
assert rdap.lookup(con, "49.36.9.9")["operator"]
rdap.get_json = fake_get
assert rdap.lookup(con, "49.36.1.5")["holder"] == "Acme Technologies Pvt Ltd"  # an ISP's answer must not hide the office inside its block
rdap.forget(con, ["49.36.1.5"])
assert con.one("SELECT COUNT(*) AS n FROM rdap_cache")["n"] == 1
def fail(code):
    def get(url, timeout=4):
        asked.append(url)
        raise urllib.error.HTTPError(url, code, "", {}, io.BytesIO())
    return get
con = open_new("rdap3")
rdap.get_json = fail(500)
assert rdap.lookup(con, "49.1.1.1") is None and con.one("SELECT COUNT(*) AS n FROM rdap_cache")["n"] == 0  # failures aren't cached
rdap.get_json = fail(404)
assert rdap.lookup(con, "49.1.1.1") == {}
rdap.get_json = fail(429)
assert rdap.fetch("49.1.1.2") is None
asked.clear()
assert rdap.fetch("49.1.1.3") is None and not asked  # told to slow down: stop asking for a minute
rdap._pause_until = 0
rdap.get_json = lambda url, timeout=4: ["not", "a", "record"]
assert rdap.fetch("49.1.1.4") is None or rdap.fetch("49.1.1.4") == {}

# ---- Prefix2Org (needs pyarrow only for building)
try:
    import pyarrow as pa
    import pyarrow.parquet as pq
except ImportError:
    print("pyarrow not installed: Prefix2Org build test skipped")
else:
    data = [("49.36.0.0/16", "APNIC", "Reliance Jio Infocomm Limited", ["Reliance Jio Infocomm Limited"], "Jio"),
            ("49.36.1.0/24", "APNIC", "Reliance Jio Infocomm Limited", ["Some Reseller Ltd", "Acme Technologies Pvt Ltd"], "Jio"),
            ("63.80.52.0/24", "ARIN", "Verizon Business", ["Bandwidth.com Inc.", "Ceva Inc"], "Verizon"),
            ("2404:e8:100::/40", "APNIC", "Verizon Asia Pte Ltd", [], "Verizon")]
    names = ["prefix", "RIR", prefix2org.OWNER, prefix2org.CUSTOMERS, prefix2org.GROUP]
    pq.write_table(pa.table(dict(zip(names, map(list, zip(*data))))), tmp / "p.parquet")
    assert prefix2org.build(tmp / "p.parquet", tmp / "p.db") == 3
    hit = prefix2org.lookup("49.36.1.5", tmp / "p.db")
    assert hit["prefix"] == "49.36.1.0/24" and hit["holder"] == "Acme Technologies Pvt Ltd" and not hit["operator"]
    assert prefix2org.lookup("49.36.2.5", tmp / "p.db")["operator"] and prefix2org.lookup("8.8.8.8", tmp / "p.db") is None
    assert prefix2org.lookup("2404:e8:100::1", tmp / "p.db") is None
    assert prefix2org.build(tmp / "p.parquet", tmp / "a.db", rir="arin") == 1
    assert prefix2org.build(tmp / "p.parquet", tmp / "v6.db", v6=True) == 1
    v6 = prefix2org.lookup("2404:e8:100::1", tmp / "v6.db")
    assert v6["holder"] == "Verizon Asia Pte Ltd" and v6["prefix"] == "2404:e8:100::/40"
assert prefix2org.lookup("49.36.1.5", tmp / "missing.db") is None

# ---- all of it through the web app
new_database("app")
visits.OFFICES = tmp / "none.csv"
with store.connect() as con:
    store.save_companies(con, [companies.company("acme.in"), companies.company("beta.in")], "test")
prefix2org.DB = tmp / "none.db"
web.RATE_LIMIT = 1000
visits.reverse_dns = lambda ip: None
visits.reverse_geocode = lambda lat, lon: None
public = {"query": "49.36.1.5"}
visits.ip_info = lambda ip: dict(public)
rdap.get_json = fake_get
rdap.fetch_calls = 0
os.environ["LINK_SECRET"] = SECRET
new = lambda: app.app.test_client()
post = lambda client, **k: client.post("/collect", json={"fingerprint": "f", "attrs": {}, "webrtc_ips": [], **k}).json
page = lambda: new().get("/dashboard").get_data(as_text=True)

r = post(new())
assert r["company"]["company"] == "Acme Technologies Pvt Ltd" and r["company"]["level"] == "medium", r["company"]
assert "1. Acme Technologies Pvt Ltd" in page() and "(RDAP)" in page()
assert "Priya" not in page() and "Priya" not in everything_stored()
r = post(new(), link=links.make("beta.in", 1, SECRET))
assert r["link_domain"] == "beta.in" and r["company"]["company"] == "beta.in" and r["company"]["level"] == "high"
assert "1. beta.in" in page()
assert post(new(), link="beta.in_99999999999_" + "0" * 32)["link_domain"] is None
assert post(new(), link={"x": 1})["link_domain"] is None

# reverse DNS counts only when the name points back
new_database("rdns")
with store.connect() as con:
    store.save_companies(con, [companies.company("acme.in")], "test")
rdap.fetch = lambda ip: None
visits.reverse_dns = lambda ip: "vpn.acme.in"
visits.forward_confirmed = lambda host, ip: False
assert post(new())["company"]["company"] is None  # a faked PTR record
visits.forward_confirmed = lambda host, ip: True
assert post(new())["company"]["company"] == "acme.in"
visits.reverse_dns = lambda ip: "vpn.notacme.in"
assert post(new())["company"]["company"] is None

# VPN, cloud and mobile addresses are never looked up or used
new_database("vpn")
calls = []
rdap.fetch = lambda ip: calls.append(ip)
for flag in ("proxy", "hosting", "mobile"):
    visits.ip_info = lambda ip, flag=flag: {**public, flag: True}
    assert post(new())["company"]["company"] is None
assert not calls
visits.ip_info = lambda ip: dict(public)

# the network owner is a weak clue that the stronger registry clue outranks
new_database("asn")
networks.DB = tmp / "networks.db"
visits.ip_info = lambda ip: {**public, "query": "203.0.114.9"}
rdap.fetch = lambda ip: None
r = post(new())["company"]
assert r["ranking"][0]["company"] == "Acme Technologies, Pvt Ltd" and r["level"] == "low" and "AS64501" in r["reasons"][0]
assert "Network owner (ASN)" in page() and "IPLocate.io" in page()
visits.ip_info = lambda ip: {**public, "query": "203.0.116.9"}
assert not post(new())["company"]["ranking"]  # an ISP
networks.DB = tmp / "no-networks.db"
visits.ip_info = lambda ip: dict(public)

# location at an office: working hours only, one organisation only
from datetime import datetime, timezone
IST = "Asia/Calcutta"
at = lambda day, hour: datetime(2026, 12, day, hour, 0, tzinfo=timezone.utc)
assert office.working_hours(IST, at(28, 5)) and not office.working_hours(IST, at(28, 21))  # Monday 10:30, Tuesday 02:30
assert not office.working_hours(IST, at(28, 14)) and not office.working_hours(IST, at(27, 5))  # Monday 19:30, Sunday
assert not office.working_hours("Nowhere/City") and not office.working_hours(None) and not office.working_hours("../etc/passwd")
fix, asked = {"lat": 22.5553, "lon": 88.3066, "accuracy": 20}, []
places = [{"name": "Acme Technologies Pvt Ltd", "office": "company"}, {"name": "ACME", "office": "it"}]
def fake(lat, lon):
    asked.append(1)
    return places
real_fetch, office.fetch = office.fetch, fake
assert office.lookup(fix, IST, now=at(28, 5)) == {"name": "Acme Technologies Pvt Ltd", "source": "OpenStreetMap"}
assert office.lookup(fix, IST, own=lambda loc: "My College", now=at(28, 5))["name"] == "My College" and len(asked) == 1
assert office.lookup(fix, IST, now=at(28, 21)) is None and office.lookup({**fix, "accuracy": 400}, IST, now=at(28, 5)) is None
assert office.lookup(None, IST) is None and office.lookup({**fix, "lat": "x"}, IST) is None and len(asked) == 1  # nothing sent
assert office.lookup(fix, IST, own=lambda loc: float("x"), now=at(28, 5))["name"] == "Acme Technologies Pvt Ltd"
places.append({"name": "Beta Ltd", "office": "company"})
shared = office.lookup(fix, IST, now=at(28, 5))
assert shared["name"] is None and len(shared["nearby"]) == min(3, shared["count"]) >= 2  # a shared building
places[:] = [{"name": "WorkHub", "office": "coworking"}]
assert office.lookup(fix, IST, now=at(28, 5)) is None
office._used["count"] = office.DAILY_LIMIT
places[:] = [{"name": "Acme", "office": "company"}]
assert office.lookup(fix, IST, now=at(28, 5)) is None  # over the daily limit
office._used["count"] = 0
def busy(lat, lon):
    raise OSError("busy")
office.fetch = busy
assert office.lookup(fix, IST, now=at(28, 5)) is None
office.fetch = fake
new_database("office")
visits.reverse_geocode, visits.OFFICES = lambda lat, lon: None, tmp / "no-offices.csv"
rdap.fetch = lambda ip: None
visits.ip_info = lambda ip: {**public, "mobile": True}  # works on mobile data, unlike the IP clues
office.working_hours = lambda zone, now=None: True
me = new()
r = post(me, location=fix, attrs={"timezone": IST})["company"]
assert r["company"] == "Acme" and r["level"] == "low" and "working hours" in r["reasons"][0]
for n in (1, 2):
    with store.connect() as con:
        con.execute("UPDATE visits SET time = ? WHERE id = ?", (f"2026-12-0{n}T11:00:00", n))
    r = post(me, location=fix, attrs={"timezone": IST})["company"]
assert r["level"] == "medium" and "3 different days" in r["reasons"][0]
assert not post(new(), attrs={"timezone": IST})["company"]["ranking"]  # location not shared
visits.ip_info = lambda ip: dict(public)

# what someone else typed is shown on the dashboard, never to another visitor
new_database("leak")
visits.reverse_dns = lambda ip: None
post(new(), email="a@beta.in")
r = post(new())
assert r["company"]["company"] is None and "beta.in" not in json.dumps(r)
assert "1. beta.in" in page()

# no cookie: recognised by fingerprint, shown as "possibly", and gone after Forget me
new_database("fp")
me = new()
first = post(me, attrs=F)
assert not first["recognised_without_cookie"] and not post(me, attrs=F)["recognised_without_cookie"]  # the cookie is enough
again = post(new(), attrs={**F, "userAgent": UA.format(141)})
assert again["recognised_without_cookie"] and again["visits_by_this_browser"] == 1  # recognised, not merged
assert "possibly the same browser as" in page() and "after one change" in page()
assert me.post("/forget").status_code == 204
assert "possibly the same browser as" not in page()
new_database("fp2")
me = new()
post(me, attrs=F)
me.post("/forget")
assert not post(new(), attrs=F)["recognised_without_cookie"]  # Forget me means forgotten
rdap.fetch = lambda ip: {**got}
new_database("forget")
me = new()
post(me)
with store.connect() as con:
    assert con.one("SELECT COUNT(*) AS n FROM rdap_cache")["n"] == 1
me.post("/forget")
with store.connect() as con:
    assert con.one("SELECT COUNT(*) AS n FROM rdap_cache")["n"] == 0  # the cached lookup of my IP too

# a slow DNS server doesn't hold the page up
import time
new_database("slow")
visits.reverse_dns = lambda ip: time.sleep(12)
began = time.monotonic()
assert post(new())["rdns"] is None and time.monotonic() - began < 11
visits.reverse_dns = lambda ip: None

# ---- evaluation
new_database("eval")
rdap.fetch = lambda ip: {**got}
post(new()); post(new(), email="x@acme.in"); post(new(), email="y@wrong.com")
(tmp / "truth.csv").write_text("visit,company,aliases\n1,acme.in,Acme Technologies Pvt Ltd\n2,acme.in,\n3,none,\n99,acme.in,\n", encoding="utf-8")
truth = evaluate.read_truth(tmp / "truth.csv")
table, used = evaluate.evaluate(app.load_visits(), truth)
table = dict(table)
assert used == 3
assert table["Typed email"]["right"] == 1 and table["Typed email"]["wrong"] == 1 and table["Typed email"]["precision"] == 0.5
assert table["RDAP / Prefix2Org"]["answers"] == 3 and table["RDAP / Prefix2Org"]["right"] == 2 and table["RDAP / Prefix2Org"]["coverage"] == 1

print("all company tests passed")
