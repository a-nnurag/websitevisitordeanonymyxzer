"""Signed links: put one in an email to a company, and a visit through it says which company it was sent to.

py links.py --new-secret                                  make a LINK_SECRET (set the same value here and on the server)
py links.py acme.com --base https://your-site/ --days 30  make a link

The link names a company, never a person. It can be forwarded, so it proves where the link was sent, not who clicked.
"""
import argparse
import hashlib
import hmac
import os
import secrets
import sys
import time

import companies


def _sign(text, secret):
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()[:32]


def usable(secret):
    return bool(secret) and len(secret) >= 32


def make(domain, days, secret, now=None):
    if not usable(secret):
        raise ValueError("LINK_SECRET must be at least 32 characters: py links.py --new-secret")
    clean = companies.domain_of(domain)
    if not clean:
        raise ValueError(f"{domain!r} is not a company domain")
    text = f"{clean}_{int((now or time.time()) + days * 86400)}"  # '_' can't occur in a domain
    return f"{text}_{_sign(text, secret)}"


def check(token, secret, now=None):
    """The company domain if the token is ours, unaltered and not expired, else None."""
    if not usable(secret) or not isinstance(token, str) or not token.isascii() or len(token) > 350 or token.count("_") != 2:
        return None
    text, signature = token.rsplit("_", 1)
    if not hmac.compare_digest(signature, _sign(text, secret)):
        return None
    domain, expires = text.split("_")
    return domain if int(expires) > (now or time.time()) else None


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("domain", nargs="?")
    p.add_argument("--base", default="http://localhost:5000/")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--new-secret", action="store_true")
    a = p.parse_args()
    if a.new_secret:
        print(secrets.token_hex(32))
    elif not a.domain:
        p.print_help()
    else:
        try:
            print(f"{a.base.rstrip('/')}/?c={make(a.domain, a.days, os.environ.get('LINK_SECRET'))}")
        except ValueError as e:
            sys.exit(str(e))
