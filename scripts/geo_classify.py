#!/usr/bin/env python3
"""
geo_classify.py - decide which confirmed Salesforce customers are US or Canada.

A cheapest-first cascade. Each stage only looks at rows the previous stage
left undecided, so the expensive network stages run against a shrinking set.

  stage 1  TLD rules                 free, instant, no network
  stage 2  portal page fetch         for rows that have no domain at all
  stage 3  contact / legal scrape    the heavy lifter
  stage 4  (not automated) whatever is still unknown -> Apollo

DELIBERATELY NOT USED: IP geolocation. It reports where Cloudflare or AWS
terminates the connection, not where the company is. On a CDN-heavy list it is
confidently wrong, which is worse than being silent.

Output is a verdict plus a confidence plus the evidence string, matching the
rest of this project: you can filter to "certain" when it matters, and every
call can be audited.

Crawler identity: set CRAWLER_CONTACT to an address you are happy to publish
and it is appended to the User-Agent, which is good crawling manners. It is
left out entirely when unset - no personal address is baked into this file.

Usage:
    python geo_classify.py --in confirmed.csv --out geo.csv --stage 1
    python geo_classify.py --in confirmed.csv --out geo.csv --full --workers 24
"""
import argparse, csv, gzip, os, re, ssl, sys, urllib.parse, urllib.request
import concurrent.futures as cf
from urllib.robotparser import RobotFileParser

_contact = os.environ.get("CRAWLER_CONTACT", "").strip()
UA = ("Mozilla/5.0 (compatible; SalesforceAccountResearch/1.0"
      + ("; +{}".format(_contact) if _contact else "") + ")")

CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE

US, CA, NOT_NA, UNKNOWN = "US", "CA", "NOT_NA", "UNKNOWN"

# ---------------------------------------------------------------- stage 1

# Bare .edu/.gov/.mil are US-administered. Country-qualified variants
# (.edu.au, .gov.uk) are NOT, and are caught by the ccTLD rule first.
US_TLDS = {"edu", "gov", "mil", "us"}
CA_TLDS = {"ca"}
# Generic TLDs anyone anywhere can buy. .co/.io/.ai are technically ccTLDs
# (Colombia, BIOT, Anguilla) but are used generically and say nothing.
AMBIGUOUS_TLDS = {"com", "org", "net", "io", "co", "ai", "app", "dev", "cloud",
                  "info", "biz", "me", "tv", "xyz", "online", "site", "tech",
                  "agency", "digital", "group", "global", "world", "life"}


def tld_of(domain):
    parts = domain.lower().strip(".").split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "gov", "ac", "edu"):
        return ".".join(parts[-2:])          # co.uk, com.au, co.jp
    return parts[-1] if parts else ""


def stage1_tld(domain):
    if not domain:
        return None
    t = tld_of(domain)
    if "." in t:                              # co.uk / com.au / co.jp ...
        return NOT_NA, "high", "country TLD .{}".format(t)
    if t in US_TLDS:
        return US, "high", ".{} is US-administered".format(t)
    if t in CA_TLDS:
        return CA, "high", ".ca country TLD"
    if t in AMBIGUOUS_TLDS or not t:
        return None
    if len(t) == 2:                           # any other 2-letter ccTLD
        return NOT_NA, "high", "country TLD .{}".format(t)
    return None


# ------------------------------------------------- address / legal patterns

US_STATES = ("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI "
             "MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT "
             "VT VA WA WV WI WY DC").split()
CA_PROVINCES = "AB BC MB NB NL NS NT NU ON PE QC SK YT".split()
CA_PROV_NAMES = ("ontario|quebec|british columbia|alberta|manitoba|saskatchewan|"
                 "nova scotia|new brunswick|newfoundland|prince edward island")

# "Springfield, IL 62704" - the ZIP is what disambiguates; a bare ", CA" could
# just as easily be Canada.
US_ADDR = re.compile(r",\s*(" + "|".join(US_STATES) + r")\.?\s+\d{5}(?:-\d{4})?\b")
# Canadian postal codes are structurally unique: A1A 1A1
CA_POSTAL = re.compile(r"\b[ABCEGHJKLMNPRSTVXY]\d[ABCEGHJKLMNPRSTVWXYZ]\s?\d"
                       r"[ABCEGHJKLMNPRSTVWXYZ]\d\b")
CA_ADDR = re.compile(r",\s*(" + "|".join(CA_PROVINCES) + r")\.?\s+"
                     r"[ABCEGHJKLMNPRSTVXY]\d[ABCEGHJKLMNPRSTVWXYZ]", re.I)

SCHEMA_COUNTRY = re.compile(
    r'"addressCountry"\s*:\s*(?:"([A-Za-z .]{2,30})"'
    r"|\{[^}]*?\"name\"\s*:\s*\"([A-Za-z .]{2,30})\")", re.I)

# Terms of Service almost always name a governing jurisdiction, and it is
# usually the company's own home - a strong signal that survives CDNs.
GOV_LAW_US = re.compile(
    r"laws?\s+of\s+(?:the\s+)?(?:State\s+of\s+|Commonwealth\s+of\s+)"
    r"([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)", re.I)
GOV_LAW_CA = re.compile(r"laws?\s+of\s+(?:the\s+)?Province\s+of\s+(" + CA_PROV_NAMES + r")", re.I)
GOV_LAW_OTHER = re.compile(
    r"laws?\s+of\s+(?:England(?:\s+and\s+Wales)?|Germany|France|Japan|Australia|"
    r"Singapore|India|the\s+Netherlands|Switzerland|Sweden|Spain|Italy|Ireland|Brazil)", re.I)

COUNTRY_WORD_US = re.compile(r"\b(United States|U\.S\.A\.|USA)\b")
COUNTRY_WORD_CA = re.compile(r"\bCanada\b")
PHONE_NA = re.compile(r"(?:\+1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b")
PHONE_INTL = re.compile(r"\+(?!1\b)(\d{2,3})[\s.-]?\d")

STATE_NAMES = ("alabama|alaska|arizona|arkansas|california|colorado|connecticut|"
               "delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|"
               "kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|"
               "mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|"
               "new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|"
               "pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|"
               "utah|vermont|virginia|washington|west virginia|wisconsin|wyoming")


def classify_text(text):
    """Score a page's text. Returns (verdict, confidence, evidence) or None."""
    if not text:
        return None
    t = text[:400_000]

    m = SCHEMA_COUNTRY.search(t)
    if m:
        v = (m.group(1) or m.group(2) or "").strip().lower()
        if v in ("us", "usa", "united states", "united states of america"):
            return US, "high", "schema.org addressCountry: US"
        if v in ("ca", "canada"):
            return CA, "high", "schema.org addressCountry: CA"
        if len(v) >= 2:
            return NOT_NA, "high", "schema.org addressCountry: {}".format(v[:20])

    m = CA_ADDR.search(t) or CA_POSTAL.search(t)
    if m:
        return CA, "high", "Canadian postal address: {}".format(m.group(0)[:40].strip())

    m = US_ADDR.search(t)
    if m:
        return US, "high", "US state + ZIP: {}".format(m.group(0)[:40].strip())

    m = GOV_LAW_CA.search(t)
    if m:
        return CA, "high", "governing law: Province of {}".format(m.group(1))
    m = GOV_LAW_US.search(t)
    if m and re.match(STATE_NAMES, m.group(1).lower()):
        return US, "high", "governing law: State of {}".format(m.group(1))
    m = GOV_LAW_OTHER.search(t)
    if m:
        return NOT_NA, "high", "governing law: {}".format(m.group(0)[:40])

    us_w, ca_w = len(COUNTRY_WORD_US.findall(t)), len(COUNTRY_WORD_CA.findall(t))
    if ca_w and ca_w > us_w:
        return CA, "medium", "'Canada' appears {}x".format(ca_w)
    if us_w and us_w > ca_w:
        return US, "medium", "'United States' appears {}x".format(us_w)

    if PHONE_INTL.search(t):
        return NOT_NA, "medium", "non-+1 international phone number"
    if PHONE_NA.search(t):
        # +1 covers both US and Canada - real but not decisive on its own.
        return "NA_AMBIG", "low", "North American phone format (+1)"
    return None


# ------------------------------------------------------------- fetching

_ROBOTS = {}


def robots_ok(url):
    """Honour robots.txt. The project commits to this and a company's own
    contact page is exactly the kind of fetch that should play by the rules."""
    try:
        p = urllib.parse.urlparse(url)
        root = "{}://{}".format(p.scheme, p.netloc)
        rp = _ROBOTS.get(root)
        if rp is None:
            rp = RobotFileParser()
            rp.set_url(root + "/robots.txt")
            try:
                rp.read()
            except Exception:
                rp = False                   # unreadable -> treat as allowed
            _ROBOTS[root] = rp
        return True if rp is False else rp.can_fetch(UA, url)
    except Exception:
        return True


def fetch(url, timeout=12):
    if not robots_ok(url):
        return None
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        raw = r.read(600_000)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "ignore")


PATHS = ["/contact", "/contact-us", "/about", "/about-us", "/legal/terms",
         "/terms", "/terms-of-service", "/privacy", "/legal", "/imprint",
         "/impressum", "/"]


def stage3_site(domain):
    """Fetch a few pages and classify. Legal pages first: they carry the
    governing-law clause and a registered address, both of which survive the
    CDN problem that makes IP geolocation useless."""
    best = None
    for path in PATHS:
        for host in ("www." + domain, domain):
            try:
                body = fetch("https://{}{}".format(host, path))
            except Exception:
                continue
            if not body:
                continue
            got = classify_text(body)
            if got and got[1] == "high":
                return got
            if got and not best:
                best = got
            break
    return best


def stage2_portal(evidence):
    m = re.search(r"https?://[^\s|]+", evidence or "")
    if not m:
        return None
    try:
        body = fetch(m.group(0))
    except Exception:
        return None
    return classify_text(body) if body else None


# ---------------------------------------------------------------- driver

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stage", type=int, default=0, help="run one stage only")
    ap.add_argument("--full", action="store_true", help="run the whole cascade")
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    rows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig")))
    if a.limit:
        rows = rows[:a.limit]
    for r in rows:
        r["country"] = ""; r["geo_confidence"] = ""; r["geo_evidence"] = ""; r["geo_stage"] = ""

    def undecided():
        return [r for r in rows if not r["country"]]

    def apply(r, got, stage):
        if not got:
            return
        v, conf, ev = got
        r["country"], r["geo_confidence"], r["geo_evidence"], r["geo_stage"] = v, conf, ev, stage

    if a.full or a.stage == 1:
        for r in rows:
            apply(r, stage1_tld(r.get("domain", "")), "1-tld")
        print("  stage 1 (TLD): decided {:,}, remaining {:,}".format(
            len(rows) - len(undecided()), len(undecided())), file=sys.stderr)

    if a.full or a.stage == 2:
        todo = [r for r in undecided() if not r.get("domain")]
        print("  stage 2 (portal fetch): {:,} rows".format(len(todo)), file=sys.stderr)
        with cf.ThreadPoolExecutor(a.workers) as ex:
            for r, got in zip(todo, ex.map(lambda x: stage2_portal(x.get("evidence")), todo)):
                apply(r, got, "2-portal")
        print("  stage 2 done: remaining {:,}".format(len(undecided())), file=sys.stderr)

    if a.full or a.stage == 3:
        todo = [r for r in undecided() if r.get("domain")]
        print("  stage 3 (site scrape): {:,} rows".format(len(todo)), file=sys.stderr)
        done = 0
        with cf.ThreadPoolExecutor(a.workers) as ex:
            for r, got in zip(todo, ex.map(lambda x: stage3_site(x["domain"]), todo)):
                apply(r, got, "3-site")
                done += 1
                if done % 250 == 0:
                    print("    ...{:,}/{:,}".format(done, len(todo)), file=sys.stderr, flush=True)

    for r in rows:
        if not r["country"]:
            r["country"], r["geo_confidence"], r["geo_stage"] = UNKNOWN, "", "4-needs-apollo"

    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    tally = {}
    for r in rows:
        tally[r["country"]] = tally.get(r["country"], 0) + 1
    print("\nwrote {:,} rows -> {}".format(len(rows), a.out))
    for k in (US, CA, "NA_AMBIG", NOT_NA, UNKNOWN):
        if tally.get(k):
            print("  {:<10} {:>7,}".format(k, tally[k]))
    print("  {:<10} {:>7,}  <- US + Canada".format(
        "NORTH AM", tally.get(US, 0) + tally.get(CA, 0)))


if __name__ == "__main__":
    main()
