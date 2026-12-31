"""Shared by the tests: a new, empty database each time it is asked for one.

SQLite by default. To test on Postgres: TEST_DATABASE_URL=postgresql://localhost/test python test_app.py
"""
import os
import tempfile
from pathlib import Path

import store
import netlists
import visits

FOLDER = Path(tempfile.mkdtemp())
URL = os.environ.get("TEST_DATABASE_URL")
for name in ("DATABASE_URL", "DASHBOARD_PASSWORD", "BEHIND_PROXY", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "OWNER_EMAILS", "RENDER", "PUBLIC_URL", "FOURSQUARE_TOKEN"):
    os.environ.pop(name, None)  # never test against real settings or the real database


def new_database(name):
    if not URL:
        store.FILE = FOLDER / f"{name}.db"
        return
    import psycopg
    with psycopg.connect(URL, autocommit=True) as con:
        con.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
        con.execute(f'CREATE SCHEMA "{name}"')
    os.environ["DATABASE_URL"] = f"{URL}?options=-csearch_path%3D{name}"
    store._ready.clear()


def everything_stored():
    """All rows as text, to check that something was never saved."""
    with store.connect() as con:
        return str([con.all(f"SELECT * FROM {t}") for t in ("owners", "sites", "browsers", "visits", "claims", "ip_links", "rdap_cache")])


visits.names_on_line = lambda ip: []  # tests never use the network
