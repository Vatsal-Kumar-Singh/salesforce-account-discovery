"""Resolve Salesforce customer-story slugs -> verified company domains.

Two phases so we never trust a bare DNS hit:
  1. candidate generation + A-record existence check (fast, UDP DNS)
  2. HTTP verification - the homepage must actually mention the company token,
     which filters parked domains, squatters and coincidental matches.
"""
import re, sys, ssl, gzip, json, random, urllib.parse, urllib.request
import concurrent.futures as cf
import dns.resolver

RESOLVERS = ["1.1.1.1", "8.8.8.8", "9.9.9.9", "8.8.4.4", "1.0.0.1", "208.67.222.222"]
TLDS = [".com", ".co.uk", ".de", ".fr", ".jp", ".in", ".com.au", ".ca", ".nl",
        ".se", ".es", ".it", ".com.br", ".mx", ".org", ".net", ".io", ".com.mx",
        ".be", ".ch", ".at", ".dk", ".no", ".fi", ".pt", ".pl", ".co.jp"]

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (compatible; GTMResearch/1.0; +mailto:vatsal.singh@ivedha.com)"

STOP = {"group", "inc", "corp", "company", "the", "global", "international"}


def candidates(slug):
    s = urllib.parse.unquote(slug).lower()
    s = re.sub(r"[^a-z0-9\- ]", "", s).replace(" ", "-")
    toks = [t for t in s.split("-") if t]
    if not toks:
        return [], ""
    forms = []
    forms.append("".join(toks))                       # airindia
    if len(toks) > 1:
        forms.append("-".join(toks))                  # air-india
        core = [t for t in toks if t not in STOP]
        if core and core != toks:
            forms.append("".join(core))               # absa  (from absa-group)
        forms.append(toks[0])                         # air
    seen, out = set(), []
    for f in forms:
        if len(f) < 2 or f in seen:
            continue
        seen.add(f)
        for tld in TLDS:
            out.append(f + tld)
    return out, "".join(toks)


def has_a(host):
    r = dns.resolver.Resolver(configure=False)
    r.nameservers = [random.choice(RESOLVERS)]
    r.lifetime = 4.0; r.timeout = 4.0
    try:
        r.resolve(host, "A")
        return True
    except Exception:
        return False


def fetch_title(domain):
    for host in ("www." + domain, domain):
        try:
            req = urllib.request.Request("https://" + host + "/",
                                         headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=12, context=ctx) as r:
                raw = r.read(300_000)
                final = r.geturl()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            body = raw.decode("utf-8", "ignore")
            m = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
            title = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
            return title, body[:120_000], final
        except Exception:
            continue
    return None, None, None


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def label_of(domain):
    """Registrable label, e.g. absagroup.co.uk -> absagroup"""
    return domain.split(".")[0]


def resolve(slug):
    cands, key = candidates(slug)
    if not key:
        return slug, "", "no_candidates"
    # phase 1 - order matters: .com forms first
    live = [c for c in cands[:14] if has_a(c)] or [c for c in cands[14:] if has_a(c)]
    if not live:
        return slug, "", "no_dns"
    # Strict: the domain label must BE the slug (or its stopword-stripped core).
    # Without this, "360-mms-marketing" happily resolves to 360.com (Qihoo).
    core = "".join(t for t in urllib.parse.unquote(slug).lower().split("-")
                   if t and t not in STOP)
    allowed = {norm(key), norm(core)}
    strict = [c for c in live if norm(label_of(c)) in allowed]
    if not strict:
        return slug, live[0], "label_mismatch"
    # phase 2 - content verification
    for cand in strict[:4]:
        title, body, _final = fetch_title(cand)
        if title is None:
            continue
        nk, nt = norm(key), norm(title)
        first = norm(urllib.parse.unquote(slug).split("-")[0])
        if nk and (nk in nt or nt.startswith(first) or (len(first) > 3 and first in nt)):
            return slug, cand, "verified_title"
        if body and nk and len(nk) > 4 and norm(body[:40_000]).count(nk) >= 2:
            return slug, cand, "verified_body"
    return slug, strict[0], "dns_only"


slugs = [l.strip() for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
out = []
with cf.ThreadPoolExecutor(int(sys.argv[3]) if len(sys.argv) > 3 else 24) as ex:
    for i, r in enumerate(ex.map(resolve, slugs), 1):
        out.append(r)
        if i % 100 == 0:
            print("  ...{}/{}".format(i, len(slugs)), file=sys.stderr, flush=True)

with open(sys.argv[2], "w", encoding="utf-8") as fh:
    json.dump(out, fh)

from collections import Counter
c = Counter(s for _, _, s in out)
print("\nresolution outcomes:", dict(c))
ver = [(a, b) for a, b, s in out if s.startswith("verified")]
print("VERIFIED domains: {}/{} ({:.0f}%)".format(len(ver), len(out), 100.0 * len(ver) / len(out)))
print("sample:", ver[:12])
