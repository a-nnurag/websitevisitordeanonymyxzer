"""Run: python test_import.py  (no network needed). The company sources, each read from a small file in its real format."""
import gzip
import io
import json
import zipfile

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

import app
import companies
import import_companies as imp
import office
import office_hosts
import rdap
import store
import visits
from testing import FOLDER, new_database


def rows():
    with store.connect() as con:
        return {r["domain"]: r for r in con.all("SELECT * FROM companies")}


# ---- names and domains
assert companies.main_domain("shop.acme.co.in") == "acme.co.in" and companies.main_domain("a.b.acme.com") == "acme.com"
assert companies.main_domain("co.in") is None and companies.main_domain("acme.business.site") is None and companies.main_domain(None) is None
assert companies.company("https://acme-foods.in/x") == {"domain": "acme-foods.in", "name": "Acme Foods", "name_from": "guess"}
assert companies.company("facebook.com/acme", "Acme") is None and companies.company("", "Acme") is None
assert imp.general_email(["priya@acme.in", "Info@acme.in"], "acme.in") == "info@acme.in"  # a person's address is never kept
assert imp.general_email(["info@other.in", "acme@gmail.com", None], "acme.in") is None and imp.general_email(None, "acme.in") is None

# ---- merging: what is known stays, gaps are filled, a real name beats a guess
new_database("merge")
with store.connect() as con:
    store.save_companies(con, [companies.company("acme.in", city="Noida")], "one")
    store.save_companies(con, [companies.company("acme.in", "Acme Foods Pvt Ltd", city="Delhi", size="11-50")], "two")
    store.save_companies(con, [companies.company("acme.in", "ACME")], "one")
    assert store.save_companies(con, (companies.company(f"c{i}.in") for i in range(1001)), "many") == 1001  # more than one batch
a = rows()["acme.in"]
assert (a["name"], a["city"], a["size"], a["sources"]) == ("Acme Foods Pvt Ltd", "Noida", "11-50", "one,two") and len(rows()) == 1002


# ---- Overture
def place(name, site, lon=77.40, lat=28.50, kind="services_and_business", emails=None):
    return {"names": {"primary": name}, "taxonomy": {"hierarchy": [kind, "x"], "primary": "x"}, "basic_category": "software_company",
            "websites": [site] if site else None, "emails": emails, "addresses": [{"locality": "Noida", "country": "IN"}],
            "bbox": {"xmin": lon, "xmax": lon, "ymin": lat, "ymax": lat}}


new_database("overture")
places = [place("Acme Foods", "https://www.acme.in/", emails=["priya@acme.in", "sales@acme.in"]), place("Cafe", "http://cafe.in", kind="food_and_drink"),
          place("Far Away", "far.in", lon=72.8, lat=19.0), place("Page", "https://facebook.com/page"), place("No site", None),
          place("Beta Labs", "beta.in", lon=77.41), place("Title Case", "title.in", kind="Food and Drink")]
places += [place("Big Bank", "bank.in", lon=77.0 + i / 100) for i in range(6)]
pq.write_table(pa.Table.from_pylist(places), FOLDER / "places.parquet")
assert imp.overture(ds.dataset(FOLDER / "places.parquet")) == "3 companies"
r = rows()
assert set(r) == {"acme.in", "beta.in", "bank.in"} and r["bank.in"]["lat"] is None  # many branches: no single place
assert (r["acme.in"]["email"], r["acme.in"]["city"], r["acme.in"]["industry"]) == ("sales@acme.in", "Noida", "Software company")
assert abs(r["acme.in"]["lat"] - 28.50) < 1e-9 and imp.monthly("overture") == "still fresh, 3 companies"

# the location clue uses the table: one company nearby is a clue, two are not
assert visits.companies_near(28.5001, 77.4001, 75) == ["Acme Foods"] and visits.companies_near(28.6, 77.4, 75) == []
office.fetch, office.working_hours = lambda lat, lon: [], lambda zone, now=None: True
here = {"lat": 28.5001, "lon": 77.4001, "accuracy": 20}
assert office.lookup(here, "Asia/Kolkata", near=visits.companies_near) == {"name": "Acme Foods", "source": "company list"}
office.fetch = lambda lat, lon: [{"name": "Another Office", "office": "company"}]
assert office.lookup(here, "Asia/Kolkata", near=visits.companies_near) == {
    "name": None, "nearby": ["Acme Foods", "Another Office"], "count": 2, "source": "company list"}
office.fetch = lambda lat, lon: [{"name": "Acme Foods Pvt Ltd", "office": "company"}]
assert office.lookup(here, "Asia/Kolkata", near=visits.companies_near)["name"] == "Acme Foods"  # the same company in both

# ---- colleges
best = companies.best_name
assert best(["Department of Chemistry Ashoka University", "Ashoka University"], "ashoka.edu.in") == "Ashoka University"
assert best(["School of Computer Science Engg and Technology, Bennett University, India"], "bennett.edu.in") == "Bennett University"
assert best(["Acme Foods Pvt Ltd", "ACME"], "acme.in") == "Acme Foods Pvt Ltd" and best(["Library Gate"], "x.in") == "Library Gate"  # no better one
new_database("colleges")
with store.connect() as con:
    store.save_companies(con, [companies.company("ashoka.edu.in", "Department of Chemistry Ashoka University", city="Sonipat")], "overture")
college = lambda name, site, country="IN", kind="college_university": {**place(name, site, lon=87.3, lat=22.3), "basic_category": kind, "addresses": [{"locality": "Town", "country": country}]}
pq.write_table(pa.Table.from_pylist([college("Hostel 5", "iitkgp.ac.in"), college("Small Private College", "spc.org"), college("Dhaka College", "dc.edu.bd", "BD"),
                                     college("A Shop", "shop.in", kind="store"), college("Law Dept", "law.edu.in", kind="school")]), FOLDER / "india.parquet")
real_get = office_hosts.get_json
office_hosts.get_json = lambda url: [{"alpha_two_code": "IN", "name": n, "domains": [d]} for n, d in (
    ("Indian Institute of Technology,  Kharagpur", "iitkgp.ac.in"), ("Ashoka University", "ashoka.edu.in"),
    ("Maulana Azad National Institute of Technology Bhopal", "manit.ac.in"))] + [{"alpha_two_code": "US", "name": "MIT", "domains": ["mit.edu"]}]
assert imp.colleges(ds.dataset(FOLDER / "india.parquet")) == "3 companies from Overture, 3 companies with an official name"
office_hosts.get_json = real_get
r = rows()
assert set(r) == {"iitkgp.ac.in", "spc.org", "law.edu.in", "ashoka.edu.in", "manit.ac.in"}
assert (r["ashoka.edu.in"]["name"], r["ashoka.edu.in"]["city"]) == ("Ashoka University", "Sonipat") and r["iitkgp.ac.in"]["name"] == "Indian Institute of Technology, Kharagpur"

# a visitor on a campus: the registry's name and the college's website are one answer, not two
import evidence
def registry(name):
    return {"holder": name, "operator": evidence.is_operator(name), "start": "", "end": "", "type": ""}


CAMPUS = {"203.110.245.60": ("Indian Institute Of Technology, Kharagpur, India", "erp.iitkgp.ac.in"),
          "14.139.241.85": ("Maulana Azad National Institute of Technology.Mata Mandir.Bhopal.M.P", "erp.manit.ac.in"),
          "14.139.241.99": ("Indian Institute Of Technology, Bombay", "hrms.iitkgp.ac.in")}  # another IIT must stay another IIT
real_look_up = visits.look_up
visits.look_up = lambda ip, location=None, zone=None: (ip, {"location": None, "rdns": None, "rdns_ok": False, "ipinfo": {"query": ip, "mobile": False},
                                                           "rdap": registry(CAMPUS[ip][0]), "prefix2org": None, "network": None, "office": None})
with store.connect() as con:
    for ip, (_, host) in CAMPUS.items():
        store.add_office_lines(con, companies.main_domain(host), [(ip, host)], 35)
got = {}
for ip in CAMPUS:
    client = app.app.test_client()
    got[ip] = client.post("/collect", json={"attrs": {}}, environ_base={"REMOTE_ADDR": ip}).json["company"]["ranking"]
one = got["203.110.245.60"]
assert [(c["company"], c["website"], c["level"], len(c["reasons"])) for c in one] == [("Indian Institute of Technology, Kharagpur", "iitkgp.ac.in", "medium", 2)], one
iiest = evidence.rank([evidence.clue("Indian Institute of Engineering Science and Technology, Shibpur", "medium", "registry", ""),
                       {**evidence.clue("iiests.ac.in", "low", "hostname", ""), "name": "IIEST Shibpur Placements", "official": False}])
assert [(c["company"], c["website"]) for c in iiest] == [("Indian Institute of Engineering Science and Technology, Shibpur", "iiests.ac.in")]
assert one[0]["about"].startswith("iitkgp.ac.in, College university")
assert [c["website"] for c in got["14.139.241.85"]] == ["manit.ac.in"] and len(got["14.139.241.99"]) == 2, got
visits.look_up = real_look_up

# ---- Foursquare
new_database("foursquare")
with store.connect() as con:
    store.save_companies(con, [companies.company("acme.in", "Acme Foods")], "overture")
def venue(name, site, kinds=("Business and Professional Services > Technology Business",), **other):
    return {"name": name, "website": site, "latitude": 28.55, "longitude": 77.35, "locality": "Noida", "email": None, "date_closed": None,
            "fsq_category_labels": list(kinds), "unresolved_flags": None, **other}


class Table:  # answers like a pyiceberg table
    def scan(self, row_filter, selected_fields):
        assert set(venue("", "")) == set(selected_fields) and "longitude" in str(row_filter)
        return self

    def to_arrow_batch_reader(self):
        return pa.Table.from_pylist([
            venue("Kappa Tech", "http://www.kappa.in", email="hello@kappa.in"), venue("ACME", "acme.in"), venue("Cafe", "cafe2.in", ["Dining and Drinking > Cafe"]),
            venue("Gone", "gone.in", date_closed="2024-01-01"), venue("Twice", "twice.in", unresolved_flags=["duplicate"]),
            venue("A School", "school.in", ["Community and Government > Education > High School"]), venue("No kind", "nokind.in", [])]).to_batches()


assert imp.foursquare() == "skipped, FOURSQUARE_TOKEN is not set" and "foursquare" not in str(imp.report())
assert imp.foursquare(Table()) == "4 companies"
r = rows()
assert {"kappa.in", "school.in", "nokind.in"} <= set(r) and not {"cafe2.in", "gone.in", "twice.in"} & set(r)
assert (r["kappa.in"]["industry"], r["kappa.in"]["email"], r["acme.in"]["name"], r["acme.in"]["sources"]) == (
    "Technology Business", "hello@kappa.in", "Acme Foods", "foursquare,overture")

# ---- People Data Labs, still zipped
text = ("country,founded,id,industry,linkedin_url,locality,name,region,size,website\n"
        "india,2015,1,food production,x,noida,acme foods,uttar pradesh,11-50,acme.in\nindia,,2,,,mumbai,far co,maharashtra,1-10,far.in\n"
        "india,,3,,,,delhi traders,delhi,1-10,https://dt.co.in\nunited states,,4,,,new delhi,us co,,1-10,us.com\nindia,,5,,,noida,no site,,1-10,\n")
with zipfile.ZipFile(FOLDER / "pdl.csv.zip", "w") as z:
    z.writestr("__MACOSX/x.csv", "junk")
    z.writestr("companies.csv", text)
assert imp.pdl(FOLDER / "pdl.csv.zip") == "2 companies"
r = rows()
assert r["dt.co.in"]["name"] == "Delhi Traders" and r["acme.in"]["size"] == "11-50" and r["acme.in"]["sources"] == "foursquare,overture,pdl"

# ---- own list
(FOLDER / "own.csv").write_text("Name,EMAIL_ADDR,Website\nA,a@gmail.com,\nB,b@own1.in,\nC,x@other.com,https://own2.io\n", encoding="utf-8")
(FOLDER / "own.txt").write_text("own3.in\n\nwww.own4.in\n", encoding="utf-8")
assert imp.from_file(FOLDER / "own.csv") == "2 companies" and imp.from_file(FOLDER / "own.txt") == "2 companies"
assert {"own1.in", "own2.io", "own3.in", "own4.in"} <= set(rows()) and "other.com" not in rows()

# ---- Common Crawl
assert imp.office_name("in.co.gamma.erp") == "erp.gamma.co.in" and imp.office_name("in.gamma.www") is None
assert imp.office_name("in.co.erp") is None and imp.office_name("in.gov.up.erp") is None and imp.office_name("in.gamma.x.erp") is None
new_database("crawl")
FILES = {"p/a.gz": ["com.x", "de.y"], "p/b.gz": ["fr.z", "in.gamma.erp", "in.gamma.www"], "p/c.gz": ["in.hosted.vpn", "in.zeta.vpn", "io.q.erp"], "p/d.gz": ["org.k.erp"]}
opened = []


def fake_open(url, timeout=0):
    if url.endswith("paths.gz"):
        return io.BytesIO(gzip.compress("\n".join(FILES).encode()))
    path = url.removeprefix(imp.DATA)
    opened.append(path)
    return io.BytesIO(gzip.compress("".join(f"{i}\t{n}\n" for i, n in enumerate(FILES[path])).encode()))


imp.urllib.request.urlopen = fake_open
OWNERS = {"49.36.1.2": "Airtel", "49.36.1.3": "Jio", "52.1.1.1": "Amazon.com"}
office_hosts.PAUSE = 0
office_hosts.address = {"erp.gamma.in": "49.36.1.2", "vpn.zeta.in": "49.36.1.3", "vpn.hosted.in": "52.1.1.1"}.get
office_hosts.get_json = lambda url, data=None, timeout=0: [{"id": "rel"}] if data is None else [
    {"query": ip, "status": "success", "isp": OWNERS[ip], "mobile": False, "proxy": False, "hosting": False} for ip in json.loads(data)]
assert imp.commoncrawl() == "2 companies" and set(rows()) == {"gamma.in", "zeta.in"}
assert opened == ["p/a.gz", "p/b.gz", "p/c.gz", "p/d.gz", "p/b.gz", "p/c.gz"]  # a first line from each, then only the files with .in
assert imp.parts_with(["p/c.gz", "p/a.gz"], "in") == ["p/c.gz", "p/a.gz"]  # not in order: read them all

# a visitor on that line, and the short description of the company
visits.reverse_dns, rdap.fetch = lambda ip: None, lambda ip: None
visits.ip_info = lambda ip: {"query": ip, "mobile": False, "isp": "Airtel"}
with store.connect() as con:
    store.save_companies(con, [companies.company("gamma.in", "Gamma Tools", size="11-50", city="Noida")], "pdl")
client = app.app.test_client()
answer = client.post("/collect", json={"attrs": {}}, environ_base={"REMOTE_ADDR": "49.36.1.2"}).json["company"]
assert answer["company"] == "gamma.in" and "erp.gamma.in" in answer["reasons"][0]
assert "Gamma Tools, 11-50 people, Noida" in client.get("/me").get_data(as_text=True)

# ---- DNS
ANSWERS = {("gamma.in", "NS"): ["ns52.domaincontrol.com.", "ns51.domaincontrol.com."], ("gamma.in", "MX"): ["10 mailstore1.secureserver.net.", "0 smtp.secureserver.net."],
           ("gamma.in", "TXT"): ['"v=spf1 ip4:49.36.1.2 ip4:10.0.0.1 " "include:secureserver.net -all"', '"other ip4:8.8.8.8"'], ("zeta.in", "MX"): ["10 mail.zeta.in."]}
companies.dns_answers = lambda domain, kind: ANSWERS.get((domain, kind), [])
assert companies.dns_details("gamma.in") == ("GoDaddy", "GoDaddy", ["49.36.1.2/32"]) and companies.dns_details("zeta.in") == (None, "own server", [])
assert companies.provider("ns-1.awsdns-02.com.", "x.in") == "Amazon" and companies.provider("dns1.smallhost.in.", "x.in") == "smallhost.in"
assert companies.update_dns() == "2 of 2 looked up" and companies.update_dns() == "0 of 0 looked up"
with store.connect() as con:
    assert store.company_ranges(con) == {"gamma.in": ["49.36.1.2/32"]} and store.due_for_office(con, 25) == ["zeta.in", "gamma.in"]  # own mail server first

# several companies fit: they are listed as possible, best three, but never counted as an answer
with store.connect() as con:
    for n in ("one", "two", "six", "ten"):
        store.add_office_lines(con, f"{n}.in", [("49.36.7.7", f"erp.{n}.in")], 35)
import evaluate
client = app.app.test_client()
answer = client.post("/collect", json={"attrs": {}}, environ_base={"REMOTE_ADDR": "49.36.7.7"}).json["company"]
assert answer["company"] is None and [c["company"] for c in answer["ranking"]] == ["one.in", "six.in", "ten.in"]
assert {c["label"] for c in answer["ranking"]} == {"possible"} and "One of 4 organisations" in answer["ranking"][0]["reasons"][0]
page = client.get("/dashboard").get_data(as_text=True)
assert "1. one.in" in page and "3. ten.in" in page
visits.look_up = lambda ip, location=None, zone=None: (ip, {"location": None, "rdns": None, "rdns_ok": False, "ipinfo": {"query": ip, "mobile": True}, "rdap": None,
    "prefix2org": None, "network": None, "office": {"name": None, "nearby": ["Acme Foods", "Beta Labs"], "count": 9, "source": "company list"}})
client = app.app.test_client()
answer = client.post("/collect", json={"attrs": {}}, environ_base={"REMOTE_ADDR": "49.36.7.8"}).json["company"]
assert [c["company"] for c in answer["ranking"]] == ["Acme Foods", "Beta Labs"] and "One of 9 organisations" in answer["ranking"][0]["reasons"][0]
visits.look_up = lambda ip, location=None, zone=None: (ip, {"location": None, "rdns": None, "rdns_ok": False, "ipinfo": {"query": ip, "mobile": True}, "rdap": None,
    "prefix2org": None, "network": None, "office": None})
app.app.test_client().post("/collect", json={"attrs": {}}, environ_base={"REMOTE_ADDR": "49.36.7.9"})
assert "Mobile internet is shared by thousands" in client.get("/dashboard").get_data(as_text=True)  # no clue at all: say why, invent nothing
print(imp.report())
assert "GoDaddy 1" in imp.report() and "commoncrawl: 2" in imp.report()
print("all import tests passed")
