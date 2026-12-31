"""Run: python test_gaps.py  (no network needed). Visitors we used to miss or name wrongly, and ways to break the app, one test each."""
import json
import threading
import time

import app
import companies
import evidence
import import_companies as imp
import links
import networks
import office
import prefix2org
import rdap
import sites
import store
import visits
import web
from testing import new_database

ISP = {"isp": "Bharti Airtel", "city": "Noida"}
NET = {}  # what the lookups answer in this test


def network(**answers):
    NET.clear()
    NET.update(answers)


visits.reverse_dns = lambda ip: NET.get("rdns")
visits.forward_confirmed = lambda host, ip: True
visits.ip_info = lambda ip: {"error": "busy"} if NET.get("busy") else {"query": ip, **ISP, **NET.get("ip", {})}
visits.names_on_line = lambda ip: NET.get("names", [])
visits.reverse_geocode = lambda lat, lon: "Sector 135, Noida"
rdap.fetch = lambda ip: NET.get("rdap")
prefix2org.lookup = lambda ip: None
networks.lookup = lambda ip: NET.get("asn")
web.RATE_LIMIT = web.SCRIPT_LIMIT = sites.SCRIPT_LIMIT = 10_000
app.rate_limited.__defaults__ = (10_000, "")


def holder(name, **more):
    return {"start": "49.36.0.0", "end": "49.36.255.255", "size": 65536, "holder": name, "operator": evidence.is_operator(name), **more}


def start(name, *known):
    """An empty database with two shops and these companies. -> (visit, answer) for shop.in"""
    new_database(name)
    network()
    with store.connect() as con:
        owner = store.save_owner(con, "g", "me@x.in")
        ids = {d: store.add_site(con, owner, d, f"pk_{d}") for d in ("shop.in", "evil.com")}
        store.save_companies(con, [companies.company(d, n) for d, n in known], "test")

    def send(what, who, ip="49.36.1.5", site="shop.in", **data):
        return app.app.test_client().post(f"/t/{what}", data=json.dumps({"key": f"pk_{site}", "id": who * 22, **data}), content_type="text/plain",
                                          headers={"Origin": f"https://{site}"}, environ_base={"REMOTE_ADDR": ip})

    def answer(site="shop.in"):
        """The newest visit's result."""
        with store.connect() as con:
            return visits.load(con, ids[site])[0]["evidence"]
    return send, answer


def ranked(e):
    return [(c["company"], c["level"]) for c in e["ranking"]]


# ---- an internet provider is never the employer
send, answer = start("isp", ("acme.in", None), ("actcorp.in", "ACT"), ("tcs.com", "Tata Consultancy Services"))
network(ip={"isp": "Hemom Trading Merchant Private Limited"}, rdap=holder("HEMOM TRADING MERCHANT PRIVATE LIMITED"),
        asn={"org": "Hemom Trading Merchant Private Limited", "asn": 1, "domain": "hemom.in", "operator": False})
send("visit", "a")
assert answer()["company"] is None and ranked(answer())[0][1] == "possible"
send("visit", "b"), send("company", "b", company="acme.in"), send("visit", "a")
assert answer()["company"] == "acme.in" and answer()["level"] == "low"  # one colleague: low; and it beats the provider
send("visit", "c"), send("company", "c", company="acme.in"), send("visit", "a")
assert answer()["level"] == "medium"  # two colleagues
network(rdns="1.2.36.49.actcorp.in")
send("visit", "d", "49.36.2.1")
assert ranked(answer()) == [("actcorp.in", "possible")] and "49.actcorp" not in str(answer()["ranking"])
network(ip={"isp": "Tata Consultancy Services"}, rdap=holder("Tata Consultancy Services Limited"),
        asn={"org": "Tata Consultancy Services", "asn": 2, "domain": "tcs.com", "operator": False})
send("visit", "e", "49.36.3.1")
assert answer()["level"] == "medium"  # a known company with its own network still counts
network(ip={"isp": "Indian Institute of Technology Kanpur"}, rdap=holder("Indian Institute of Technology Kanpur"))
send("visit", "f", "49.36.4.1")
assert answer()["level"] == "medium"
for name in ("Zscaler Inc", "Google LLC", "Static IP Pool Delhi", "Software Technology Parks of India", "Contabo GmbH", "Bluehost Inc"):
    assert evidence.is_operator(name), name
for name in ("Observer Research Foundation", "Government Hostel", "Broadway Hospital", "Bharti Foundation", "Havells Cables Ltd"):
    assert not evidence.is_operator(name), name

# ---- the lookup service is busy: the other clues still count, but only a little
send, answer = start("busy", ("acme.in", None))
network(busy=True, rdns="gw.acme.in")
send("visit", "a")
assert ranked(answer()) == [("acme.in", "low")]

# ---- IPv6: colleagues share the first half of the address
send, answer = start("v6")
send("visit", "a", "2401:4900:1:2:aaaa::1"), send("company", "a", "2401:4900:1:2:bbbb::9", company="acme.in")
send("visit", "b", "2401:4900:1:2:cccc::7")
assert answer()["company"] == "acme.in"
send("visit", "c", "2401:4900:1:3::7")
assert answer()["company"] is None

# ---- mail providers are not employers; two websites of one company are one company; a new job replaces the old one
assert not any(companies.domain_of("x@" + d) for d in ("googlemail.com", "outlook.in", "zohomail.in", "ymail.com", "live.in", "yahoo.co.uk"))
assert not evidence.same_company("acme.firm.in", "zeta.firm.in")
send, answer = start("same")
for who, site in (("a", "acme.in"), ("b", "acme.com")):
    send("visit", who), send("company", who, company=site)
send("visit", "c")
assert answer()["company"] in ("acme.in", "acme.com") and answer()["level"] == "medium"
send("visit", "d", "49.36.9.9"), send("company", "d", "49.36.9.9", company="old.in")
send("visit", "d", "49.36.9.8"), send("company", "d", "49.36.9.8", company="new.in")
send("visit", "d", "49.36.9.7")
assert answer()["company"] == "new.in"

# ---- registry: the customer is sometimes written below the provider
record = lambda *lines, end="49.36.1.63": {"startAddress": "49.36.1.0", "endAddress": end, "name": "X", "remarks": [{"title": "description", "description": list(lines)}]}
customer = lambda *lines, **k: rdap.parse(record(*lines, **k), "49.36.1.5")
assert customer("Bharti Airtel Ltd", "Customer: Acme Foods Pvt Ltd")["holder"] == "Acme Foods Pvt Ltd"
assert customer("National Knowledge Network", "Gurukul Kangri University")["below"]
for line in ("12 Institute Road", "Rahul Verma", "Okhla Industrial Area Phase III", "New Delhi"):
    assert customer("Bharti Airtel Ltd", line)["operator"], line
assert customer("Bharti Airtel Ltd", "Acme Foods Pvt Ltd", end="49.36.255.255")["operator"]  # too big to be one customer's

# ---- names on the line
send, answer = start("names", ("acme.in", None))
network(rdns="proxy.gkv.ac.in")
send("visit", "a")
assert ranked(answer()) == [("gkv.ac.in", "medium")]  # only institutions can have .ac.in, so it need not be in our table
network(names=["erp.acme.in", "a-1-2-3.pool.isp.in"])
send("visit", "b", "49.36.2.2")
assert ranked(answer()) == [("acme.in", "low")]
network()
send("visit", "c", "49.36.3.3", referrer="webmail.acme.in")
assert ranked(answer()) == [("acme.in", "low")] and "Came from" in answer()["reasons"][0]
send("visit", "c", "49.36.3.3", referrer="www.acme.in")
assert "Came from" in str(answer()) or not answer()["ranking"]

# ---- signed company links work on every website
import os
os.environ["LINK_SECRET"] = "s" * 40
send("visit", "e", "49.36.5.5", link=links.make("beta.in", 1, "s" * 40))
assert answer()["company"] == "beta.in" and answer()["level"] == "high"
send("visit", "g", "49.36.6.6", link="beta.in_99999999999_" + "0" * 32)
assert answer()["company"] is None

# ---- a coworking space plus one company on the map: that one is only possible
office.working_hours, office.fetch = lambda zone, now=None: True, lambda lat, lon: [{"name": "WorkHub", "office": "coworking"}, {"name": "Acme Foods", "office": "company"}]
found = office.lookup({"lat": 28.5, "lon": 77.4, "accuracy": 20}, "Asia/Kolkata")
assert found["name"] is None and found["nearby"] == ["Acme Foods"]

# ---- DNS: an own mail server is an address too; nobody small owns a huge range
ANSWERS = {("acme.in", "MX"): ["10 mail.acme.in."], ("mail.acme.in", "A"): ["49.36.1.2"], ("acme.in", "TXT"): ["v=spf1 mx a:gw.acme.in a:relay.host.com -all"],
           ("gw.acme.in", "A"): ["49.36.1.3"], ("relay.host.com", "A"): ["8.8.8.8"], ("evil.in", "TXT"): ["v=spf1 " + " ".join(f"ip4:49.{n}.0.0/16" for n in range(9))]}
companies.dns_answers = lambda name, kind: ANSWERS.get((name, kind), [])
assert companies.dns_details("acme.in")[2] == ["49.36.1.2/32", "49.36.1.3/32"] and companies.dns_details("evil.in")[2] == []

# ---- ROR
row = {"locations.geonames_details.country_code": "IN", "status": "active", "types": "education; funder", "links.type.website": "https://www.gkv.ac.in/",
       "names.types.ror_display": "Gurukul Kangri Vishwavidyalaya", "locations.geonames_details.name": "Haridwar"}
assert imp.ror_organisation(row)["name_from"] == "official" and "lat" not in imp.ror_organisation(row) and imp.ror_organisation({**row, "status": "withdrawn"}) is None

# ---- a hostile website cannot name the company of another website's visitors
send, answer = start("hostile")
send("visit", "x", site="evil.com"), send("company", "x", site="evil.com", company="wrong.com")
send("visit", "a")
assert answer()["ranking"] == []
with store.connect() as con:
    store.save_companies(con, [companies.company("evil.in")], "visitor")
    assert store.due_for_dns(con, 10) == [] and store.due_for_office(con, 25) == []  # added by a visitor: we do not read its DNS

# ---- broken input is refused, not a crash
send, answer = start("broken")
post = lambda **k: app.app.test_client().post("/collect", json=k)
assert post(attrs={"userAgent": "Firefox/" + "9" * 4400, "canvas": "c"}).status_code == 200
assert post(attrs={"userAgent": "Mozilla Firefox/140.0", "canvas": "c"}).status_code == 200
for bad in ('{"attrs":' * 5000, "[1]", '{"fingerprint": "\\ud800"}'):
    assert app.app.test_client().post("/collect", data=bad, content_type="application/json").status_code == 400, bad[:30]
assert post(attrs={}, fingerprint="a\0b").status_code == 200
assert app.app.test_client().post("/t/visit", data=json.dumps({"key": "pk_shop.in", "id": "a" * 22}), headers={"Origin": "http://["}).status_code == 403
with store.connect() as con:
    b = store.save_browser(con, 2, "z" * 22)
    v = store.save_visit(con, 2, b, "49.36.1.1", "49.36.1.1", {})
    for shared_site in ("google.com", "indiamart.com"):
        visits.learn(con, v, b, shared_site, "google", "49.36.1.1", ISP)  # used to crash

# ---- "Forget me" during a slow lookup: nothing is saved afterwards
send, answer = start("forget")
real, inside, go_on = visits.look_up, threading.Event(), threading.Event()


def slow(*a, **k):
    inside.set()
    go_on.wait(5)
    return real(*a, **k)


visits.look_up = slow
visit = threading.Thread(target=send, args=("visit", "a"))
visit.start()
inside.wait(5)
assert send("forget", "a").status_code == 204
go_on.set()
visit.join()
visits.look_up = real
with store.connect() as con:
    assert con.all("SELECT * FROM visits") == con.all("SELECT * FROM browsers") == [] and "a" * 22 not in str(con.all("SELECT * FROM forgotten"))

# ---- a location belongs to the page that sent it, and slow services do not lose it
send, answer = start("place")
here = {"lat": 28.496, "lon": 77.4, "accuracy": 20}
send("visit", "a", page="/first"), send("visit", "a", page="/second"), send("location", "a", page="/first", location=here)
with store.connect() as con:
    second, first = store.visits(con, 2)
assert first["location"]["address"] == "Sector 135, Noida" and second["location"] is None
visits.WAIT, visits.reverse_geocode = 0.2, lambda lat, lon: time.sleep(1)
send("location", "a", page="/second", location=here)
with store.connect() as con:
    assert store.visits(con, 2)[0]["location"]["lat"] == 28.496
    con.execute("UPDATE visits SET time = ?", (store.in_days(-1),))
send("location", "a", page="/first", location={**here, "lat": 1})
with store.connect() as con:
    assert all(v["location"]["lat"] == 28.496 for v in store.visits(con, 2))  # yesterday's visits stay as they were
visits.WAIT = 9

# ---- limits: one computer, also with IPv6, cannot use up a website's day
sites.MAX_FROM_ONE_IP = 3
send, answer = start("limits")
for _ in range(5):
    send("visit", "a")
send("visit", "b", "49.36.7.7")
with store.connect() as con:
    assert len(store.visits(con, 2)) == 4
web.hits.clear()
web.time.monotonic = lambda: 9000.0
assert [web.rate_limited(f"2401:4900:1:2::{n}", 5) for n in range(7)] == [False] * 5 + [True] * 2

# ---- thousands of companies do not make a page slow
index = companies.range_index({f"c{n}.in": [f"49.{n // 256}.{n % 256}.7/32"] for n in range(20_000)})
began = time.perf_counter()
assert all(companies.company_for("49.1.2.7", index) == "c258.in" for _ in range(500)) and time.perf_counter() - began < 1


# ---- a VPN, Tor, cloud or Private Relay address never names an employer
import netlists, tempfile
from pathlib import Path as _P
db=_P(tempfile.mkdtemp())/"net.db"
n=netlists.build({"vpn":"49.36.5.0/24\n", "tor":"49.36.6.6\n", "datacenter":"13.0.0.0/8", "private_relay":"49.36.7.0/24,Noida,IN\n"}, db)
assert n==4
netlists.DB=db
assert netlists.lookup("49.36.5.9")=="vpn" and netlists.lookup("49.36.6.6")=="tor" and netlists.lookup("13.2.3.4")=="datacenter"
assert netlists.lookup("49.36.7.1")=="private_relay" and netlists.lookup("8.8.8.8") is None and netlists.lookup("not-an-ip") is None
send, answer = start("tunnel", ("acme.in", None))
network(rdns="gw.acme.in", rdap=holder("Acme Technologies Pvt Ltd"))
netlists.lookup = lambda ip: "vpn"   # this visitor is on a VPN
send("visit", "a")
assert answer()["ranking"] == []     # the office clue is dropped: a VPN address is not an office line
netlists.lookup = lambda ip: None
send("visit", "b", "49.36.2.2")
assert answer()["company"] == "acme.in"   # an ordinary address still works

print("all gap tests passed")
