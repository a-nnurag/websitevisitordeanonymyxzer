"""The database: every table and every query is in this file.

With DATABASE_URL set (Render + Neon) it uses Postgres. Without it, a local SQLite file, so the project runs on a laptop
with no setup. The SQL is written to work on both.

  owners -> sites -> browsers -> visits -> claims
                         \\-----> ip_links

browsers  one cookie on one site. "Forget me" deletes the browser row and everything below it goes too.
visits    one page view, with the lookups for it as JSON in details.
claims    a company someone named: Google sign-in, typed email, signed link, or typed company name.
ip_links  "this IP is probably Acme", learned from claims and from company hostnames. Kept for weeks, then dropped.

Times are UTC text like 2026-12-28T17:51:00, which sorts correctly in both databases.
"""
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
CREATE TABLE IF NOT EXISTS rdap_cache (
    first_ip {ip_key} NOT NULL, last_ip {ip_key} NOT NULL, saved TEXT NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY (first_ip, last_ip));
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
    return con.one("SELECT * FROM sites WHERE public_key = ?", (public_key,))


# ---- browsers and visits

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


def visits(con, site_id, browser_id=None, limit=500):
    """Newest first, with the details unpacked."""
    only, params = (" AND browser_id = ?", (site_id, browser_id, limit)) if browser_id else ("", (site_id, limit))
    rows = con.all(f"SELECT * FROM visits WHERE site_id = ?{only} ORDER BY id DESC LIMIT ?", params)
    return [{**r, **json.loads(r["details"])} for r in rows]


NETWORK_FACTS = ("rdns", "rdns_ok", "ipinfo", "rdap", "prefix2org", "network")


def recent_lookup(con, ip, hours=24):
    """What we found out about this address earlier, so that every page view does not ask again. -> (public ip, facts) or None.
    Only facts about the address: the rest of that visit belongs to whoever made it."""
    row = con.one("SELECT public_ip, details FROM visits WHERE ip = ? AND time > ? ORDER BY id DESC LIMIT 1", (ip, in_days(-hours / 24)))
    details = json.loads(row["details"]) if row else {}
    if not details or details["ipinfo"].get("error"):
        return None
    return row["public_ip"], {k: details[k] for k in NETWORK_FACTS}


# ---- what we know about companies

def save_claim(con, visit_id, browser_id, company, source):
    con.execute("INSERT INTO claims (visit_id, browser_id, company, source) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (visit_id, source) DO UPDATE SET company = excluded.company", (visit_id, browser_id, company, source))


def claims_of_site(con, site_id, browser_id=None):
    only, params = (" AND b.id = ?", (site_id, browser_id)) if browser_id else ("", (site_id,))
    return con.all(f"SELECT c.* FROM claims c JOIN browsers b ON b.id = c.browser_id WHERE b.site_id = ?{only} ORDER BY c.id", params)


def learn_ip(con, ip, company, source, browser_id):
    """Someone at this address named their company. A repeat only moves the end date."""
    con.execute("DELETE FROM ip_links WHERE ip = ? AND company = ? AND browser_id = ?", (ip, company, browser_id))
    con.execute("INSERT INTO ip_links (ip, company, source, browser_id, seen_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                (ip, company, source, browser_id, now(), in_days(LEARN_DAYS)))


def links_for(con, site_id):
    """Every live ip_link for the addresses seen on one site."""
    return con.all("SELECT * FROM ip_links WHERE expires_at > ? AND ip IN (SELECT public_ip FROM visits WHERE site_id = ?)", (now(), site_id))


def save_office_check(con, domain, hostnames, office_ips, days):
    """office_ips: [(ip, hostname)]. Replaces what the last check found."""
    con.execute("DELETE FROM ip_links WHERE source = 'hostname' AND company = ?", (domain,))
    for ip, hostname in office_ips:
        con.execute("INSERT INTO ip_links (ip, company, source, hostname, seen_at, expires_at) VALUES (?, ?, 'hostname', ?, ?, ?)",
                    (ip, domain, hostname, now(), in_days(days)))
    con.execute("INSERT INTO office_checks VALUES (?, ?, ?, ?) ON CONFLICT (domain) DO UPDATE SET checked_at = excluded.checked_at,"
                " hostnames = excluded.hostnames, office_ips = excluded.office_ips", (domain, now(), hostnames, len({ip for ip, _ in office_ips})))


def office_checks(con):
    return con.all("SELECT * FROM office_checks ORDER BY domain")
