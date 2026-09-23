#!/usr/bin/env python3
"""
sfdc_detect.py - free Salesforce-usage detector.

Two layers, both free, no API keys, no vendors:
  1. DNS  (fast, ~100% precision, ~45% recall on enterprises)
  2. HTTP (slow, +5-6% recall) - optional, --http

Strongest signal is the Salesforce domain-verification TXT record, which
embeds the customer's own 15-char Org ID (00D...). If a domain publishes one,
that company is a Salesforce customer. No inference required.

Usage:
    python sfdc_detect.py --domains acme.com bt.com
    python sfdc_detect.py --file domains.txt --out results.csv --workers 40
    python sfdc_detect.py --file domains.txt --http          # add page-markup layer

Install (optional, ~50x faster DNS):
    pip install dnspython
"""

import argparse
import concurrent.futures as cf
import csv
import gzip
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

# ---------------------------------------------------------------- DNS layer

DOH_ENDPOINT = "https://dns.google/resolve?name={name}&type={rtype}"

# Salesforce Org ID as published in the domain-verification TXT record.
ORG_ID_RE = re.compile(r"\b(00D[A-Za-z0-9]{12})\b")

# Pardot / Account Engagement domain verification, e.g. "pardot954623=<hash>".
# Self-declared like the Org ID, so it carries the same weight. Note the
# absence of a trailing \b: the token is "pardot" immediately followed by
# digits, so \bpardot\b never matches it.
PARDOT_VERIFY_RE = re.compile(r"\b(pardot\d{4,})\s*=", re.I)

SPF_PATTERNS = [
    ("SPF_SALESFORCE", re.compile(r"_spf\.salesforce\.com|\bsalesforce\.com\b", re.I)),
    ("SPF_PARDOT", re.compile(r"_spf\.pardot\.com|pardot", re.I)),
    # NOTE: mcsv.net is MAILCHIMP (Rocket Science Group), NOT Salesforce Marketing
    # Cloud. It appears in ~2.4% of random domains' SPF and was the single largest
    # false-positive source before removal. Salesforce MC sending domains are
    # exacttarget.com / exct.net / sfmc-content.com / cust-spf.exacttarget.com.
    ("SPF_MARKETING_CLOUD",
     re.compile(r"exacttarget|\bexct\.net\b|sfmc-content\.com|cust-spf", re.I)),
]

# Pardot / Marketing Cloud tracker subdomains, in rough order of prevalence.
CNAME_PREFIXES = ["go", "info", "email", "marketing", "get", "explore", "try",
                  "learn", "www2", "offers", "connect", "news"]

CNAME_TARGET_RE = re.compile(
    r"pardot\.com|exacttarget\.com|sfmc-content\.com|exct\.net"
    r"|salesforce\.com|demandware\.net|force\.com",
    re.I,
)

try:
    import dns.resolver  # noqa: F401
    HAVE_DNSPYTHON = True
except ImportError:
    HAVE_DNSPYTHON = False

PUBLIC_RESOLVERS = ["1.1.1.1", "8.8.8.8", "9.9.9.9", "8.8.4.4", "1.0.0.1"]


def _doh_query(name, rtype):
    url = DOH_ENDPOINT.format(name=urllib.parse.quote(name), rtype=rtype)
    req = urllib.request.Request(url, headers={"accept": "application/dns-json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
    except Exception as e:
        raise LookupFailed("doh: {}".format(str(e)[:80]))
    if data.get("Status") == 3:            # NXDOMAIN - a real negative
        return []
    return [a.get("data", "") for a in data.get("Answer", [])]


class LookupFailed(Exception):
    """DNS did not answer - as opposed to answering 'no such record'.

    These two cases MUST stay distinguishable. Swallowing a timeout and
    returning [] makes a transient network blip look identical to 'this
    company has no Salesforce signal', which over a 10M-domain run silently
    manufactures false negatives. Observed for real: 25/25 domains came back
    clean while a large download was saturating the link; the same 25 gave 5
    hits moments later."""


def _udp_query(name, rtype):
    import random
    import dns.resolver
    import dns.exception

    last = None
    # Two attempts on different resolvers before declaring failure: a single
    # resolver rate-limiting us is the common case, and it is recoverable.
    for _ in range(2):
        r = dns.resolver.Resolver(configure=False)
        r.nameservers = [random.choice(PUBLIC_RESOLVERS)]
        r.lifetime = 5.0
        r.timeout = 5.0
        try:
            return [rd.to_text() for rd in r.resolve(name, rtype)]
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []                      # genuine: no such name / no record
        except Exception as e:             # timeout, NoNameservers, socket error
            last = e
    raise LookupFailed("{}: {}".format(type(last).__name__, str(last)[:80]))


def dns_query(name, rtype):
    """Prefer real UDP DNS (fast); fall back to DNS-over-HTTPS (rate-limited)."""
    if HAVE_DNSPYTHON:
        return _udp_query(name, rtype)
    return _doh_query(name, rtype)


def dns_signals(domain, probe_cnames=True):
    """Return list of (signal, evidence) tuples found in DNS."""
    found = []
    txt = " ".join(dns_query(domain, "TXT"))

    # Collect ALL org IDs, not just the first. Large enterprises publish one
    # verification record per Salesforce org, so the count is a free proxy for
    # estate size - a 4-org company is a very different sale from a 1-org one.
    orgs = sorted(set(ORG_ID_RE.findall(txt)))
    if orgs:
        found.append(("ORG_ID_TXT", ",".join(orgs)))
        if len(orgs) > 1:
            found.append(("MULTI_ORG", str(len(orgs))))

    pardots = sorted(set(PARDOT_VERIFY_RE.findall(txt)))
    if pardots:
        found.append(("PARDOT_VERIFY_TXT", ",".join(pardots)))

    for label, pattern in SPF_PATTERNS:
        hit = pattern.search(txt)
        if hit:
            found.append((label, hit.group(0)))

    if probe_cnames:
        for prefix in CNAME_PREFIXES:
            try:
                answers = " ".join(dns_query("{}.{}".format(prefix, domain), "CNAME"))
            except LookupFailed:
                continue      # one flaky probe shouldn't discard the TXT result
            if CNAME_TARGET_RE.search(answers):
                found.append(("CNAME_" + prefix.upper(), answers.strip(". ")))
                break  # one tracker domain is enough to confirm

    return found


# --------------------------------------------------------------- HTTP layer
# Regexes mirror the open-source Wappalyzer fingerprint set
# (github.com/enthec/webappanalyzer), which is what HTTP Archive uses.

HTTP_SIGNALS = [
    ("WEB_TO_LEAD", re.compile(r"webto\.salesforce\.com/servlet/servlet\.WebToLead", re.I)),
    ("ORG_ID_FORM", re.compile(r"""name=["']oid["'][^>]*value=["'](00D[A-Za-z0-9]{12})""", re.I)),
    ("SERVICE_CLOUD_CHAT", re.compile(r"embedded_svc|embeddedservice|service\.force\.com", re.I)),
    ("EXPERIENCE_CLOUD", re.compile(r"/s/sfsites/|salesforce-community|lwcRuntimeFlags", re.I)),
    ("PARDOT_TRACKER", re.compile(r"\bpiAId\b|\bpiCId\b|pi\.pardot\.com|piHostname", re.I)),
    ("COMMERCE_CLOUD", re.compile(r"/demandware\.static/|dwAnalytics|/on/demandware\.store/", re.I)),
    ("SFDC_JS_GLOBALS", re.compile(r"SFDCApp|SFDCPage|SFDCSessionVars|sfdcPage", re.I)),
    ("MARKETING_CLOUD", re.compile(r"\.exacttarget\.com/|sfmc-content\.com|\.exct\.net", re.I)),
    ("INTERACTION_STUDIO", re.compile(r"cdn\.evgnet\.com|\bEvergage\b", re.I)),
    ("SF_HOSTNAME_LINK", re.compile(r"[a-z0-9-]+\.(?:my\.site\.com|force\.com|my\.salesforce\.com)", re.I)),
]

# Salesforce markup rarely sits on a homepage - it lives on support, contact
# and demo-request pages. Measured lift: homepage +5%, these paths +6%.
HTTP_PATHS = ["/", "/contact", "/contact-us", "/support", "/help",
              "/request-a-demo", "/contact-sales"]

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

BROWSER_UA = "Mozilla/5.0 (compatible; SalesforceTechnographicResearch/1.0)"


def _fetch(url):
    req = urllib.request.Request(
        url, headers={"User-Agent": BROWSER_UA, "Accept-Encoding": "gzip"}
    )
    with urllib.request.urlopen(req, timeout=15, context=_SSL_CTX) as resp:
        raw = resp.read(900_000)
        headers = dict(resp.headers)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "ignore"), headers


def http_signals(domain, paths=None):
    found = []
    seen = set()
    for path in (paths or HTTP_PATHS):
        body = headers = None
        for host in ("www." + domain, domain):
            try:
                body, headers = _fetch("https://{}{}".format(host, path))
                break
            except Exception:
                continue
        if body is None:
            continue
        for label, pattern in HTTP_SIGNALS:
            if label in seen:
                continue
            hit = pattern.search(body)
            if hit:
                seen.add(label)
                found.append((label, (hit.group(1) if hit.groups() else path)))
        if "Demandware" in str(headers.get("Server", "")) and "COMMERCE_CLOUD_HDR" not in seen:
            seen.add("COMMERCE_CLOUD_HDR")
            found.append(("COMMERCE_CLOUD_HDR", headers.get("Server", "")))
        if any(k.lower().startswith("x-pardot") for k in headers) and "PARDOT_HDR" not in seen:
            seen.add("PARDOT_HDR")
            found.append(("PARDOT_HDR", path))
        if found:
            break  # first page with any signal is enough
    return found


# ------------------------------------------------- GDPR sub-processor layer
# GDPR Art. 28 requires controllers to disclose who processes personal data on
# their behalf. Companies publish these lists on predictable paths and name
# "Salesforce, Inc." outright, often with the purpose ("Customer Relationship
# Management"). Measured: 13/28 domains expose a page, 6 of those name
# Salesforce - and it catches companies DNS misses entirely (Databricks, Datadog).

SUBPROC_PATHS = [
    "/legal/subprocessors", "/legal/sub-processors", "/subprocessors", "/sub-processors",
    "/subprocessor-list", "/sub-processors-list", "/legal/subprocessor-list",
    "/trust/subprocessors", "/privacy/subprocessors", "/security/subprocessors",
    "/legal/gdpr/subprocessors", "/company/subprocessors",
]

SUBPROC_PAGE_RE = re.compile(r"sub[- ]?processor", re.I)
SUBPROC_SF_RE = re.compile(r"salesforce(?:\.com)?,?\s*(?:inc|llc)?\b", re.I)
SUBPROC_CTX_RE = re.compile(
    r"salesforce[^|<\n]{0,160}?(crm|customer relationship|customer support|sales|"
    r"marketing cloud|service cloud|pardot|tableau|slack|heroku|mulesoft)", re.I)


def subprocessor_signals(domain):
    for path in SUBPROC_PATHS:
        for host in ("www." + domain, domain):
            url = "https://{}{}".format(host, path)
            try:
                body, _headers = _fetch(url)
            except Exception:
                continue
            if len(body) < 1500 or not SUBPROC_PAGE_RE.search(body):
                continue
            if SUBPROC_SF_RE.search(body):
                text = re.sub(r"<[^>]+>", " ", body)
                m = SUBPROC_CTX_RE.search(text)
                note = re.sub(r"\s+", " ", m.group(0))[:90] if m else url
                return [("SUBPROCESSOR_DISCLOSURE", note)]
            return []  # page exists, Salesforce absent - treat as a negative
    return []


# ------------------------------------------------------------------ scoring
# Weights reflect measured precision, not guesswork. An Org ID published in
# DNS or in a form is self-declared by the customer and effectively certain.

WEIGHTS = {
    "ORG_ID_TXT": 60,
    "ORG_ID_FORM": 60,
    "SUBPROCESSOR_DISCLOSURE": 55,
    "PARDOT_VERIFY_TXT": 55,
    "MULTI_ORG": 0,   # qualification metadata, not extra evidence
    "WEB_TO_LEAD": 45,
    "EXPERIENCE_CLOUD": 40,
    "SERVICE_CLOUD_CHAT": 40,
    "COMMERCE_CLOUD": 40,
    "COMMERCE_CLOUD_HDR": 40,
    "SPF_SALESFORCE": 35,
    "PARDOT_HDR": 35,
    "SPF_MARKETING_CLOUD": 30,
    "SPF_PARDOT": 30,
    "PARDOT_TRACKER": 30,
    "MARKETING_CLOUD": 25,
    "SFDC_JS_GLOBALS": 25,
    "INTERACTION_STUDIO": 20,
    "SF_HOSTNAME_LINK": 15,
}
CNAME_WEIGHT = 40  # any CNAME_* prefix signal


def score(signals):
    total = 0
    for label, _ in signals:
        total += CNAME_WEIGHT if label.startswith("CNAME_") else WEIGHTS.get(label, 10)
    return min(total, 100)


def tier(signals, points):
    labels = {s for s, _ in signals}
    if labels & {"ORG_ID_TXT", "ORG_ID_FORM", "PARDOT_VERIFY_TXT",
                 "SUBPROCESSOR_DISCLOSURE"}:
        return "A"          # self-declared: Org ID, or named in a GDPR filing
    if points >= 40:
        return "B"          # strong technical fingerprint
    if points > 0:
        return "C"          # weak / single soft signal
    return ""


def check(domain, use_http=False, probe_cnames=True, use_subproc=False):
    domain = domain.strip().lower().lstrip(".")
    if not domain or "." not in domain:
        return None
    try:
        signals = dns_signals(domain, probe_cnames=probe_cnames)
    except LookupFailed as e:
        # Never a false zero: an unanswered lookup is reported as such so it
        # can be re-run, not filed as "no Salesforce".
        return {"domain": domain, "tier": "", "confidence": 0, "org_id": "",
                "signals": "LOOKUP_FAILED", "evidence": str(e)}
    if use_subproc and not signals:
        signals += subprocessor_signals(domain)
    if use_http and not signals:
        signals += http_signals(domain)
    points = score(signals)
    org = next((v for s, v in signals if s in ("ORG_ID_TXT", "ORG_ID_FORM")), "")
    return {
        "domain": domain,
        "tier": tier(signals, points),
        "confidence": points,
        "org_id": org,
        "signals": "|".join(s for s, _ in signals),
        "evidence": "; ".join("{}={}".format(s, v[:80]) for s, v in signals),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--domains", nargs="+", help="domains to check")
    src.add_argument("--file", help="file with one domain per line")
    ap.add_argument("--out", help="write CSV here (default: stdout summary only)")
    ap.add_argument("--workers", type=int, default=30)
    ap.add_argument("--resume", action="store_true",
                    help="continue from <out>.state instead of restarting; "
                         "appends to the existing CSV")
    ap.add_argument("--subproc", action="store_true",
                    help="add GDPR sub-processor disclosure layer for DNS misses "
                         "(Tier A, catches back-office use DNS cannot see)")
    ap.add_argument("--http", action="store_true",
                    help="add page-markup layer for DNS misses (slow, +~6%% recall)")
    ap.add_argument("--no-cnames", action="store_true",
                    help="skip tracker-CNAME probes (12x fewer DNS queries)")
    args = ap.parse_args()

    if args.file:
        with open(args.file, encoding="utf-8") as fh:
            domains = [l.strip() for l in fh if l.strip() and not l.startswith("#")]
    else:
        domains = args.domains

    if not HAVE_DNSPYTHON:
        print("[warn] dnspython not installed - falling back to DNS-over-HTTPS "
              "(~8 queries/sec). Run `pip install dnspython` for ~50x throughput.",
              file=sys.stderr)

    FIELDS = ["domain", "tier", "confidence", "org_id", "signals", "evidence"]
    # Stream HITS to disk as they land. A multi-million-domain sweep runs for
    # hours; collecting everything in memory and writing once at the end means
    # any crash, disconnect or Ctrl-C loses the whole run. Only matching rows
    # are streamed - writing 2M mostly-empty rows would be its own problem.
    #
    # --resume picks up from the last completed chunk, recorded in <out>.state.
    # A 10M sweep is ~19h and will outlive any one shell; without this, every
    # interruption restarts from zero.
    state_path = (args.out + ".state") if args.out else None
    start_offset = 0
    if args.resume and state_path and os.path.exists(state_path):
        try:
            start_offset = int(open(state_path).read().strip())
        except Exception:
            start_offset = 0
        print("[resume] skipping first {:,} domains".format(start_offset), file=sys.stderr)

    live = None
    if args.out:
        mode = "a" if (args.resume and start_offset) else "w"
        live_fh = open(args.out, mode, newline="", encoding="utf-8")
        live = csv.DictWriter(live_fh, fieldnames=FIELDS)
        if mode == "w":
            live.writeheader()
        live_fh.flush()

    # RETAIN HITS ONLY. Keeping every result costs ~880MB per 38k domains,
    # which is >20GB at 10M and dies long before the end. Non-hits are the
    # overwhelming majority and nothing downstream reads them - the streamed
    # CSV and these counters carry everything the summary needs.
    hits = []
    n_checked = 0
    n_failed = 0
    # Submit in chunks rather than all at once. Building one future per domain
    # up front is fine at 200k but dies on a 10M-domain sweep - the futures
    # list alone is gigabytes before a single lookup runs. Chunking keeps
    # memory flat and lets results land continuously.
    CHUNK = 20_000
    done = start_offset
    with cf.ThreadPoolExecutor(args.workers) as pool:
        for start in range(start_offset, len(domains), CHUNK):
            batch = domains[start:start + CHUNK]
            futures = [pool.submit(check, d, args.http, not args.no_cnames, args.subproc)
                       for d in batch]
            for fut in cf.as_completed(futures):
                done += 1
                i = done
                row = fut.result()
                if row:
                    n_checked += 1
                    if row["signals"] == "LOOKUP_FAILED":
                        n_failed += 1
                    if row["tier"]:
                        hits.append(row)
                        if live:
                            live.writerow(row)
                if i % 2000 == 0:
                    if live:
                        live_fh.flush()
                    # Running count, not a rescan. The previous version did
                    # sum(...) over every row each time, making the whole run
                    # O(n^2) - at 10M that is ~5e10 comparisons of pure waste.
                    # Rate is over domains processed THIS run, not over `i`
                    # (which includes everything skipped by --resume) - else a
                    # resumed run reports a meaningless fraction.
                    print("  ...{}/{}  hits={} ({:.2f}% of {} done) failed={}".format(
                        i, len(domains), len(hits),
                        100.0 * len(hits) / max(n_checked, 1), n_checked, n_failed),
                        file=sys.stderr, flush=True)
            # Whole chunk finished -> safe to record the offset. Resuming from
            # a chunk boundary re-does at most CHUNK domains, which is cheap
            # insurance against a partially-consumed chunk.
            if live:
                live_fh.flush()
            if state_path:
                with open(state_path, "w") as sfh:
                    sfh.write(str(min(start + CHUNK, len(domains))))
    if live:
        live_fh.close()

    hits.sort(key=lambda r: (-r["confidence"], r["domain"]))

    if args.out:
        # Re-read the streamed file (it holds earlier resumed segments too),
        # dedupe, sort, rewrite. Sorting only `hits` from this process would
        # silently drop everything written before a resume.
        allrows = {}
        try:
            with open(args.out, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    if r.get("domain"):
                        allrows[r["domain"]] = r
        except Exception:
            pass
        for r in hits:
            allrows[r["domain"]] = {k: str(r[k]) for k in FIELDS}
        final = sorted(allrows.values(),
                       key=lambda r: (-int(r.get("confidence") or 0), r["domain"]))
        with open(args.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(final)
        print("wrote {} hits -> {}".format(len(final), args.out))

    by_tier = {}
    for r in hits:
        by_tier[r["tier"]] = by_tier.get(r["tier"], 0) + 1
    print("\nchecked {}  |  detected {} ({:.2f}%)".format(
        n_checked, len(hits), 100.0 * len(hits) / max(n_checked, 1)))
    if n_failed:
        print("  lookup failed (retry these, NOT negatives): {} ({:.2f}%)".format(
            n_failed, 100.0 * n_failed / max(n_checked, 1)))
    for t in ("A", "B", "C"):
        if by_tier.get(t):
            print("  tier {}: {}".format(t, by_tier[t]))
    for r in hits[:20]:
        print("  [{}] {:<30} {:>3}  {}".format(
            r["tier"], r["domain"], r["confidence"], r["evidence"][:100]))


if __name__ == "__main__":
    main()
