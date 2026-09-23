#!/usr/bin/env python3
"""
ats_detect.py - detect Salesforce usage from public job postings.

Job postings are the only method that reliably sees a back-office CRM, which is
why the vendors that are good at Salesforce (TheirStack, PredictLeads) read
postings instead of crawling. The bottleneck is not the ATS APIs - they are all
free and unauthenticated - it is mapping a company domain to its ATS tenant.

This does that two ways:
  1. read the company's own careers page and extract ATS links (reliable)
  2. guess the tenant slug from the domain label (cheap, wide)

Then it pulls the board and matches Salesforce terms in the FULL job body.
Title matching finds nothing: measured 0 of 6 companies had "Salesforce" in any
job title while 6-21% of their job bodies mentioned it.

Usage:
    python ats_detect.py --domains stripe.com nvidia.com --verbose
    python ats_detect.py --file domains.txt --out ats_results.csv --workers 12
"""
import argparse, csv, gzip, html, json, re, ssl, sys, urllib.parse, urllib.request
import concurrent.futures as cf

UA = "Mozilla/5.0 (compatible; SalesforceTechnographicResearch/1.0)"
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE

# Body-text terms. Ordered roughly by how strongly each implies a live org.
STRONG = re.compile(
    r"\b(salesforce administrator|salesforce developer|salesforce architect|"
    r"apex|soql|visualforce|lightning web component|lwc\b|sales cloud|service cloud|"
    r"salesforce cpq|\bcpq\b|pardot|marketing cloud|mulesoft|einstein analytics|"
    r"tableau crm|veeva|ncino|vlocity|salesforce admin)\b", re.I)
WEAK = re.compile(r"\b(salesforce|sfdc)\b", re.I)

ATS_LINK = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([a-z0-9_-]+)", re.I)),
    ("lever", re.compile(r"jobs\.lever\.co/([a-z0-9_-]+)", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([a-z0-9_-]+)", re.I)),
    ("smartrecruiters", re.compile(r"(?:careers|jobs)\.smartrecruiters\.com/([a-z0-9_-]+)", re.I)),
    ("workable", re.compile(r"apply\.workable\.com/([a-z0-9_-]+)", re.I)),
    ("recruitee", re.compile(r"([a-z0-9-]+)\.recruitee\.com", re.I)),
    ("teamtailor", re.compile(r"([a-z0-9-]+)\.teamtailor\.com", re.I)),
    ("personio", re.compile(r"([a-z0-9-]+)\.jobs\.personio\.(?:com|de)", re.I)),
    ("workday", re.compile(r"([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z-]+/)?([A-Za-z0-9_-]+)", re.I)),
]

CAREER_PATHS = ["/careers", "/jobs", "/careers/", "/about/careers", "/company/careers",
                "/en/careers", "/career", "/join-us", "/work-with-us",
                "/en-us/about-nvidia/careers", "/about/jobs", "/about-us/careers",
                "/company/jobs", "/en/jobs", "/careers/jobs", "/us/en/careers"]

# Workday is where large enterprises post and its API takes a server-side
# searchText, so it is one request per company - but you need tenant AND site.
# The root host usually redirects to the default site, which reveals it.
WD_SUBS = ["wd1", "wd3", "wd5", "wd2", "wd12", "wd103", "wd101", "wd10"]
WD_SITE_RE = re.compile(r"myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)")


def discover_workday(domain):
    """Probe <label>.wdN.myworkdayjobs.com and read the site name off the
    redirect. Returns (tenant, wd, site) or None."""
    label = domain.split(".")[0].replace("-", "")
    for wd in WD_SUBS:
        base = "https://{}.{}.myworkdayjobs.com/".format(label, wd)
        try:
            req = urllib.request.Request(base, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=12, context=CTX) as r:
                final, body = r.geturl(), r.read(200_000).decode("utf-8", "ignore")
        except Exception:
            continue
        m = WD_SITE_RE.search(final) or WD_SITE_RE.search(body)
        if m and m.group(1).lower() not in ("wday", "en-us"):
            return label, wd, m.group(1)
    return None


def fetch(url, timeout=15, data=None, headers=None):
    h = {"User-Agent": UA, "Accept-Encoding": "gzip"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        raw = r.read(3_000_000)
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "ignore")


# ---------------------------------------------------------------- discovery

def discover_from_careers(domain):
    """Read the company's careers page and pull out ATS links. Most reliable."""
    found = []
    for path in CAREER_PATHS:
        for host in ("www." + domain, domain):
            try:
                body = fetch("https://{}{}".format(host, path))
            except Exception:
                continue
            for name, rx in ATS_LINK:
                m = rx.search(body)
                if m:
                    found.append((name, m.groups()))
            if found:
                return found
            break
    return found


def slug_candidates(domain):
    label = domain.split(".")[0]
    out = [label]
    if "-" in label:
        out.append(label.replace("-", ""))
    return list(dict.fromkeys(out))


# ------------------------------------------------------------------ boards

def greenhouse(slug):
    d = json.loads(fetch("https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true".format(slug), 60))
    return [(j.get("title", ""), html.unescape(j.get("content", "") or "")) for j in d.get("jobs", [])]


def lever(slug):
    d = json.loads(fetch("https://api.lever.co/v0/postings/{}?mode=json".format(slug), 45))
    return [(j.get("text", ""), json.dumps(j.get("lists", [])) + (j.get("descriptionPlain", "") or "")) for j in d]


def ashby(slug):
    d = json.loads(fetch("https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=false".format(slug), 45))
    return [(j.get("title", ""), (j.get("descriptionPlain") or "")) for j in d.get("jobs", [])]


def smartrecruiters(slug):
    d = json.loads(fetch("https://api.smartrecruiters.com/v1/companies/{}/postings?limit=100".format(slug), 45))
    return [(j.get("name", ""), json.dumps(j)) for j in d.get("content", [])]


def workable(slug):
    d = json.loads(fetch("https://apply.workable.com/api/v1/widget/accounts/{}".format(slug), 45))
    return [(j.get("title", ""), json.dumps(j)) for j in d.get("jobs", [])]


def workday(tenant, wd, site):
    """One request per tenant thanks to server-side searchText - the cheapest
    high-signal check available, and Workday is where enterprises post."""
    url = "https://{}.{}.myworkdayjobs.com/wday/cxs/{}/{}/jobs".format(tenant, wd, tenant, site)
    body = json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0,
                       "searchText": "Salesforce"}).encode()
    d = json.loads(fetch(url, 45, data=body, headers={"Content-Type": "application/json"}))
    n = d.get("total", 0)
    titles = [p.get("title", "") for p in d.get("jobPostings", [])]
    return n, titles


BOARDS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby,
          "smartrecruiters": smartrecruiters, "workable": workable}


def check(domain):
    row = {"domain": domain, "ats": "", "slug": "", "jobs": 0,
           "sf_jobs": 0, "strong_jobs": 0, "signal": "", "evidence": ""}

    hits = discover_from_careers(domain)
    tried = [(n, g) for n, g in hits]
    if not any(n == "workday" for n, _ in tried):
        wd = discover_workday(domain)
        if wd:
            tried.insert(0, ("workday", wd))
    for name in ("greenhouse", "lever", "ashby", "smartrecruiters", "workable"):
        for cand in slug_candidates(domain):
            if not any(n == name for n, _ in tried):
                tried.append((name, (cand,)))

    for name, groups in tried:
        try:
            if name == "workday":
                tenant, wd, site = groups[0], groups[1], groups[2]
                n, titles = workday(tenant, wd, site)
                row.update(ats="workday", slug=tenant, sf_jobs=n,
                           strong_jobs=sum(1 for t in titles if STRONG.search(t)),
                           evidence="; ".join(titles[:3])[:150])
                row["signal"] = "ATS_SALESFORCE_JOBS" if n else ""
                return row
            postings = BOARDS[name](groups[0])
            if not postings:
                continue
            sf = [(t, b) for t, b in postings if WEAK.search(b or "") or WEAK.search(t or "")]
            strong = [(t, b) for t, b in sf if STRONG.search(b or "")]
            row.update(ats=name, slug=groups[0], jobs=len(postings),
                       sf_jobs=len(sf), strong_jobs=len(strong),
                       evidence="; ".join(t for t, _ in (strong or sf)[:3])[:150])
            row["signal"] = "ATS_SALESFORCE_JOBS" if sf else ""
            return row
        except Exception:
            continue
    return row


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--domains", nargs="+")
    src.add_argument("--file")
    ap.add_argument("--out")
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()

    doms = ([l.strip() for l in open(a.file, encoding="utf-8") if l.strip()]
            if a.file else a.domains)

    rows = []
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, r in enumerate(ex.map(check, doms), 1):
            rows.append(r)
            if a.verbose and r["ats"]:
                print("  {:<26} {:<16} jobs={:<5} sf={:<4} strong={:<4} {}".format(
                    r["domain"], r["ats"], r["jobs"], r["sf_jobs"], r["strong_jobs"],
                    r["evidence"][:60]))
            if i % 25 == 0:
                print("  ...{}/{}".format(i, len(doms)), file=sys.stderr, flush=True)

    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader(); w.writerows(rows)

    n = len(rows)
    board = sum(1 for r in rows if r["ats"])
    sf = sum(1 for r in rows if r["sf_jobs"])
    strong = sum(1 for r in rows if r["strong_jobs"])
    print("\n  domains                 {}".format(n))
    print("  public ATS board found  {:>4}  {:>5.1f}%".format(board, 100.0 * board / max(n, 1)))
    print("  ...mentioning Salesforce{:>4}  {:>5.1f}% of all | {:>5.1f}% of boards".format(
        sf, 100.0 * sf / max(n, 1), 100.0 * sf / max(board, 1)))
    print("  ...STRONG role signal   {:>4}  {:>5.1f}% of all | {:>5.1f}% of boards".format(
        strong, 100.0 * strong / max(n, 1), 100.0 * strong / max(board, 1)))
    by = {}
    for r in rows:
        if r["ats"]:
            by[r["ats"]] = by.get(r["ats"], 0) + 1
    for k, v in sorted(by.items(), key=lambda x: -x[1]):
        print("    {:<18} {}".format(k, v))


if __name__ == "__main__":
    main()
