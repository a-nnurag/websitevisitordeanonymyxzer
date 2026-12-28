"""Sign in with Google: the "server flow" of https://developers.google.com/identity/openid-connect/openid-connect

1. start()   sends the person to Google with two random values, kept in their session cookie.
2. finish()  checks them when Google sends the person back, swaps the one-time code for an ID token, and reads it.

Needs GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET. Without them the sign-in buttons are hidden.
We ask for the email address only. No access to Gmail, contacts or files, and Google's token is thrown away after reading.
"""
import base64
import hmac
import json
import os
import secrets
import time
import urllib.parse
import urllib.request

import companies

SIGN_IN_PAGE = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
MAX_AGE = 600  # seconds to finish signing in


class SignInError(Exception):
    """The message is safe to show to the visitor."""


def enabled():
    return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))


def start(session, purpose, return_url):
    """-> the Google address to send the person to. purpose ("visitor" or "owner") is handed back by finish()."""
    wait = {"purpose": purpose, "state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24), "time": int(time.time())}
    session["google"] = wait
    return SIGN_IN_PAGE + "?" + urllib.parse.urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"], "redirect_uri": return_url, "response_type": "code", "scope": "openid email",
        "state": wait["state"], "nonce": wait["nonce"], "prompt": "select_account"})  # always offer the choice of account


def finish(session, query, return_url):
    """-> (purpose, account). Raises SignInError."""
    wait = session.pop("google", None)  # works once
    if not wait or time.time() - wait["time"] > MAX_AGE or not hmac.compare_digest(query.get("state", "").encode(), wait["state"].encode()):
        raise SignInError("That sign-in expired. Please start again.")
    if "code" not in query:
        raise SignInError("Sign-in was cancelled.")
    try:
        token = exchange(query["code"], return_url)["id_token"]
        claims = read_token(token)
    except (OSError, ValueError, KeyError) as e:
        print(f"google sign-in failed: {type(e).__name__}", flush=True)  # the reply itself could hold a token, so it is not logged
        raise SignInError("Google could not be reached. Please try again.") from None
    check(claims, wait["nonce"])
    return wait["purpose"], account(claims)


def exchange(code, return_url):
    body = urllib.parse.urlencode({"code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"], "redirect_uri": return_url,
                                   "client_secret": os.environ["GOOGLE_CLIENT_SECRET"], "grant_type": "authorization_code"})
    with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=body.encode()), timeout=8) as r:
        return json.load(r)


def read_token(token):
    """The middle part of header.claims.signature.

    The signature is not checked, which Google allows only because we fetched the token from Google ourselves over HTTPS.
    Never use this on a token that came from a browser.
    """
    middle = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4)))


def check(claims, nonce):
    ok = (claims.get("iss") in ("https://accounts.google.com", "accounts.google.com")
          and claims.get("aud") == os.environ["GOOGLE_CLIENT_ID"]
          and float(claims.get("exp", 0)) > time.time()
          and hmac.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()))
    if not ok or not claims.get("sub"):
        raise SignInError("Google's answer did not match this sign-in. Please start again.")


def account(claims):
    """hd is the organisation that manages the account, so it is stronger than the text after the @."""
    email = str(claims.get("email", "")).lower() if claims.get("email_verified") is True else ""
    managed_by = companies.domain_of(str(claims.get("hd") or ""))
    company, source = (managed_by, "google") if managed_by else (companies.domain_of(email) if email else None, "google_email")
    return {"google_id": claims["sub"], "email": email, "company": company, "source": source}
