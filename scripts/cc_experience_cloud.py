#!/usr/bin/env python3
"""
cc_experience_cloud.py - harvest named Salesforce org slugs from Common Crawl.

Salesforce Experience Cloud / Sites portals live on customer-named hosts:
    <orgslug>.my.site.com
    <orgslug>.force.com
    <orgslug>.secure.force.com
    <orgslug>.my.salesforce-sites.com

These are PUBLIC support/community/partner portals, so Common Crawl actually
crawls them - unlike login-gated *.my.salesforce.com, which is why Certificate
Transparency (a single wildcard cert) yields nothing here but the URL index does.

Each slug is a customer identifier: 1800accountant, 3dsystems, 3plearning,
360-payments. Tier A evidence with a crawl URL as the artifact.

Usage:
    python cc_experience_cloud.py --out sf_org_slugs.csv
    python cc_experience_cloud.py --out slugs.csv --crawls 8      # go deeper
"""
import argparse, csv, json, re, sys, time, urllib.parse, urllib.request
import concurrent.futures as cf

UA = "Mozilla/5.0 (compatible; SalesforceOrgHarvest/1.0; +mailto:vatsal.singh@ivedha.com)"
COLLINFO = "https://index.commoncrawl.org/collinfo.json"

PATTERNS = [
    ("my.site.com", re.compile(r"https?://([a-z0-9][a-z0-9-]*(?:--[a-z0-9-]+)?)\.my\.site\.com", re.I)),
    ("force.com", re.compile(r"https?://([a-z0-9][a-z0-9-]*)\.(?:secure\.)?force\.com", re.I)),
    ("salesforce-sites.com", re.compile(r"https?://([a-z0-9][a-z0-9-]*)\.my\.salesforce-sites\.com", re.I)),
    ("lightning.force.com", re.compile(r"https?://([a-z0-9][a-z0-9-]*)\.lightning\.force\.com", re.I)),
]

# Salesforce's own properties and generic hosts - never customers.
EXCLUDE = re.compile(
    r"^(www|login|test|help|developer|trailhead|trailblazer|appexchange|na\d+|cs\d+|"
    r"eu\d+|ap\d+|um\d+|gs\d+|sfdc.*|salesforce.*|site|sites|c|s|my|page|pages|"
    r"visualforce|documentforce|content|static|files?|img|cdn|assets)$", re.I)


def get(url, timeout=300, tries=6):
    """The Common Crawl index rate-limits hard - it returns 502/503 under even
    modest concurrency. Measured: at 4 workers, ~2 of every 3 page fetches
    failed silently and the harvest under-collected by ~70%. Serial requests
    with exponential backoff are slower but actually complete."""
    delay = 5
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            if body and not body.lstrip()[:1] == b"<":   # HTML = an error page
                return body
        except Exception:
            pass
        time.sleep(delay)
        delay = min(delay * 2, 90)
    return None


def crawl_ids(n):
    raw = get(COLLINFO, timeout=60)
    if not raw:
        return ["CC-MAIN-2026-34"]
    return [c["id"] for c in json.loads(raw)][:n]


def num_pages(crawl, pattern):
    raw = get("https://index.commoncrawl.org/{}-index?url={}&output=json&showNumPages=true".format(
        crawl, urllib.parse.quote(pattern, safe="")), timeout=120)
    try:
        return int(json.loads(raw).get("pages", 0))
    except Exception:
        return 0


def fetch_page(args):
    crawl, pattern, page, label, rx = args
    raw = get("https://index.commoncrawl.org/{}-index?url={}&output=json&page={}".format(
        crawl, urllib.parse.quote(pattern, safe=""), page), timeout=300)
    out = {}
    if not raw:
        return out
    for line in raw.decode("utf-8", "ignore").splitlines():
        if not line.startswith("{"):
            continue
        try:
            url = json.loads(line).get("url", "")
        except Exception:
            continue
        m = rx.match(url)
        if not m:
            continue
        slug = m.group(1).lower()
        # sandbox portals look like acme--uat.my.site.com - keep the real org
        base = slug.split("--")[0]
        if EXCLUDE.match(base) or len(base) < 2:
            continue
        out.setdefault(base, (label, url))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="sf_org_slugs.csv")
    ap.add_argument("--crawls", type=int, default=3, help="how many recent crawls")
    ap.add_argument("--workers", type=int, default=1,
                    help="keep at 1 - the CC index 502s under concurrency (see get())")
    args = ap.parse_args()

    crawls = crawl_ids(args.crawls)
    print("crawls: {}".format(", ".join(crawls)), file=sys.stderr)

    jobs = []
    for crawl in crawls:
        for label, rx in PATTERNS:
            pattern = "*." + label
            pages = num_pages(crawl, pattern)
            print("  {} {:<24} pages={}".format(crawl, pattern, pages), file=sys.stderr)
            for p in range(pages):
                jobs.append((crawl, pattern, p, label, rx))

    found = {}
    empty = 0
    with cf.ThreadPoolExecutor(args.workers) as ex:
        for i, part in enumerate(ex.map(fetch_page, jobs), 1):
            if not part:
                empty += 1
            for slug, (label, url) in part.items():
                found.setdefault(slug, (label, url))
            print("  ...{}/{} pages, {} slugs, {} empty".format(
                i, len(jobs), len(found), empty), file=sys.stderr, flush=True)
    if empty:
        print("  WARNING: {}/{} index pages returned nothing - rerun to fill gaps"
              .format(empty, len(jobs)), file=sys.stderr)

    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["org_slug", "host_pattern", "evidence_url"])
        for slug in sorted(found):
            label, url = found[slug]
            w.writerow([slug, label, url])

    print("\nDISTINCT Salesforce org slugs: {}".format(len(found)))
    print("written -> {}".format(args.out))
    by = {}
    for _s, (label, _u) in found.items():
        by[label] = by.get(label, 0) + 1
    for k, v in sorted(by.items(), key=lambda x: -x[1]):
        print("  {:<24} {}".format(k, v))


if __name__ == "__main__":
    main()
