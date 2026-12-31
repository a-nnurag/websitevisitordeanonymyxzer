"""Fill the companies table from free, open sources. Companies in and around Delhi (NCR), except colleges and commoncrawl: all of India.

python3 import_companies.py overture                 Overture Maps: name, website, city, map point, general email
python3 import_companies.py foursquare               Foursquare OS Places: the same, needs a free token in FOURSQUARE_TOKEN
python3 import_companies.py colleges                 colleges and universities all over India, from an open list and Overture
python3 import_companies.py ror                      official names of Indian universities, colleges, laboratories and hospitals
python3 import_companies.py pdl companies.csv.zip    People Data Labs' free company file: name, website, size, industry, city
python3 import_companies.py commoncrawl              names like erp.acme.in that sit on an ordinary internet line (the office trick, backwards)
python3 import_companies.py file my_list.csv         your own list: a .txt with one website per line, or a .csv with a website column
python3 import_companies.py dns --limit 5000         who runs each company's DNS and mail (GoDaddy, Hostinger, own server, ...)
python3 import_companies.py report                   what is in the table

They write to the database that the app uses: Neon when DATABASE_URL is set, otherwise visitors.db.
Running one again adds what is new. Companies only: emails that look like a person's are skipped.

Credits: Overture Maps Foundation (CDLA Permissive 2.0 and Apache 2.0), Foursquare OS Places (Apache 2.0),
People Data Labs (CC BY 4.0), Common Crawl, university-domains-list by Hipo (MIT), Research Organization Registry (CC0).
"""
import argparse
import csv
import gzip
import io
import os
import random
import re
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import companies
import office_hosts
import store

WEST, EAST, SOUTH, NORTH = 76.80, 77.75, 28.20, 28.95  # Delhi, Noida, Greater Noida, Ghaziabad, Gurugram, Faridabad
CITIES = {"delhi", "new delhi", "noida", "greater noida", "ghaziabad", "gurgaon", "gurugram", "faridabad"}
GENERAL_EMAIL = re.compile(r"(info|contact|contactus|sales|hello|office|admin|support|help|care|enquiry|enquiries|inquiry|query|mail|hr|careers"
                           r"|accounts|marketing|business|service|customercare|reception|exports?|purchase)\d*", re.I)
MONTHLY_DAYS = 30
# Raise a date when the rules of that source change, so that it is read once more.
RULES_CHANGED = {"commoncrawl": "2026-12-31T10:00:00"}


def save(source, rows):
    """One row per website. The first one wins; later ones fill its gaps."""
    unique = {}
    for r in rows:
        if r:
            old = unique.get(r["domain"])
            unique[r["domain"]] = {**r, **{k: v for k, v in old.items() if v not in (None, "")},
                                   "name": companies.best_name([old["name"], r["name"]], r["domain"])} if old else r
    with store.connect() as con:
        count = store.save_companies(con, unique.values(), source)
        store.save_import(con, source, count)
    return f"{count} companies"


def monthly(source):
    """For the build on Render: large sources change once a month at most."""
    with store.connect() as con:
        last = store.imports(con).get(source)
    if last and last["finished_at"] > max(RULES_CHANGED.get(source, "2026-12-30T15:00:00"), store.in_days(-MONTHLY_DAYS)):
        return f"still fresh, {last['companies']} companies"
    return SOURCES[source]()  # it notes the date itself, once it has really finished


def general_email(emails, domain):
    """info@acme.in is the company's; priya@acme.in is a person's and is not kept."""
    for email in emails or []:
        name, _, host = str(email).strip().lower().partition("@")
        if GENERAL_EMAIL.fullmatch(name) and companies.main_domain(host) == domain:
            return f"{name}@{host}"


# ---- Overture Maps: places with a website, from Meta, Microsoft, Foursquare and others

BUCKET = "overturemaps-us-west-2/release"
NOT_OFFICES = {"food_and_drink", "lodging", "travel_and_transportation", "sports_and_recreation", "cultural_and_historic", "shopping",
               "arts_and_entertainment", "geographic_entities", "lifestyle_services", "community_and_government"}
MANY_BRANCHES = 5  # a bank with 40 branches has no single location


def overture(files=None):
    return save("overture", one_place_each([r for p in overture_places((WEST, EAST, SOUTH, NORTH), files) if (r := overture_company(p))]))


def overture_places(box, files=None):
    """Every place inside the box, one at a time."""
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    west, east, south, north = box
    if files is None:
        from pyarrow import fs
        s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")
        releases = [f.base_name for f in s3.get_file_info(fs.FileSelector(BUCKET)) if re.match(r"\d{4}-\d\d-\d\d", f.base_name)]
        files = ds.dataset(f"{BUCKET}/{max(releases)}/theme=places/type=place/", filesystem=s3, format="parquet")
    # The file is sorted by place, so this reads only the parts around the box and not all 88 million rows.
    here = ((pc.field("bbox", "xmin") >= west) & (pc.field("bbox", "xmax") <= east)
            & (pc.field("bbox", "ymin") >= south) & (pc.field("bbox", "ymax") <= north))
    columns = [c for c in ("names", "taxonomy", "basic_category", "websites", "emails", "addresses", "bbox") if c in files.schema.names]
    for batch in files.to_batches(columns=columns, filter=here, batch_size=5000):
        yield from batch.to_pylist()


def one_place_each(found):
    """A company with many branches keeps its name and website, but not the place of one branch."""
    branches = Counter(r["domain"] for r in found)
    return [{**r, "lat": None, "lon": None, "city": None} if branches[r["domain"]] > MANY_BRANCHES else r for r in found]


def overture_company(place):
    kinds = [str(k).lower().replace(" ", "_") for k in (place.get("taxonomy") or {}).get("hierarchy") or []]
    if not place.get("websites") or (kinds and kinds[0] in NOT_OFFICES):
        return None
    row = companies.company(place["websites"][0], (place.get("names") or {}).get("primary"))
    if not row:
        return None
    box, address = place["bbox"], (place.get("addresses") or [{}])[0]
    row.update(lat=(box["ymin"] + box["ymax"]) / 2, lon=(box["xmin"] + box["xmax"]) / 2, city=address.get("locality"),
               industry=(place.get("basic_category") or "").replace("_", " ").capitalize() or None,
               email=general_email(place.get("emails"), row["domain"]))
    return row


# ---- colleges and universities, all of India

INDIA = (68.0, 97.5, 6.5, 37.2)  # a box, so the neighbours are taken out by the country in the address
UNIVERSITIES = "https://raw.githubusercontent.com/Hipo/university-domains-list/master/world_universities_and_domains.json"
ACADEMIC = (".ac.in", ".edu.in", ".res.in", ".edu")


def colleges(files=None):
    places = (overture_company(p) for p in overture_places(INDIA, files)
              if p.get("websites") and (p.get("addresses") or [{}])[0].get("country") == "IN" and is_college(p))
    count = save("colleges", one_place_each([r for r in places if r]))
    official = []
    for u in office_hosts.get_json(UNIVERSITIES):
        for domain in u["domains"] if u["alpha_two_code"] == "IN" else ():
            row = companies.company(domain, industry="College university")
            if row:
                official.append({**row, "name": " ".join(u["name"].split()), "name_from": "official"})
    return f"{count} from Overture, {save('universities', official)} with an official name"


# ---- ROR: the open registry of research organisations (CC0). 41 MB zipped, so read line by line.

ROR_LIST = "https://api.github.com/repos/ror-community/ror-data/contents"
ROR_FILE = "https://raw.githubusercontent.com/ror-community/ror-data/main/{}"
ROR_KNOWN = "v2.17-2026-12-14-ror-data.zip"  # when the list cannot be read


def ror(path=None):
    """Official names of Indian universities, colleges, laboratories and hospitals."""
    if path:
        with open_text(path) as f:
            return save("ror", map(ror_organisation, csv.DictReader(f)))
    try:
        files = [f["name"] for f in office_hosts.get_json(ROR_LIST) if re.fullmatch(r"v2\.\d+-.*-ror-data\.zip", f["name"])]
        name = max(files, key=lambda n: int(n.split(".")[1].split("-")[0]))
    except (OSError, ValueError, TypeError, KeyError):
        name = ROR_KNOWN
    with tempfile.NamedTemporaryFile(suffix=".zip") as copy:
        with urllib.request.urlopen(ROR_FILE.format(name), timeout=120) as r:
            shutil.copyfileobj(r, copy)
        copy.flush()
        return ror(copy.name)


def ror_organisation(r):
    if r["locations.geonames_details.country_code"] != "IN" or r["status"] != "active":
        return None
    # Its map point is the middle of the city, not the campus, so only the city is kept.
    kind = r["types"].split(";")[0].strip().capitalize()
    return companies.company(r["links.type.website"], r["names.types.ror_display"], name_from="official", city=r["locations.geonames_details.name"],
                             industry="College university" if kind == "Education" else kind or None)


def is_college(place):
    return place.get("basic_category") == "college_university" or (companies.domain_of(place["websites"][0]) or "").endswith(ACADEMIC)


# ---- Foursquare OS Places: an Iceberg table, so only the needed columns and parts are read

FOURSQUARE = {"type": "rest", "uri": "https://catalog.h3-hub.foursquare.com/iceberg", "warehouse": "places",
              "header.content-type": "application/vnd.api+json", "rest-metrics-reporting-enabled": "false"}  # as places.foursquare.com says
FOURSQUARE_TABLE = "datasets.places_os"
OFFICE_KINDS = ("Business and Professional Services", "Health and Medicine", "Community and Government > Education")
BAD_FLAGS = {"closed", "duplicate", "delete", "privatevenue", "inappropriate", "doesnt_exist"}


def foursquare(table=None):
    from pyiceberg.expressions import And, GreaterThanOrEqual, LessThanOrEqual, NotNull
    if table is None:
        from pyiceberg.catalog import load_catalog
        token = os.environ.get("FOURSQUARE_TOKEN")
        if not token:
            return "skipped, FOURSQUARE_TOKEN is not set"
        table = load_catalog("places", token=token, **FOURSQUARE).load_table(FOURSQUARE_TABLE)
    here = And(GreaterThanOrEqual("longitude", WEST), LessThanOrEqual("longitude", EAST),
               GreaterThanOrEqual("latitude", SOUTH), LessThanOrEqual("latitude", NORTH), NotNull("website"))
    scan = table.scan(row_filter=here, selected_fields=("name", "latitude", "longitude", "locality", "website", "email", "date_closed",
                                                        "fsq_category_labels", "unresolved_flags"))
    found = [r for batch in scan.to_arrow_batch_reader() for r in map(foursquare_company, batch.to_pylist()) if r]
    return save("foursquare", one_place_each(found))


def foursquare_company(place):
    kinds = place.get("fsq_category_labels") or []
    if place.get("date_closed") or BAD_FLAGS & set(place.get("unresolved_flags") or []) or (kinds and not kinds[0].startswith(OFFICE_KINDS)):
        return None
    row = companies.company(place["website"], place.get("name"))
    if row:
        row.update(lat=float(place["latitude"]), lon=float(place["longitude"]), city=place.get("locality"),
                   industry=kinds[0].split(" > ")[-1] if kinds else None, email=general_email([place.get("email")], row["domain"]))
    return row


# ---- People Data Labs: one big CSV of the world's companies

def pdl(path):
    """Download the free file from peopledatalabs.com/company-dataset first. A .zip can stay zipped."""
    with open_text(path) as f:
        return save("pdl", (pdl_company(r) for r in csv.DictReader(f) if (r.get("country") or "").lower() == "india"))


def pdl_company(r):
    city = (r.get("locality") or "").strip().lower()
    if city not in CITIES and (r.get("region") or "").strip().lower() != "delhi":
        return None
    return companies.company(r.get("website") or r.get("domain"), (r.get("name") or "").title(), city=city.title() or "Delhi",
                             size=r.get("size") or None, industry=(r.get("industry") or "").capitalize() or None)


def open_text(path):
    """A .csv, or the first .csv inside a .zip, read line by line because it can be several GB."""
    path = Path(path)
    if path.suffix != ".zip":
        return path.open(encoding="utf-8-sig", errors="replace", newline="")
    archive = zipfile.ZipFile(path)
    name = next(n for n in archive.namelist() if n.endswith(".csv") and not n.startswith("__MACOSX"))
    return io.TextIOWrapper(archive.open(name), encoding="utf-8-sig", errors="replace", newline="")


# ---- Common Crawl: every website name it saw, here used to find offices

GRAPHS = "https://index.commoncrawl.org/graphinfo.json"
DATA = "https://data.commoncrawl.org/"
# Machines that a small office or college runs itself. No "mail" or "webmail": hosting companies give those to every customer.
OFFICE_NAMES = set("erp erp1 erp2 vpn vpn1 vpn2 sslvpn tally nas cctv dvr nvr rdp remote office gateway hrms biometric attendance ras rds citrix"
                   " fw firewall router proxy gw owa exchange eoffice intranet hris ess payroll crm ems his hims pacs lims pos sap wms mis"
                   " lms moodle library opac koha dspace libsys elibrary fees camera backup fileserver ftp1 server server1 srv ticket helpdesk"
                   " tender store1 branch ho factory plant hrm timesheet pbx voip asterisk ldap wifi hotspot nagios zabbix unifi".split())
NOT_COMPANIES = (".gov.in", ".nic.in", ".mil.in")


def commoncrawl(limit=20_000, ending="in", seconds=900):
    """Names like erp.acme.in -> which ones point to an ordinary line -> save the company and its line."""
    release = office_hosts.get_json(GRAPHS)[0]["id"]
    with urllib.request.urlopen(f"{DATA}projects/hyperlinkgraph/{release}/host/{release}-host-vertices.paths.gz", timeout=60) as r:
        paths = gzip.decompress(r.read()).decode().split()
    names = set()
    for path in parts_with(paths, ending):
        print(f"reading {path.rsplit('/', 1)[-1]}", flush=True)
        names |= {n for n in map(office_name, lines_of(path)) if n and n.endswith("." + ending)}
    print(f"{len(names)} names like erp.*.{ending}", flush=True)
    chosen = random.sample(sorted(names), min(limit, len(names)))  # at random, so stopping early still leaves a fair sample
    chosen.sort(key=lambda n: not n.endswith(ACADEMIC))  # colleges first: most of our visitors are students
    return save_office_names(chosen, seconds)


def lines_of(path, count=None):
    """Lines of a gzip file on the web, without keeping it on disk. Each line is: number, tab, name written backwards."""
    with urllib.request.urlopen(DATA + path, timeout=120) as r, gzip.open(r, "rt", encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if count and i >= count:
                return
            yield line.rstrip("\n").split("\t")[-1]


def parts_with(paths, ending):
    """The names run from A to Z over all files, so 'in.acme.erp' sits in one or two of them. If they ever do not, read every file."""
    first = [next(lines_of(p, 1), "") for p in paths]
    if first != sorted(first):
        return paths
    return [p for i, p in enumerate(paths) if first[i] < ending + "/" and (i + 1 == len(paths) or first[i + 1] >= ending + ".")]


def office_name(backwards):
    """'in.co.acme.erp' -> 'erp.acme.co.in'; None for every other kind of name."""
    parts = backwards.split(".")[::-1]
    host = ".".join(parts)
    if parts[0] not in OFFICE_NAMES or host.endswith(NOT_COMPANIES):
        return None
    return host if companies.main_domain(host) == ".".join(parts[1:]) else None


def save_office_names(names, seconds=1500):
    rows, lines, began = {}, {}, time.monotonic()
    for i in range(0, len(names), 2000):
        if time.monotonic() - began > seconds:
            break
        if i:
            time.sleep(office_hosts.PAUSE)
        for ip, host in office_hosts.on_a_line(office_hosts.addresses(names[i:i + 2000], workers=64)):
            domain = companies.main_domain(host)
            rows[domain] = companies.company(domain)
            lines.setdefault(domain, []).append((ip, host))
        print(f"{min(i + 2000, len(names))} of {len(names)} names checked, {len(rows)} companies on an ordinary line", flush=True)
    result = save("commoncrawl", rows.values())
    with store.connect() as con:
        for domain, found in lines.items():
            store.add_office_lines(con, domain, found, office_hosts.KEEP_DAYS)
    return result


# ---- your own list

def from_file(path):
    with open_text(path) as f:
        if str(path).endswith(".txt"):
            return save("own list", map(companies.company, f))
        reader = csv.DictReader(f)
        columns = {key: next((c for c in reader.fieldnames or [] if key in c.lower()), None) for key in ("website", "domain", "email", "name")}
        site = columns["website"] or columns["domain"] or columns["email"]
        if not site:
            sys.exit(f"{path}: no website, domain or email column, so there is nothing to look up")
        backup = columns["email"] or site
        return save("own list", (companies.company(r[site], columns["name"] and r[columns["name"]])
                                 or companies.company(r[backup], columns["name"] and r[columns["name"]]) for r in reader))


def report():
    with store.connect() as con:
        count = lambda where: con.one(f"SELECT COUNT(*) AS n FROM companies WHERE {where}")["n"]
        out = [f"{count('domain IS NOT NULL')} companies", f"  {count("name_from = 'source'")} with a real name, the rest guessed from the website",
               f"  {count('lat IS NOT NULL')} with a map point", f"  {count('size IS NOT NULL')} with a size", f"  {count('email IS NOT NULL')} with a general email"]
        out += [f"{r['source']}: {r['companies']} on {r['finished_at'][:10]}" for r in store.imports(con).values()]
        for title, column in (("Website DNS", "dns"), ("Mail", "mail")):
            top = con.all(f"SELECT {column} AS who, COUNT(*) AS n FROM companies WHERE {column} IS NOT NULL GROUP BY {column} ORDER BY n DESC, who LIMIT 8")
            out.append(f"{title}: " + (", ".join(f"{r['who']} {r['n']}" for r in top) or "not looked up yet"))
    return "\n".join(out)


SOURCES = {"overture": overture, "foursquare": foursquare, "colleges": colleges, "ror": ror, "pdl": pdl, "commoncrawl": commoncrawl, "file": from_file, "report": report, "dns": companies.update_dns}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", choices=SOURCES)
    p.add_argument("path", nargs="?", help="the file, for pdl and file")
    p.add_argument("--limit", type=int, help="for dns and commoncrawl")
    a = p.parse_args()
    if a.source in ("pdl", "file") and not a.path:
        p.error(f"{a.source} needs a file: python3 import_companies.py {a.source} FILE")
    began = time.monotonic()
    options = {"limit": a.limit} if a.limit and a.source in ("dns", "commoncrawl") else {}
    print(SOURCES[a.source](*([a.path] if a.path else []), **options))
    if a.source != "report":
        print(f"took {time.monotonic() - began:.0f} seconds")
