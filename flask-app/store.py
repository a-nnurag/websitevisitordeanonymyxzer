"""The database: every table and every query is in this file.

With DATABASE_URL set (Render + Neon) it uses Postgres. Without it, a local SQLite file, so the project runs on a laptop
with no setup. The SQL is written to work on both.

  owners -> sites -> browsers -> visits -> claims
                         \\-----> ip_links

browsers  one cookie on one site. "Forget me" deletes the browser row and everything below it goes too.
visits    one page view, with the lookups for it as JSON in details.
claims    a company someone named: Google sign-in, typed email, signed link, or typed company name.
ip_links  "this IP is probably Acme", learned from claims and from company hostnames. Kept for weeks, then dropped.
companies one row per company website, filled by import_companies.py. Companies only, never people.

Times are UTC text like 2026-12-28T17:51:00, which sorts correctly in both databases.
"""
import hashlib
import ipaddress
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

FILE = Path(__file__).with_name("visitors.db")  # used when there is no DATABASE_URL
KEEP_DAYS = 90      # visits and cookies
LEARN_DAYS = 20     # an IP learned from a person: Indian addresses last about 20 days on average (Mishra et al., 2020)
DEMO = "demo"       # the public key of our own page, which is site number one

SCHEMA = """
CREATE TABLE IF NOT EXISTS owners (
    id {id}, google_id TEXT NOT NULL UNIQUE, email TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sites (
    id {id}, owner_id BIGINT REFERENCES owners ON DELETE CASCADE, domain TEXT NOT NULL,
    public_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS browsers (
    id {id}, site_id BIGINT NOT NULL REFERENCES sites ON DELETE CASCADE, cookie_id TEXT NOT NULL,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, UNIQUE (site_id, cookie_id));
CREATE TABLE IF NOT EXISTS visits (
    id {id}, site_id BIGINT NOT NULL REFERENCES sites ON DELETE CASCADE,
    browser_id BIGINT NOT NULL REFERENCES browsers ON DELETE CASCADE, time TEXT NOT NULL,
    ip TEXT NOT NULL, public_ip TEXT NOT NULL, page TEXT, referrer TEXT, fingerprint TEXT,
    matched_browser_id BIGINT REFERENCES browsers ON DELETE SET NULL, matched_changes INTEGER, details TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS claims (
    id {id}, visit_id BIGINT NOT NULL REFERENCES visits ON DELETE CASCADE,
    browser_id BIGINT NOT NULL REFERENCES browsers ON DELETE CASCADE, company TEXT NOT NULL, source TEXT NOT NULL,
    UNIQUE (visit_id, source));
CREATE TABLE IF NOT EXISTS ip_links (
    id {id}, ip TEXT NOT NULL, company TEXT NOT NULL, source TEXT NOT NULL, hostname TEXT,
    browser_id BIGINT REFERENCES browsers ON DELETE CASCADE, seen_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS office_checks (
    domain TEXT PRIMARY KEY, checked_at TEXT NOT NULL, hostnames INTEGER NOT NULL, office_ips INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS companies (
    domain TEXT PRIMARY KEY, name TEXT NOT NULL, name_from TEXT NOT NULL, city TEXT, lat DOUBLE PRECISION, lon DOUBLE PRECISION,
    size TEXT, industry TEXT, email TEXT, sources TEXT NOT NULL, dns TEXT, mail TEXT, ranges TEXT, dns_checked_at TEXT, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS imports (
    source TEXT PRIMARY KEY, finished_at TEXT NOT NULL, companies INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS companies_by_place ON companies (lat, lon);
CREATE TABLE IF NOT EXISTS rdap_cache (
    first_ip {ip_key} NOT NULL, last_ip {ip_key} NOT NULL, saved TEXT NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY (first_ip, last_ip));
CREATE TABLE IF NOT EXISTS forgotten (
    id_hash TEXT PRIMARY KEY, until TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS visits_by_site ON visits (site_id, id);
CREATE INDEX IF NOT EXISTS visits_by_browser ON visits (browser_id);
CREATE INDEX IF NOT EXISTS visits_by_ip ON visits (ip, id);
CREATE INDEX IF NOT EXISTS claims_by_browser ON claims (browser_id);
CREATE INDEX IF NOT EXISTS links_by_ip ON ip_links (ip);
"""
_ready = set()  # databases whose tables were already created by this process
_setup = threading.Lock()
_last_clean_up = 0.0


# ---- connection

class Connection:
    """The few calls we need, the same for both drivers. Rows are dicts."""

    def __init__(self, raw, postgres):
        self.raw, self.postgres = raw, postgres

    def execute(self, sql, params=()):
        return self.raw.execute(sql.replace("?", "%s") if self.postgres else sql, params)

    def one(self, sql, params=()):
        return self.execute(sql, params).fetchone()

    def all(self, sql, params=()):
        return self.execute(sql, params).fetchall()

    def commit(self):
        self.raw.commit()


def _open(url):
    if url:
        import psycopg  # only needed for Postgres
        from psycopg.rows import dict_row
        # Neon sleeps when idle, so the first connection can be slow. Its pooler does not keep prepared statements for us.
        return Connection(psycopg.connect(url, row_factory=dict_row, connect_timeout=15, prepare_threshold=None), True)
    raw = sqlite3.connect(FILE, timeout=15)
    raw.row_factory = lambda cursor, row: {c[0]: x for c, x in zip(cursor.description, row)}
    raw.execute("PRAGMA foreign_keys = ON")
    return Connection(raw, False)


def _create_tables(con):
    if con.postgres:
        con.execute("SELECT pg_advisory_xact_lock(715001)")  # two servers starting together must not both create them
        types = {"id": "BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY", "ip_key": 'TEXT COLLATE "C"'}
    else:
        types = {"id": "INTEGER PRIMARY KEY AUTOINCREMENT", "ip_key": "TEXT"}
    for statement in SCHEMA.format(**types).split(";"):
        if statement.strip():
            con.execute(statement)
    con.execute("INSERT INTO sites (domain, public_key, created_at) VALUES ('this page', ?, ?) ON CONFLICT (public_key) DO NOTHING", (DEMO, now()))


@contextmanager
def connect():
    """Saves everything at the end of the block, or nothing if it fails."""
    url = os.environ.get("DATABASE_URL")
    con = _open(url)
    try:
        target = url or str(FILE)
        if target not in _ready:
            with _setup:
                _create_tables(con)
                con.commit()
                _ready.add(target)
        yield con
        con.commit()
    except BaseException:
        con.raw.rollback()
        raise
    finally:
        con.raw.close()


def now():
    return in_days(0)


def in_days(days):
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="seconds").removesuffix("+00:00")


def clean_up():
    """Deletes what we promised not to keep. Runs at most once an hour."""
    global _last_clean_up
    if time.monotonic() - _last_clean_up < 3600 and _last_clean_up:
        return
    _last_clean_up = time.monotonic()
    with connect() as con:
        con.execute("DELETE FROM visits WHERE time < ?", (in_days(-KEEP_DAYS),))
        con.execute("DELETE FROM browsers WHERE last_seen < ?", (in_days(-KEEP_DAYS),))
        con.execute("DELETE FROM ip_links WHERE expires_at < ?", (now(),))
        con.execute("DELETE FROM forgotten WHERE until < ?", (now(),))


# ---- owners and sites

def save_owner(con, google_id, email):
    return con.one("INSERT INTO owners (google_id, email, created_at) VALUES (?, ?, ?)"
                   " ON CONFLICT (google_id) DO UPDATE SET email = excluded.email RETURNING id", (google_id, email, now()))["id"]


def add_site(con, owner_id, domain, public_key):
    return con.one("INSERT INTO sites (owner_id, domain, public_key, created_at) VALUES (?, ?, ?, ?) RETURNING id",
                   (owner_id, domain, public_key, now()))["id"]


def sites_of(con, owner_id):
    return con.all("SELECT sites.*, (SELECT COUNT(*) FROM visits WHERE site_id = sites.id) AS visits"
                   " FROM sites WHERE owner_id = ? ORDER BY id", (owner_id,))


def site_by_key(con, public_key):
    return con.one("SELECT sites.*, owners.email AS owner_email FROM sites LEFT JOIN owners ON owners.id = owner_id WHERE public_key = ?", (public_key,))


# ---- browsers and visits

def visits_today(con, site_id, ip=None):
    only, params = (" AND ip = ?", (site_id, in_days(-1), ip)) if ip else ("", (site_id, in_days(-1)))
    return con.one(f"SELECT COUNT(*) AS n FROM visits WHERE site_id = ? AND time > ?{only}", params)["n"]


def _hash(site_id, cookie_id):
    return hashlib.sha256(f"{site_id}:{cookie_id}".encode()).hexdigest()


def remember_forgotten(con, site_id, cookie_id):
    """"Forget me" may arrive while a visit is still being looked up. For a day we keep a hash of the random ID, so that visit is not saved."""
    con.execute("INSERT INTO forgotten VALUES (?, ?) ON CONFLICT (id_hash) DO NOTHING", (_hash(site_id, cookie_id), in_days(1)))


def was_forgotten(con, site_id, cookie_id):
    return bool(con.one("SELECT 1 AS yes FROM forgotten WHERE id_hash = ?", (_hash(site_id, cookie_id),)))


def find_browser(con, site_id, cookie_id):
    row = con.one("SELECT id FROM browsers WHERE site_id = ? AND cookie_id = ?", (site_id, cookie_id)) if cookie_id else None
    return row and row["id"]


def save_browser(con, site_id, cookie_id):
    return con.one("INSERT INTO browsers (site_id, cookie_id, first_seen, last_seen) VALUES (?, ?, ?, ?)"
                   " ON CONFLICT (site_id, cookie_id) DO UPDATE SET last_seen = excluded.last_seen RETURNING id",
                   (site_id, cookie_id, now(), now()))["id"]


def forget_browser(con, browser_id):
    """-> the public IPs it used. Its visits, claims and learned IPs are deleted with it (ON DELETE CASCADE)."""
    ips = {r["public_ip"] for r in con.all("SELECT DISTINCT public_ip FROM visits WHERE browser_id = ?", (browser_id,))}
    con.execute("DELETE FROM browsers WHERE id = ?", (browser_id,))
    return ips


def save_visit(con, site_id, browser_id, ip, public_ip, details, page=None, referrer=None, fingerprint=None, match=None):
    matched, changes = match or (None, None)
    return con.one("INSERT INTO visits (site_id, browser_id, time, ip, public_ip, page, referrer, fingerprint, matched_browser_id,"
                   " matched_changes, details) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                   (site_id, browser_id, now(), ip, public_ip, page, referrer, fingerprint, matched, changes, json.dumps(details)))["id"]


def add_location(con, visit, location, office):
    """The visitor shared a location after this visit was saved."""
    details = {**json.loads(visit["details"]), "location": location, "office": office}
    con.execute("UPDATE visits SET details = ? WHERE id = ?", (json.dumps(details), visit["id"]))


def visits(con, site_id, browser_id=None, limit=500):
    """Newest first, with the details unpacked."""
    only, params = (" AND browser_id = ?", (site_id, browser_id, limit)) if browser_id else ("", (site_id, limit))
    rows = con.all(f"SELECT * FROM visits WHERE site_id = ?{only} ORDER BY id DESC LIMIT ?", params)
    return [{**r, **json.loads(r["details"])} for r in rows]


NETWORK_FACTS = ("rdns", "rdns_ok", "ipinfo", "rdap", "prefix2org", "network", "hostnames", "looked_up_at")


def recent_lookup(con, ip, hours=24):
    """What we found out about this address earlier, so that every page view does not ask again. -> (public ip, facts) or None.
    Only facts about the address: the rest of that visit belongs to whoever made it."""
    row = con.one("SELECT public_ip, details FROM visits WHERE ip = ? AND time > ? ORDER BY id DESC LIMIT 1", (ip, in_days(-hours / 24)))
    details = json.loads(row["details"]) if row else {}
    if not details or details["ipinfo"].get("error") or details.get("looked_up_at", "") < in_days(-hours / 24):
        return None
    return row["public_ip"], {k: details.get(k) for k in NETWORK_FACTS}


# ---- what we know about companies

def save_claim(con, visit_id, browser_id, company, source):
    con.execute("INSERT INTO claims (visit_id, browser_id, company, source) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (visit_id, source) DO UPDATE SET company = excluded.company", (visit_id, browser_id, company, source))


def claims_of_site(con, site_id, browser_id=None):
    only, params = (" AND b.id = ?", (site_id, browser_id)) if browser_id else ("", (site_id,))
    return con.all(f"SELECT c.* FROM claims c JOIN browsers b ON b.id = c.browser_id WHERE b.site_id = ?{only} ORDER BY c.id", params)


def line_of(ip):
    """What one internet line has in common: the IPv4 address, or the first half of an IPv6 address (the rest changes daily per device)."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    return str(ipaddress.ip_network((address, 64), strict=False)) if address.version == 6 else ip


def learn_ip(con, ip, company, source, browser_id):
    """Someone at this address named their company. A repeat only moves the end date."""
    ip = line_of(ip)
    con.execute("DELETE FROM ip_links WHERE ip = ? AND company = ? AND browser_id = ?", (ip, company, browser_id))
    con.execute("INSERT INTO ip_links (ip, company, source, browser_id, seen_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                (ip, company, source, browser_id, now(), in_days(LEARN_DAYS)))


def links_for(con, site_id):
    """Every live ip_link for the lines seen on one site. Typed emails count only on the website that collected them, because a
    hostile website could send invented ones. What Google confirmed and what public DNS says count everywhere."""
    lines, found = {line_of(r["public_ip"]) for r in con.all("SELECT DISTINCT public_ip FROM visits WHERE site_id = ?", (site_id,))}, []
    for batch in _in_batches(lines):
        found += con.all("SELECT l.* FROM ip_links l LEFT JOIN browsers b ON b.id = l.browser_id WHERE l.expires_at > ?"
                         f" AND (l.source IN ('hostname', 'google', 'google_email') OR b.site_id = ?) AND l.ip IN ({_marks(len(batch))}) ORDER BY l.id",
                         (now(), site_id, *batch))
    return found


def add_office_lines(con, domain, office_ips, days):
    """office_ips: [(ip, hostname)]. The same hostname again replaces its old entry."""
    for ip, hostname in office_ips:
        con.execute("DELETE FROM ip_links WHERE source = 'hostname' AND hostname = ?", (hostname,))
        con.execute("INSERT INTO ip_links (ip, company, source, hostname, seen_at, expires_at) VALUES (?, ?, 'hostname', ?, ?, ?)",
                    (ip, domain, hostname, now(), in_days(days)))


def save_office_check(con, domain, hostnames, office_ips, days):
    """A full check of one company. Replaces everything found for it before."""
    con.execute("DELETE FROM ip_links WHERE source = 'hostname' AND company = ?", (domain,))
    add_office_lines(con, domain, office_ips, days)
    con.execute("INSERT INTO office_checks VALUES (?, ?, ?, ?) ON CONFLICT (domain) DO UPDATE SET checked_at = excluded.checked_at,"
                " hostnames = excluded.hostnames, office_ips = excluded.office_ips", (domain, now(), hostnames, len({ip for ip, _ in office_ips})))


def office_checks(con):
    return con.all("SELECT * FROM office_checks ORDER BY domain")


# ---- companies

COMPANY = ("domain", "name", "name_from", "city", "lat", "lon", "size", "industry", "email", "sources", "updated_at")
MAIL_RULES_CHANGED = "2026-12-31T10:00:00"
NAME_FROM = ("guess", "source", "official")  # how much a name is worth, best last
BATCH = 400  # rows per statement


def _marks(count):
    return ", ".join("?" * count)


def _in_batches(items, size=BATCH):
    items = list(items)
    return (items[i:i + size] for i in range(0, len(items), size))


def merged(old, new):
    """Two sources about one company. What we already know stays; empty fields are filled. An official name beats a source's, which beats a guess."""
    if not old:
        return new
    from companies import best_name  # here, because companies.py imports this file
    row = {k: old[k] if old.get(k) not in (None, "") else new.get(k) for k in COMPANY}
    before, after = NAME_FROM.index(old["name_from"]), NAME_FROM.index(new["name_from"])
    if after > before:
        row.update(name=new["name"], name_from=new["name_from"])
    elif after == before:
        row["name"] = best_name([old["name"], new["name"]], old["domain"])
    row["sources"] = ",".join(sorted(set(old["sources"].split(",")) | set(new["sources"].split(","))))
    row["updated_at"] = new["updated_at"]
    return row


def save_companies(con, rows, source):
    """rows: [{domain, name, name_from, ...}], one per domain. Returns how many."""
    count = 0
    for batch in _in_batches(rows):
        known = companies(con, [r["domain"] for r in batch])
        full = [merged(known.get(r["domain"]), {**dict.fromkeys(COMPANY), **r, "sources": source, "updated_at": now()}) for r in batch]
        con.execute(f"INSERT INTO companies ({', '.join(COMPANY)}) VALUES " + ", ".join([f"({_marks(len(COMPANY))})"] * len(full))
                    + " ON CONFLICT (domain) DO UPDATE SET " + ", ".join(f"{c} = excluded.{c}" for c in COMPANY[1:]),
                    [row[c] for row in full for c in COMPANY])
        con.commit()  # a long import that is stopped keeps what it has
        count += len(full)
    return count


def companies(con, domains):
    """-> {domain: row} for the ones we know."""
    found = {}
    for batch in _in_batches(set(domains)):
        found.update((r["domain"], r) for r in con.all(f"SELECT * FROM companies WHERE domain IN ({_marks(len(batch))})", batch))
    return found


def companies_in_box(con, south, north, west, east):
    return con.all("SELECT domain, name, lat, lon FROM companies WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?", (south, north, west, east))


def company_ranges(con):
    """-> {domain: [network, ...]} for companies that publish their own addresses in DNS."""
    return {r["domain"]: json.loads(r["ranges"]) for r in con.all("SELECT domain, ranges FROM companies WHERE ranges IS NOT NULL")}


def save_dns(con, domain, dns, mail, ranges):
    con.execute("UPDATE companies SET dns = ?, mail = ?, ranges = ?, dns_checked_at = ? WHERE domain = ?",
                (dns, mail, json.dumps(ranges) if ranges else None, now(), domain))


def due_for_dns(con, limit, days=90):
    return [r["domain"] for r in con.all("SELECT domain FROM companies WHERE sources <> 'visitor' AND (dns_checked_at IS NULL OR dns_checked_at < ?"
                                         " OR (mail = 'own server' AND dns_checked_at < ?))"  # checked before we also looked up mail servers
                                         " ORDER BY CASE WHEN mail = 'own server' THEN 0 WHEN domain LIKE '%%.in' THEN 1 ELSE 2 END,"
                                         " COALESCE(dns_checked_at, ''), domain LIMIT ?", (in_days(-days), MAIL_RULES_CHANGED, limit))]


def due_for_office(con, days):
    """Never checked first. Among those, companies with their own mail server: they do run machines of their own."""
    return [r["domain"] for r in con.all(
        "SELECT c.domain FROM companies c LEFT JOIN office_checks o ON o.domain = c.domain WHERE c.sources <> 'visitor' AND (o.checked_at IS NULL OR o.checked_at < ?)"
        " ORDER BY COALESCE(o.checked_at, ''), CASE WHEN c.mail = 'own server' THEN 0 ELSE 1 END, c.domain", (in_days(-days),))]


def save_import(con, source, count):
    con.execute("INSERT INTO imports VALUES (?, ?, ?) ON CONFLICT (source) DO UPDATE SET finished_at = excluded.finished_at,"
                " companies = excluded.companies", (source, now(), count))


def imports(con):
    return {r["source"]: r for r in con.all("SELECT * FROM imports")}
