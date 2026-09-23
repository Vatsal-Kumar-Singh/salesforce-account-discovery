"""Per-layer recall calibration against ground truth.

Every domain fed in is a KNOWN Salesforce customer (named in Salesforce's own
customer-story sitemaps), so every miss is a false negative and per-layer
recall is directly measurable. Precision is not measurable here - there are no
known negatives - but note that ORG_ID_TXT and SUBPROCESSOR_DISCLOSURE are
self-declared by the company, so their precision is ~100% by construction.

Runs each layer INDEPENDENTLY (not short-circuited) so we can see true
per-layer coverage and overlap, which the production detector hides by
stopping at the first hit.
"""
import json, sys, importlib.util, collections
import concurrent.futures as cf

spec = importlib.util.spec_from_file_location("sfd", sys.argv[3])
sfd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sfd)

LAYERS = ["dns_orgid", "dns_pardotverify", "dns_spf", "dns_cname",
          "subprocessor", "http_markup"]


def profile(arg):
    domain, heavy = arg
    res = {k: [] for k in LAYERS}
    res["_heavy"] = heavy
    try:
        txt = " ".join(sfd.dns_query(domain, "TXT"))
    except Exception:
        txt = ""
    m = sfd.ORG_ID_RE.search(txt)
    if m:
        res["dns_orgid"].append(m.group(1))
    pv = sfd.PARDOT_VERIFY_RE.search(txt)
    if pv:
        res["dns_pardotverify"].append(pv.group(1))
    for label, pat in sfd.SPF_PATTERNS:
        h = pat.search(txt)
        if h:
            res["dns_spf"].append(label)
    for p in sfd.CNAME_PREFIXES:
        try:
            a = " ".join(sfd.dns_query(p + "." + domain, "CNAME"))
        except Exception:
            continue
        if sfd.CNAME_TARGET_RE.search(a):
            res["dns_cname"].append(p + ":" + a.strip(". ")[:50])
            break
    if heavy:
        try:
            sp = sfd.subprocessor_signals(domain)
            if sp:
                res["subprocessor"].append(sp[0][1][:70])
        except Exception:
            pass
        try:
            hh = sfd.http_signals(domain)
            for lab, _v in hh:
                res["http_markup"].append(lab)
        except Exception:
            pass
    return domain, res


import random
doms = [l.strip() for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
heavy_n = int(sys.argv[5]) if len(sys.argv) > 5 else len(doms)
random.seed(7)
heavy_set = set(random.sample(doms, min(heavy_n, len(doms))))
work = [(d, d in heavy_set) for d in doms]
rows = []
with cf.ThreadPoolExecutor(int(sys.argv[4]) if len(sys.argv) > 4 else 20) as ex:
    for i, r in enumerate(ex.map(profile, work), 1):
        rows.append(r)
        if i % 50 == 0:
            print("  ...{}/{}".format(i, len(doms)), file=sys.stderr, flush=True)

json.dump([(d, r) for d, r in rows], open(sys.argv[2], "w", encoding="utf-8"))

n = len(rows)
heavy_rows = [(d, r) for d, r in rows if r["_heavy"]]
hn = len(heavy_rows)
label = sys.argv[6] if len(sys.argv) > 6 else "domains"
print("\n" + "=" * 70)
print("PER-LAYER HIT RATE  |  {}  |  n={} (heavy layers n={})".format(label, n, hn))
print("=" * 70)
for k in ("dns_orgid", "dns_pardotverify", "dns_spf", "dns_cname"):
    h = sum(1 for _d, r in rows if r[k])
    print("  {:<16} {:>4}/{:<5} {:>5.1f}%".format(k, h, n, 100.0 * h / max(n, 1)))
for k in ("subprocessor", "http_markup"):
    h = sum(1 for _d, r in heavy_rows if r[k])
    print("  {:<16} {:>4}/{:<5} {:>5.1f}%   (sampled)".format(k, h, hn, 100.0 * h / max(hn, 1)))

DNSK = ("dns_orgid", "dns_pardotverify", "dns_spf", "dns_cname")
SELFDECL = ("dns_orgid", "dns_pardotverify", "subprocessor")
anydns = sum(1 for _d, r in rows if any(r[k] for k in DNSK))
selfd = sum(1 for _d, r in rows if r["dns_orgid"] or r["dns_pardotverify"])
print("\n  SELF-DECLARED (orgid or pardot-verify): {:>4}/{:<5} {:>5.1f}%".format(
    selfd, n, 100.0 * selfd / max(n, 1)))
anyall = sum(1 for _d, r in heavy_rows if any(r[k] for k in LAYERS))
print("\n  DNS (any of 4)   {:>4}/{:<5} {:>5.1f}%".format(anydns, n, 100.0 * anydns / max(n, 1)))
print("  ALL LAYERS       {:>4}/{:<5} {:>5.1f}%   (on heavy sample)".format(
    anyall, hn, 100.0 * anyall / max(hn, 1)))

print("\n  incremental lift over DNS (heavy sample, n={}):".format(hn))
base = {d for d, r in heavy_rows if any(r[k] for k in DNSK)}
for k in ("subprocessor", "http_markup"):
    extra = {d for d, r in heavy_rows if r[k]} - base
    print("    +{:<14} {:>4} new ({:+.1f} pts)".format(k, len(extra), 100.0 * len(extra) / max(hn, 1)))

print("\n  overlap matrix (share of layer-A hits also caught by layer-B):")
sets = {k: {d for d, r in heavy_rows if r[k]} for k in LAYERS}
print("      " + "".join("{:>14}".format(k[:13]) for k in LAYERS))
for a in LAYERS:
    line = "  {:<14}".format(a[:13])
    for b in LAYERS:
        line += "{:>13}%".format(int(100 * len(sets[a] & sets[b]) / max(len(sets[a]), 1)))
    print(line)

print("\n  top signals seen:")
cnt = collections.Counter()
for _d, r in rows:
    for k in LAYERS:
        for v in r[k]:
            cnt[k + ":" + (v.split(":")[0] if k == "dns_cname" else (v if k in ("dns_spf", "http_markup") else "hit"))] += 1
for sig, c in cnt.most_common(18):
    print("    {:<46} {}".format(sig, c))
