"""What one company looks like, and what its DNS says about it.

python3 companies.py     the daily update: new startups, DNS details, then the other lists (Render runs this when it builds)

The companies themselves are in the database (store.py) and come from import_companies.py.
"""
import ipaddress
import json
import os
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import evidence
import store

YC_URL = "https://yc-oss.github.io/api/companies/all.json"
MAX_ADDRESSES = 65536  # the most IPv4 addresses we believe a company publishes for itself
DNS_URL = "https://dns.google/resolve?name={}&type={}"
FREE_MAIL = {"gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "outlook.com", "hotmail.com", "live.com",
             "rediffmail.com", "icloud.com", "protonmail.com", "proton.me", "aol.com", "zoho.com",
             "googlemail.com", "outlook.in", "hotmail.co.uk", "hotmail.fr", "hotmail.in", "live.in", "live.co.uk", "msn.com", "ymail.com",
             "rocketmail.com", "yahoo.co.uk", "yahoo.fr", "yahoo.ca", "yahoo.de", "me.com", "mac.com", "pm.me", "zohomail.in", "zohomail.com",
             "gmx.com", "gmx.net", "gmx.de", "web.de", "mail.com", "mail.ru", "yandex.com", "yandex.ru", "qq.com", "163.com", "126.com",
             "fastmail.com", "tutanota.com", "tuta.io", "duck.com", "hey.com", "rediff.com", "indiatimes.com", "sify.com", "in.com",
             "privaterelay.appleid.com", "mailinator.com", "yopmail.com", "guerrillamail.com", "10minutemail.com", "temp-mail.org"}
# acme.co.in is a company; co.in is not.
SECOND_LEVEL = {"co", "com", "net", "org", "gen", "firm", "ind", "ac", "edu", "res", "gov", "nic", "mil"}
# Pages on these belong to a company, but the domain does not.
SHARED_SITES = {"facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "youtube.com", "youtu.be", "google.com", "goo.gl",
                "business.site", "wa.me", "whatsapp.com", "linktr.ee", "bit.ly", "justdial.com", "indiamart.com", "tradeindia.com",
                "sulekha.com", "practo.com", "zomato.com", "swiggy.com", "magicbricks.com", "99acres.com", "blogspot.com", "blogspot.in",
                "wordpress.com", "wixsite.com", "weebly.com", "webs.com", "godaddysites.com", "negocio.site", "ueniweb.com", "netlify.app",
                "vercel.app", "github.io", "ddns.net", "no-ip.org", "no-ip.biz", "hopto.org", "zapto.org", "sytes.net", "dyndns.org", "duckdns.org",
                "synology.me", "myqnapcloud.com", "hik-connect.com", "myshopify.com", "amazon.in", "flipkart.com", "t.me", "telegram.me", "pinterest.com"}
# The end of a DNS or mail server's name -> who runs it.
PROVIDERS = {"domaincontrol.com": "GoDaddy", "secureserver.net": "GoDaddy", "hostinger.com": "Hostinger", "hostinger.in": "Hostinger", "dns-parking.com": "Hostinger",
             "google.com": "Google", "googlemail.com": "Google", "googledomains.com": "Google", "outlook.com": "Microsoft",
             "microsoftonline.com": "Microsoft", "azure-dns.com": "Microsoft", "zoho.com": "Zoho", "zoho.in": "Zoho", "zoho.eu": "Zoho",
             "cloudflare.com": "Cloudflare", "cloudflare.net": "Cloudflare", "titan.email": "Titan", "bigrock.in": "BigRock",
             "wixdns.net": "Wix", "registrar-servers.com": "Namecheap"}


# ---- names and addresses

def domain_of(value):
    """'https://www.Acme.com/x' or 'priya@acme.com' -> 'acme.com'; None for junk and free mail providers."""
    value = (value or "").strip().lower()
    try:
        host = value.rsplit("@", 1)[1] if "@" in value else urlparse(value if "//" in value else "//" + value).hostname
    except ValueError:
        return None
    host = (host or "").removeprefix("www.")
    ok = re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", host)
    return host if ok and host not in FREE_MAIL else None


def main_domain(host):
    """'shop.acme.co.in' -> 'acme.co.in'. None when there is no company name in it (co.in) or it is a shared site."""
    parts = (host or "").split(".")
    size = 3 if len(parts) > 1 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL else 2
    domain = ".".join(parts[-size:])
    return domain if len(parts) >= size and domain not in SHARED_SITES and domain not in FREE_MAIL else None


def guess_name(domain):
    """'acme-foods.in' -> 'Acme Foods'. Companies buy a domain close to their name, but it is still a guess."""
    return domain.split(".")[0].replace("-", " ").title()


# Words of a place inside an organisation: 'Department of Chemistry, Ashoka University' is not what ashoka.edu.in is called.
PART = re.compile(r"\b(department|dept|school of|faculty|cent(?:er|re)|hostel|library|gate|block|auditorium|canteen|cafeteria|alumni|online"
                  r"|admissions?|placements?|cell|lab|laboratory|parking|stadium|ground|office of|branch|atm)\b", re.I)


def name_quality(name, domain):
    """2 = belongs to the domain and is the whole organisation, 1 = one of the two, 0 = neither."""
    label = domain.split(".")[0].replace("-", "")
    related = evidence.same_company(name, domain) or any(len(w) >= 3 and w in label for w in evidence.words(name))
    return int(related) + (not PART.search(name))


def best_name(names, domain):
    """The first name, unless a later one is clearly better. Also tries the parts: 'School of Law, Bennett University' has the answer in it."""
    options = [n for name in names for n in [name, *(x.strip() for x in re.split(r"[,|]", name) if evidence.looks_like_org(x) and " " in x.strip())]]
    return max(options, key=lambda n: name_quality(n, domain))


def company(website, name=None, **details):
    """One row for the companies table, or None if there is no usable website."""
    domain = main_domain(domain_of(website))
    name = " ".join((name or "").split())[:120]
    if not domain:
        return None
    return {"domain": domain, "name": best_name([name], domain) if name else guess_name(domain), "name_from": "source" if name else "guess", **details}


# ---- DNS

def parse_range(text):
    """CIDR or address -> network string; None if invalid, private, or too wide to mean one company."""
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError:
        return None
    return str(net) if net.is_global and net.prefixlen >= (16 if net.version == 4 else 32) else None


def dns_answers(domain, kind):
    with urllib.request.urlopen(DNS_URL.format(urllib.parse.quote(domain), kind), timeout=6) as r:
        return [a["data"] for a in json.load(r).get("Answer", [])]


def provider(server, domain):
    """'ns51.domaincontrol.com' -> 'GoDaddy'. A server under the company's own domain is a hint that it runs machines itself."""
    server = server.split()[-1].lower().rstrip(".")  # an MX answer is '10 mail.acme.in.'
    if server.endswith("." + domain) or server == domain:
        return "own server"
    if ".awsdns-" in server:
        return "Amazon"
    return next((who for end, who in PROVIDERS.items() if server.endswith("." + end)), main_domain(server) or server)[:80]


def dns_details(domain):
    """-> (who runs its DNS, who runs its mail, the addresses it mails from). Raises OSError when DNS is unavailable.
    A small office often runs its own mail server, so that address can be the office's internet line."""
    servers, mail = dns_answers(domain, "NS"), dns_answers(domain, "MX")
    texts = " ".join(t.replace('" "', "") for t in dns_answers(domain, "TXT") if "v=spf1" in t)
    ranges = {parse_range(x) for x in re.findall(r"ip[46]:([0-9a-fA-F.:/]+)", texts)}
    hosts = {m.split()[-1].lower().rstrip(".") for m in mail} | {h.lower() for h in re.findall(r"\ba:([\w.-]+)", texts)}
    for host in [h for h in sorted(hosts) if h == domain or h.endswith("." + domain)][:4]:  # a provider's servers say nothing about this company
        ranges |= {parse_range(x) for x in dns_answers(host, "A")}
    ranges -= {None}
    if sum(ipaddress.ip_network(x).num_addresses for x in ranges if ":" not in x) > MAX_ADDRESSES:
        ranges = set()  # nobody small has that many: a provider, or someone claiming other people's addresses
    return (provider(min(servers), domain) if servers else None,
            provider(min(mail, key=lambda m: int(m.split()[0]) if m.split()[0].isdigit() else 99), domain) if mail else None, sorted(ranges))


def update_dns(limit=9000):  # about three minutes
    """DNS details for the companies that have none yet, or old ones."""
    with store.connect() as con:
        waiting = store.due_for_dns(con, limit)

    def look(domain):
        try:
            return domain, dns_details(domain)
        except (OSError, ValueError, KeyError, IndexError):
            return domain, None  # not saved, so it is tried again next time
    done = 0
    with ThreadPoolExecutor(32) as pool:
        for i in range(0, len(waiting), 200):
            found = list(pool.map(look, waiting[i:i + 200]))
            with store.connect() as con:  # saved in steps, so stopping a long run loses little
                for domain, details in found:
                    if details:
                        store.save_dns(con, domain, *details)
                        done += 1
    return f"{done} of {len(waiting)} looked up"


def range_index(table):
    """{domain: [network, ...]} -> {(ip version, prefix length): {network number: {domains}}}, so a lookup does not read every company."""
    index = {}
    for domain, networks in table.items():
        for text in networks:
            net = ipaddress.ip_network(text)
            shift = net.max_prefixlen - net.prefixlen
            index.setdefault((net.version, shift), {}).setdefault(int(net.network_address) >> shift, set()).add(domain)
    return index


def company_for(ip, index):
    """The company whose published ranges contain ip. Several different ones mean a shared provider, so no answer."""
    addr = ipaddress.ip_address(ip)
    hits = set().union(*(nets.get(int(addr) >> shift, ()) for (version, shift), nets in index.items() if version == addr.version))
    return evidence.one_company(hits)


# ---- updates

def add_startups():
    """Y Combinator's Indian startups of the last two years, from a public list."""
    with urllib.request.urlopen(YC_URL, timeout=60) as r:
        found = [company(c.get("website"), c.get("name"), industry=c.get("industry")) for c in json.load(r)
                 if re.search("2025|2026", c["batch"]) and "India" in (c["all_locations"] or "")]
    rows = {c["domain"]: c for c in found if c}
    with store.connect() as con:
        store.save_import(con, "startups", store.save_companies(con, rows.values(), "startups"))
    return f"{len(rows)} companies"


def update_everything():
    """One command refreshes every list, so Render's build command never has to change. A failed list never stops a deploy."""
    import import_companies  # here, because these modules import this one
    import networks
    import office_hosts
    import prefix2org
    import netlists
    jobs = [("startups", add_startups), ("network owners", networks.update), ("tunnel lists", netlists.update)]
    if os.environ.get("RENDER"):  # large downloads, so not on every run on a laptop
        jobs.append(("Prefix2Org", lambda: prefix2org.build_latest(rir="APNIC")))
        jobs.append(("Overture places", lambda: import_companies.monthly("overture")))
        jobs.append(("Foursquare places", lambda: import_companies.monthly("foursquare")))
        jobs.append(("Indian colleges", lambda: import_companies.monthly("colleges")))
        jobs.append(("Research organisations", lambda: import_companies.monthly("ror")))
        jobs.append(("Common Crawl office names", lambda: import_companies.monthly("commoncrawl")))
    jobs += [("company DNS", update_dns), ("office lines", lambda: office_hosts.run(limit=20, seconds=90))]  # the rest: daily update
    for name, job in jobs:
        try:
            print(f"{name}: {job()}", flush=True)
        except Exception as e:
            print(f"{name} not updated: {e!r}", flush=True)


if __name__ == "__main__":
    update_everything()
