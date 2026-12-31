"""Combine every clue about a visitor's company into one answer with a confidence and a reason.

Each check produces clue(company, level, reason). The strongest level wins; if clues at that level name different
companies there is no single answer, only a ranking of the candidates. The levels are starting guesses: measure them with evaluate.py.
"verified" is only for a company that Google itself confirmed at sign-in. "possible" is one of several companies that fit equally
well (a shared building or address): it is listed, but never counted as an answer.
"""
import re

LEVELS = {"verified": 4, "high": 3, "medium": 2, "low": 1, "possible": 0}

LEGAL = set("ltd limited pvt private llp llc inc incorporated corp corporation co company plc gmbh ag sa bv pte pty "
            "opc the and of".split())
COMMON = set("technologies technology tech solutions services service systems software group global international "
             "india indian enterprises holdings".split())
# Holders whose name says "network operator" or "cloud", so nothing about who the visitor works for.
OPERATOR_WORDS = set("telecom telecommunication telecommunications teleservices broadband internet isp fibernet fiber fibre "
                     "cable cablenet cablevision wireless cellular mobile communications communication infocomm infotel "
                     "netcom datacom hosting cloud datacenter datacentre vpn vps colocation airtel bharti jio bsnl mtnl "
                     "vodafone hathway excitel tikona railtel sify gtpl netplus asianet comcast verizon amazon aws "
                     "digitalocean cloudflare akamai linode ovh hetzner zscaler netskope fastly datacamp contabo ctrls".split())
OPERATOR_PHRASES = ("bharat sanchar", "mahanagar telephone", "atria convergence", "den networks", "tata play",
                    "shyam spectra", "data center", "data centre", "private customer", "asia pacific network information",
                    "indian registry for internet", "national internet exchange", "internet assigned numbers",
                    "early registration", "not allocated", "reserved", "software technology park", "national informatics", "google llc",
                    "google cloud", "web werks", "static ip", "ip pool", "leased line", "customer pool", "act fibernet", "triple play")
# These run networks for themselves, whatever else their name says (Bharti Foundation, Broadway Hospital).
INSTITUTIONS = set("university college institute school academy hospital foundation bank ministry government hostel".split())
# India has thousands of small ISPs called "Something Network" or "Somenet". Calling a home user their employee is worse than
# "unknown", so these are dropped too, at the cost of a few real firms (Juniper Networks).
ISP_NAME = re.compile(r"\b(?!(?:cabinet|planet|magnet)\b)\w*nets?\b|network|\w*link\b|connect|wi ?fi|broad(?!way)|fib(?:er|re)|\bcable\b|wire|\bhost(?:ing|inger)?\b|\w+host\b"
                      r"|\bservers?\b|telnet|telecom|comtel|info(?:com|media|way)|network information cent")
ORG_WORDS = LEGAL - {"the", "and", "of", "co", "sa", "ag"} | COMMON | set(
    "university college institute school academy hospital bank ministry government department council municipal "
    "corporation foundation trust society association labs laboratories industries motors pharma insurance consultancy "
    "consulting studio media press hotel hotels airport railway railways authority board office exports foods healthcare "
    "textiles traders infotech polymers steels chemicals engineering builders developers".split())


def words(name):
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).split()


def base_name(name):
    """'ACME Technologies (India) Pvt. Ltd.' and 'acme.com' -> 'acme'. Common words stay when they come first."""
    if name and " " not in name.strip() and re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", name.strip().lower()):
        parts = name.strip().lower().split(".")
        # acme.co.in -> acme; shortcut: small list of second-level suffixes instead of the full public suffix list
        if len(parts) > 2 and parts[-2] in {"co", "com", "ac", "org", "net", "gov", "edu", "nic", "res", "gen", "firm", "ind", "mil"}:
            return parts[-3].replace("-", "")
        return parts[-2].replace("-", "")
    w = words(name)
    return "".join(x for i, x in enumerate(w) if i == 0 or x not in LEGAL | COMMON)


def initials(name):
    return "".join(x[0] for x in words(name) if x not in LEGAL)


def same_company(a, b):
    """Good enough to see whether two clues agree. A shared name alone never creates a match (see Prefix2Org, section 5)."""
    x, y = base_name(a), base_name(b)
    if not x or not y:
        return False
    return x == y or (len(x) >= 3 and x == initials(b)) or (len(y) >= 3 and y == initials(a))


def is_domain(text):
    return bool(re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", (text or "").strip().lower()))


def same_clue(a, b):
    """Do two clues mean the same organisation? c["name"] is what our companies table calls a website (added in visits.py)."""
    if any(same_company(x, y) for x in {a["company"], a.get("name")} for y in {b["company"], b.get("name")}):
        return True
    # Registry: 'Indian Institute Of Technology, Kharagpur, India'. Our table: 'Indian Institute of Technology, Kharagpur'.
    # Only with a known website on one side, and with a long name, so that two similar names never become one by chance.
    for site, other in ((a, b), (b, a)):
        name = set(words(site.get("name"))) - LEGAL
        if len(name) >= 4 and not is_domain(other["company"]) and name <= set(words(other["company"])):
            return True
    return False


def is_operator(name):
    """ISP, cloud, registry or placeholder: not an employer."""
    w = words(name)
    text = " ".join(w)
    if INSTITUTIONS & set(w) and not any(p in text for p in OPERATOR_PHRASES):
        return False
    return not w or bool(OPERATOR_WORDS & set(w)) or any(p in text for p in OPERATOR_PHRASES) or bool(ISP_NAME.search(text))


def one_company(names):
    """The first name if all of them mean one company ('acme.in', 'acme.com'), else None."""
    names = sorted(names)
    return names[0] if names and all(same_company(names[0], n) for n in names) else None


def looks_like_org(name):
    return bool(ORG_WORDS & set(words(name)))


def clue(company, level, kind, reason):
    return {"company": company, "level": level, "kind": kind, "reason": reason}


def rank(clues, top=3):
    """The likeliest companies, best first. Highest confidence wins, then the number of clues that agree.

    -> [{rank, company, website, level, label, reasons, tied}]; tied = another company has exactly the same strength, so the order is arbitrary.
    """
    groups = []
    for c in sorted(clues, key=lambda c: -LEVELS[c["level"]]):  # stable: equal clues keep their order
        group = next((g for g in groups if same_clue(g[0], c)), None)
        if group:
            group.append(c)
        else:
            groups.append([c])
    strength = lambda g: (LEVELS[g[0]["level"]], len(g))
    groups.sort(key=strength, reverse=True)
    return [{"rank": n, "company": g[0]["company"] if is_domain(g[0]["company"]) else name_of(g), "level": g[0]["level"],
             "website": next((c["company"] for c in g if is_domain(c["company"])), None),
             "label": g[0]["level"] if g[0]["level"] in ("verified", "possible") else f"{g[0]['level']} confidence", "reasons": [c["reason"] for c in g],
             "tied": sum(strength(x) == strength(g) for x in groups) > 1} for n, g in enumerate(groups[:top], 1)]


def name_of(group):
    """An official name from our companies table if there is one, otherwise what the clue says (the registry's name)."""
    return next((c["name"] for c in group if c.get("official")), group[0]["company"])


def decide(clues):
    """-> {company, level, reasons, conflict, clues, ranking}; company is None when nothing is known or the best clues disagree."""
    out = {"company": None, "level": None, "reasons": [], "conflict": False, "clues": clues, "ranking": rank(clues)}
    if all(c["level"] == "possible" for c in clues):
        return out
    top = max(LEVELS[c["level"]] for c in clues)
    best = [c for c in clues if LEVELS[c["level"]] == top]
    first = best[0]
    if any(not same_clue(first, c) for c in best[1:]):
        out["conflict"] = True
        out["reasons"] = [c["reason"] for c in best]
        return out
    agree = [c for c in clues if same_clue(first, c)]
    out.update(company=first["company"], level=first["level"], reasons=[c["reason"] for c in agree])
    return out
