"""Small helpers about the current request, shared by app.py and sites.py."""
import ipaddress
import json
import os
import re
import time

from flask import request

import store

RATE_LIMIT = 30     # posts per minute per IP
SCRIPT_LIMIT = 300  # the same for t.js, where a whole office may be reading a website from one IP


def parse_ip(text):
    try:
        ip = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def client_ip():
    """Direct peer IP, or the real visitor when the request comes through Render or the local ngrok tunnel."""
    ip = request.remote_addr
    if os.environ.get("BEHIND_PROXY"):
        # Render has several hops (its edge plus internal 10.x proxies), so counting hops can land on a private address.
        # Prefer the edge's own header, then the rightmost public X-Forwarded-For entry (visitors can add fake ones on
        # the left). Only safe where the edge sets these headers: never set BEHIND_PROXY on a directly exposed server.
        h = request.headers
        hops = [h.get("CF-Connecting-IP", ""), h.get("True-Client-IP", ""), *reversed(h.get("X-Forwarded-For", "").split(","))]
        return next((str(a) for a in map(parse_ip, hops) if a and a.is_global), ip)
    fwd = request.headers.get("X-Forwarded-For")
    if fwd and ipaddress.ip_address(ip).is_loopback:  # only trust the header from our own tunnel
        try:
            return str(ipaddress.ip_address(fwd.split(",")[-1].strip()))
        except ValueError:
            pass
    return ip


hits = {}  # internet line -> posts in the current minute


def rate_limited(ip, limit=RATE_LIMIT, what=""):
    """what: count this kind of request apart from the others."""
    # shortcut: per-process fixed window, fine for one gunicorn worker; use a shared store to scale out
    minute = int(time.monotonic() // 60)
    if hits.get("minute") != minute:
        hits.clear()
        hits["minute"] = minute
    key = what + store.line_of(ip)  # one IPv6 visitor has billions of addresses
    hits[key] = hits.get(key, 0) + 1
    return hits[key] > limit


def read_json(text):
    """The object a browser sent, or None. Characters a database cannot store are taken out."""
    try:
        data = json.loads(text)
        data = json.loads(json.dumps(data).replace("\\u0000", ""))
        json.dumps(data, ensure_ascii=False).encode()  # fails on half an emoji
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def is_https():
    return request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"  # Render and ngrok end TLS before us


def base_url():
    """Our own address, for links and for Google. Render sets RENDER_EXTERNAL_URL; PUBLIC_URL is for a custom domain."""
    return (os.environ.get("PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL") or request.host_url).rstrip("/")


def valid_cookie_id(value):
    """IDs have one shape: 22 letters, digits, - or _. Cookies are client-controlled, so anything else is ignored."""
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{22}", value) else None
