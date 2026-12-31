"""Is the visitor at an office? Uses the one location they agreed to share, only on weekdays 9:00-19:00 their time.

py office.py 22.5553 88.3066      which offices and colleges are around this point

offices.csv (your own list: name,lat,lon) is tried first, then the companies table together with OpenStreetMap. Several organisations nearby (a tech park) or
a vague location give no answer. Outside working hours nothing is looked up: at night a location is a home, not an employer.
Map data (c) OpenStreetMap contributors, ODbL.
"""
import json
import sys
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import evidence

URL = "https://overpass-api.de/api/interpreter"
RADIUS = 75         # metres
MAX_ACCURACY = 100  # a vaguer fix covers too many buildings
START, END = 9, 19
DAILY_LIMIT = 90    # Overpass asks regular users to stay under 100 a day
SHARED = {"coworking", "coworking_space"}  # many employers under one name
_used = {"day": None, "count": 0}
_lock = threading.Lock()

# is_in finds a campus around the point; "around" only sees outlines, which can be far away on a big campus.
QUERY = """[out:json][timeout:6];is_in({lat},{lon})->.here;(
nwr(around:{radius},{lat},{lon})["office"]["name"];
nwr(around:{radius},{lat},{lon})["amenity"~"^(college|university)$"]["name"];
area.here["office"]["name"];area.here["amenity"~"^(college|university)$"]["name"];
);out tags 30;"""


def working_hours(zone, now=None):
    """Weekday between 9 and 19 where the visitor is. An unknown time zone counts as no."""
    try:
        local = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(zone))
    except (TypeError, ValueError, OSError, KeyError):  # ZoneInfoNotFoundError is a KeyError
        return False
    return local.weekday() < 5 and START <= local.hour < END


def _allowed():
    today = datetime.now(timezone.utc).date()
    with _lock:
        if _used["day"] != today:
            _used.update(day=today, count=0)
        _used["count"] += 1
        return _used["count"] <= DAILY_LIMIT


def fetch(lat, lon):
    """Named offices around a point. The point is rounded to about 10 m; nothing else about the visitor is sent."""
    query = QUERY.format(lat=round(lat, 4), lon=round(lon, 4), radius=RADIUS)
    req = urllib.request.Request(URL, data=urllib.parse.urlencode({"data": query}).encode(), headers={
        "User-Agent": "visitor-dashboard-college-project (github.com/a-nnurag/websitevisitordeanonymyxzer)", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=7) as r:
        return [e["tags"] for e in json.load(r).get("elements", []) if e.get("tags", {}).get("name")]


def organisations(tags):
    """Different organisations among the results. Two outlines of one campus count once."""
    found = []
    for t in tags:
        name = t["name"].strip()
        if t.get("office") not in SHARED and not any(evidence.same_company(name, f) for f in found):
            found.append(name)
    return found


def lookup(location, zone, own=None, near=None, now=None):
    """-> {name, source}, or {nearby: [names], source} when several share the place, or None. location is {lat, lon, accuracy}; own looks in offices.csv, near lists our companies within a radius."""
    try:
        lat, lon, accuracy = (float(location[k]) for k in ("lat", "lon", "accuracy"))
    except (TypeError, KeyError, ValueError, OverflowError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= accuracy <= MAX_ACCURACY) or not working_hours(zone, now):
        return None
    try:
        name = own({"lat": lat, "lon": lon, "accuracy": accuracy}) if own else None
    except (KeyError, TypeError, ValueError) as e:  # a typing mistake in offices.csv must not break the page
        print(f"offices.csv ignored: {e!r}", flush=True)
        name = None
    if name:
        return {"name": name, "source": "offices.csv"}
    if not _allowed():
        return None
    try:
        listed = [{"name": n} for n in near(lat, lon, RADIUS)] if near else []
        around = fetch(lat, lon)
        found = organisations(listed + around)
    except (OSError, ValueError) as e:  # busy or blocked: the visit is still saved
        print(f"office lookup failed: {e!r}", flush=True)
        return None
    source = "company list" if listed else "OpenStreetMap"
    if len(found) > 1 or (found and any(t.get("office") in SHARED for t in listed + around)):  # a coworking space has more companies than the map shows
        return {"name": None, "nearby": found[:3], "count": len(found), "source": source}  # nearest first
    return {"name": found[0], "source": source} if found else None


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    names = organisations(fetch(float(sys.argv[1]), float(sys.argv[2])))
    print("\n".join(names) or "nothing named here in OpenStreetMap")
    print({0: "-> no clue", 1: "-> one organisation: used as a clue"}.get(len(names), "-> several: the first three are shown as possible"))
