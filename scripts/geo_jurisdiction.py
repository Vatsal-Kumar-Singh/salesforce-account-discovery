#!/usr/bin/env python3
"""
geo_jurisdiction.py - HQ country from legal jurisdiction, not from addresses.

Replaces the address-matching stage 3, which scored 44% on a 20-company
ground-truth set and failed in a specific, instructive way: it found OFFICES,
not headquarters. Stripe resolved to Singapore, Atlassian to the US, Spotify
to Canada - every one a real address on a real page, and every one wrong. The
strongest-looking signals were the most misleading, because a multinational
genuinely publishes a Singapore address.

Two changes fix that:

1. GOVERNING LAW IS THE PRIMARY SIGNAL. A Terms of Service names the legal
   entity's home jurisdiction, and a company has one of those however many
   offices it runs. The only two correct high-confidence calls in the failed
   test came from this clause (RBC -> Ontario, Siemens -> England and Wales).

2. CONFLICT DISQUALIFIES. Signals are collected across every page, then
   counted. One country means a verdict; two or more means "multinational,
   escalate" rather than a race won by whichever regex fired first.

Dropped entirely: schema.org addressCountry and bare country-name counting.
Both produced confident errors (Stripe "SG", Philips "US" off one mention).

Usage:
    python geo_jurisdiction.py --in confirmed.csv --out geo.csv --workers 20
    python geo_jurisdiction.py --in confirmed.csv --out geo.csv --selftest
"""
import argparse, csv, gzip, os, re, socket, ssl, sys, threading
import urllib.parse, urllib.request
import concurrent.futures as cf
from urllib.robotparser import RobotFileParser

# Backstop against a socket that never returns. Every fetch below passes its
# own timeout, but a library call that forgets one would otherwise block its
# worker thread forever, and a thread pool only has so many threads to lose.
socket.setdefaulttimeout(15)

_contact = os.environ.get("CRAWLER_CONTACT", "").strip()
UA = ("Mozilla/5.0 (compatible; SalesforceAccountResearch/1.0"
      + ("; +{}".format(_contact) if _contact else "") + ")")
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE

US, CA, NOT_NA, AMBIG, UNKNOWN = "US", "CA", "NOT_NA", "AMBIGUOUS_MULTI", "UNKNOWN"

US_STATE_NAMES = ("alabama|alaska|arizona|arkansas|california|colorado|connecticut|"
    "delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|"
    "louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|"
    "montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|"
    "north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|"
    "south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|"
    "west virginia|wisconsin|wyoming|district of columbia")
CA_PROV_NAMES = ("ontario|quebec|québec|british columbia|alberta|manitoba|"
    "saskatchewan|nova scotia|new brunswick|newfoundland|prince edward island")

# "laws of the State of Delaware" / "Province of Ontario" / "laws of Japan"
LAW = r"(?:govern(?:ed|ing)\s+by\s+|laws?\s+of\s+|jurisdiction\s+of\s+|courts?\s+of\s+)"
JUR_US = re.compile(LAW + r"(?:the\s+)?(?:State|Commonwealth)\s+of\s+(" + US_STATE_NAMES + r")\b", re.I)
JUR_CA = re.compile(LAW + r"(?:the\s+)?Province\s+of\s+(" + CA_PROV_NAMES + r")\b", re.I)

# Named foreign jurisdictions -> rules the company OUT of North America.
FOREIGN = {
    "england": "GB", "england and wales": "GB", "united kingdom": "GB", "scotland": "GB",
    "ireland": "IE", "germany": "DE", "france": "FR", "netherlands": "NL",
    "switzerland": "CH", "sweden": "SE", "norway": "NO", "denmark": "DK",
    "finland": "FI", "spain": "ES", "italy": "IT", "portugal": "PT", "belgium": "BE",
    "austria": "AT", "poland": "PL", "japan": "JP", "china": "CN", "hong kong": "HK",
    "singapore": "SG", "india": "IN", "australia": "AU", "new zealand": "NZ",
    "brazil": "BR", "mexico": "MX", "south africa": "ZA", "israel": "IL",
    "united arab emirates": "AE", "korea": "KR", "south korea": "KR",
}
JUR_FOREIGN = re.compile(
    LAW + r"(?:the\s+)?(" + "|".join(sorted(FOREIGN, key=len, reverse=True)) + r")\b", re.I)

# A German-law Impressum is a statutory requirement for DACH businesses.
IMPRESSUM = re.compile(r"\b(impressum|angaben\s+gem(?:ä|ae)ß\s+§\s*5\s+TMG|"
                       r"umsatzsteuer-?identifikationsnummer)\b", re.I)

# Address patterns stay, but only as a FALLBACK and only when they agree.
US_STATES_AB = ("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN "
                "MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA "
                "WA WV WI WY DC").split()
US_ADDR = re.compile(r",\s*(" + "|".join(US_STATES_AB) + r")\.?\s+\d{5}(?:-\d{4})?\b")
# A bare Canadian-postal regex also matches HEX COLOUR CODES - "E0E0E0" is a
# perfectly valid A1A1A1 shape, and every stylesheet is full of them. That one
# bug put Atlassian and Siemens in Canada. Require a real separator space and
# a nearby Canadian context word, and never match after a '#'.
CA_POSTAL = re.compile(
    r"(?<![#\w])[ABCEGHJKLMNPRSTVXY]\d[ABCEGHJKLMNPRSTVWXYZ]\s\d"
    r"[ABCEGHJKLMNPRSTVWXYZ]\d(?![\w])")
CA_CONTEXT = re.compile(r"\b(Canada|Ontario|Quebec|Qu[ée]bec|British Columbia|Alberta|"
                        r"Toronto|Montr[ée]al|Vancouver|Ottawa|Calgary)\b", re.I)
UK_POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b")
FOREIGN_ADDR = [("DE", re.compile(r"\b\d{5}\s+(Berlin|M(?:ü|ue)nchen|Munich|Hamburg|Frankfurt|K(?:ö|oe)ln)\b", re.I)),
                ("JP", re.compile(r"\b\d{3}-\d{4}\b.{0,40}(Tokyo|Osaka|Japan)", re.I | re.S)),
                ("AU", re.compile(r",\s*(NSW|VIC|QLD|WA|SA|TAS|ACT|NT)\.?\s+\d{4}\b")),
                ("IN", re.compile(r"\b(Bengaluru|Bangalore|Mumbai|Hyderabad|Gurugram|Noida)\b.{0,30}\d{6}\b", re.I))]


def jurisdictions(text):
    """All home-jurisdiction signals on one page, as a set of country codes."""
    found = set()
    for m in JUR_US.finditer(text):
        found.add(US)
    for m in JUR_CA.finditer(text):
        found.add(CA)
    for m in JUR_FOREIGN.finditer(text):
        found.add(FOREIGN.get(m.group(1).lower(), "XX"))
    return found


def address_countries(text):
    found = set()
    if US_ADDR.search(text):
        found.add(US)
    if CA_POSTAL.search(text) and CA_CONTEXT.search(text):
        found.add(CA)
    if UK_POSTCODE.search(text) and re.search(r"\b(United Kingdom|London|England)\b", text, re.I):
        found.add("GB")
    for code, rx in FOREIGN_ADDR:
        if rx.search(text):
            found.add(code)
    return found


def decide(jur, addr, impressum):
    """One jurisdiction wins. Two or more means multinational - escalate."""
    if len(jur) == 1:
        c = next(iter(jur))
        if c in (US, CA):
            return c, "high", "governing law: {}".format(c)
        return NOT_NA, "high", "governing law: {}".format(c)
    if len(jur) > 1:
        return AMBIG, "", "conflicting jurisdictions: {}".format(",".join(sorted(jur)))
    # NOTE: an Impressum is deliberately NOT a verdict. It is a statutory
    # requirement for SELLING into DACH, not evidence of a German HQ: it put
    # Stripe (US) in Europe, and "correctly" placed Atlassian and Philips
    # outside NA only by luck, since they are Australian and Dutch.
    # Addresses are NO LONGER a verdict. Across three iterations every single
    # wrong call came from treating an address as a headquarters - Singapore
    # for Stripe, San Francisco for Atlassian, Toronto for Spotify, and
    # Canada for Siemens off a hex colour. They now only contribute to
    # conflict detection, which is the one thing they are reliable for.
    if len(addr) > 1:
        return AMBIG, "", "offices in {}".format(",".join(sorted(addr)))
    return None


# ------------------------------------------------------------- fetching
_ROBOTS = {}


_ROBOTS_LOCK = threading.Lock()


def _read_robots(root):
    """Fetch and parse robots.txt under a timeout we control.

    RobotFileParser.read() calls urlopen with NO timeout, so a host that
    accepts the connection and then says nothing blocks the calling thread
    forever. In a 24-thread pool that is fatal rather than slow: every such
    host costs a worker permanently, and once they are all gone the sweep
    stops dead while still looking alive. That is exactly what happened -
    11,993 domains, 85 minutes, fewer than 50 processed.
    """
    rp = RobotFileParser()
    rp.set_url(root + "/robots.txt")
    try:
        req = urllib.request.Request(root + "/robots.txt", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=5, context=CTX) as r:
            body = r.read(100_000).decode("utf-8", "ignore")
        rp.parse(body.splitlines())
        return rp
    except Exception:
        # Unreachable or unparseable robots.txt is not a disallow. Treat it
        # the way a browser does and carry on.
        return False


def robots_ok(url):
    try:
        p = urllib.parse.urlparse(url)
        root = "{}://{}".format(p.scheme, p.netloc)
        with _ROBOTS_LOCK:
            rp = _ROBOTS.get(root)
            pending = root not in _ROBOTS
        if pending:
            rp = _read_robots(root)
            with _ROBOTS_LOCK:
                _ROBOTS[root] = rp
        return True if rp is False else rp.can_fetch(UA, url)
    except Exception:
        return True


def fetch(url, timeout=6):
    if not robots_ok(url):
        return None
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        raw = r.read(700_000)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "ignore")


# Legal pages first - that is where the governing-law clause lives.
# Trimmed from 11 paths to 4. The extra variants bought almost nothing once
# footer-link following was added - the footer already points at whatever the
# site actually calls its terms page.
PATHS = ["/terms", "/privacy", "/legal", "/contact"]


LEGAL_LINK = re.compile(
    r"""href=["']([^"']{1,200})["'][^>]*>(?:[^<]{0,80}?)"""
    r"(terms|conditions|legal|privacy|imprint|impressum|cookie)", re.I)


def legal_links(body, base):
    """Legal pages are always linked from the footer. Guessing paths missed
    12 of 20 test companies; following links is how a human would find them."""
    out = []
    for m in LEGAL_LINK.finditer(body or ""):
        href = m.group(1).strip()
        if href.startswith(("mailto:", "javascript:", "#")):
            continue
        out.append(urllib.parse.urljoin(base, href))
    seen, uniq = set(), []
    for u in out:
        if u not in seen:
            seen.add(u); uniq.append(u)
    return uniq[:6]


def classify_domain(domain):
    jur, addr = set(), set()
    impressum = False
    pages = 0
    # Start at the homepage and harvest its legal links, then fall back to
    # guessed paths only if the footer gave us nothing.
    for host in ("www." + domain, domain):
        try:
            home = fetch("https://{}/".format(host))
        except Exception:
            continue
        if home:
            pages += 1
            jur |= jurisdictions(home); addr |= address_countries(home)
            for url in legal_links(home, "https://{}/".format(host)):
                if pages >= 6:
                    break
                try:
                    b = fetch(url)
                except Exception:
                    continue
                if not b:
                    continue
                pages += 1
                jur |= jurisdictions(b); addr |= address_countries(b)
                if IMPRESSUM.search(b):
                    impressum = True
            break
    if jur or addr:
        return decide(jur, addr, impressum)
    for path in PATHS:
        if pages >= 4:
            break
        body = None
        for host in ("www." + domain, domain):
            try:
                body = fetch("https://{}{}".format(host, path))
                break
            except Exception:
                continue
        if not body:
            continue
        pages += 1
        jur |= jurisdictions(body)
        addr |= address_countries(body)
        if IMPRESSUM.search(body):
            impressum = True
        if len(jur) == 1 and pages >= 2:
            break                       # one clear jurisdiction, corroborated
    return decide(jur, addr, impressum)


SELFTEST = {"stripe.com": US, "shopify.com": CA, "sap.com": NOT_NA,
            "atlassian.com": NOT_NA, "spotify.com": NOT_NA, "fedex.com": US,
            "delta.com": US, "okta.com": US, "twilio.com": US,
            "servicenow.com": US, "snowflake.com": US, "cloudflare.com": US,
            "lightspeedhq.com": CA, "telus.com": CA, "rbc.com": CA,
            "siemens.com": NOT_NA, "philips.com": NOT_NA, "unilever.com": NOT_NA,
            "nokia.com": NOT_NA, "ericsson.com": NOT_NA}


def selftest(workers):
    doms = list(SELFTEST)
    with cf.ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(classify_domain, doms))
    ok = wrong = esc = unk = 0
    print("  {:22}{:9}{:18}{:8}{}".format("domain", "expect", "got", "conf", "evidence"))
    for d, got in zip(doms, res):
        exp = SELFTEST[d]
        if got is None:
            unk += 1; v, conf, ev, mark = "UNKNOWN", "", "", "-"
        else:
            v, conf, ev = got
            if v == AMBIG:
                esc += 1; mark = "escalate"
            elif v == exp:
                ok += 1; mark = "ok"
            else:
                wrong += 1; mark = "WRONG"
        print("  {:22}{:9}{:18}{:8}{:46} {}".format(d, exp, v, conf, ev[:46], mark))
    dec = ok + wrong
    print("\n  decided {}/{}   correct {}/{} ({:.0f}%)   WRONG {}   escalated {}   unknown {}"
          .format(dec, len(doms), ok, dec, 100.0 * ok / max(dec, 1), wrong, esc, unk))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp")
    ap.add_argument("--out")
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    if a.selftest:
        selftest(a.workers); return

    rows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig")))
    if a.limit:
        rows = rows[:a.limit]
    todo = [r for r in rows if r.get("domain") and r.get("country") in ("", "UNKNOWN", None)]
    print("  classifying {:,} domains".format(len(todo)), file=sys.stderr)
    done = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for r, got in zip(todo, ex.map(lambda x: classify_domain(x["domain"]), todo)):
            if got:
                r["country"], r["geo_confidence"], r["geo_evidence"] = got
                r["geo_stage"] = "3-jurisdiction"
            done += 1
            if done % 200 == 0:
                print("    ...{:,}/{:,}".format(done, len(todo)), file=sys.stderr, flush=True)
    for r in rows:
        if not r.get("country"):
            r["country"], r["geo_stage"] = UNKNOWN, "4-needs-apollo"
    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    t = {}
    for r in rows:
        t[r["country"]] = t.get(r["country"], 0) + 1
    print("\nwrote {:,} rows -> {}".format(len(rows), a.out))
    for k in (US, CA, NOT_NA, AMBIG, UNKNOWN):
        if t.get(k):
            print("  {:<18}{:>7,}".format(k, t[k]))
    print("  {:<18}{:>7,}  <- US + Canada".format("NORTH AMERICA", t.get(US, 0) + t.get(CA, 0)))


if __name__ == "__main__":
    main()
