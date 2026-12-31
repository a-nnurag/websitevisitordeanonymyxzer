"""How often is the company answer there, and how often is it right?

1. Collect visits from people who agreed and whose company or college you know.
2. Write truth.csv: the visit number from the dashboard, the company, and other names it is registered under:
     visit,company,aliases
     12,acme.com,Acme Technologies Pvt Ltd;ACME INDIA
     13,none,                      (someone at home: the right answer is "unknown")
3. py evaluate.py            or: py evaluate.py truth.csv --csv results.csv

Or let the visitors who signed in with a company Google account be the truth, with no file to write:
     py evaluate.py --signed-in

Coverage = visits that got an answer / visits from a company. Precision = right answers / answers given.
Clues the visitor typed themselves (email) are right almost by definition, so judge the method on "IP only".
"""
import argparse
import csv
import sys

import app
import evidence

KINDS = {"google": "Google sign-in", "google_email": "Google email", "named": "Typed company", "link": "Signed link", "email": "Typed email", "cookie": "Same browser", "office": "Location at office", "referrer": "Came from their own site", "rdns": "Reverse DNS",
         "registry": "RDAP / Prefix2Org", "learned": "Learned from IP", "hostname": "Office trick", "network": "Network owner (ASN)", "dns": "DNS and SPF ranges"}
FROM_IP = ("rdns", "registry", "learned", "hostname", "network", "dns")


def read_truth(path):
    truth = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for n, r in enumerate(csv.DictReader(f), 2):
            try:
                visit = int(r["visit"])
            except (KeyError, TypeError, ValueError):
                sys.exit(f"{path} line {n}: the first column must be 'visit' with a number")
            names = [x.strip() for x in [r.get("company") or "", *(r.get("aliases") or "").split(";")] if x.strip()]
            if not names:
                sys.exit(f"{path} line {n}: no company (write 'none' for a visitor at home)")
            truth[visit] = [] if names[0].lower() == "none" else names
    return truth


def signed_in(visits):
    """Google confirmed the company of these visitors, so the other clues can be checked against it."""
    return {v["id"]: [c["company"]] for v in visits for c in v["claims"] if c["source"] == "google"}


def score(answers, truth):
    """answers: {visit: company or None}"""
    given = {v: a for v, a in answers.items() if a}
    right = sum(any(evidence.same_company(a, name) for name in truth[v]) for v, a in given.items())
    at_company = [v for v in truth if truth[v]]
    covered = sum(v in given for v in at_company)
    return {"answers": len(given), "right": right, "wrong": len(given) - right,
            "coverage": covered / len(at_company) if at_company else None, "precision": right / len(given) if given else None}


def evaluate(visits, truth):
    visits = {v["id"]: v["evidence"]["clues"] for v in visits if v["id"] in truth}
    truth = {v: truth[v] for v in visits}
    pick = lambda kinds: {v: evidence.decide([c for c in clues if c["kind"] in kinds])["company"] for v, clues in visits.items()}
    table = [(label, score(pick((kind,)), truth)) for kind, label in KINDS.items()]
    table += [("IP only (last six)", score(pick(FROM_IP), truth)), ("Everything", score(pick(tuple(KINDS)), truth))]
    return table, len(truth)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("truth", nargs="?", default="truth.csv")
    p.add_argument("--csv", help="also save the table here")
    p.add_argument("--signed-in", action="store_true", help="use Google sign-ins as the truth instead of a file")
    a = p.parse_args()
    visits = app.load_visits()
    try:
        truth = signed_in(visits) if a.signed_in else read_truth(a.truth)
    except FileNotFoundError:
        sys.exit(f"{a.truth} not found\n{__doc__}")
    table, used = evaluate(visits, truth)
    if used < len(truth):
        print(f"{len(truth) - used} visit(s) in {a.truth} are not in the database, so they were left out")
    percent = lambda x: "-" if x is None else f"{x:.0%}"
    lines = [("Evidence", "Answers", "Right", "Wrong", "Coverage", "Precision")]
    lines += [(name, s["answers"], s["right"], s["wrong"], percent(s["coverage"]), percent(s["precision"])) for name, s in table]
    print(f"{used} visits checked")
    for line in lines:
        print(f"{line[0]:<22}" + "".join(f"{str(x):>10}" for x in line[1:]))
    if used < 30:
        print("Fewer than 30 visits: treat the percentages as rough.")
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(lines)
