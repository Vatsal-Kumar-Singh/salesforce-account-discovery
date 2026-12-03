#!/usr/bin/env python3
"""ha_ingest.py - turn a BigQuery HTTP Archive export into a confirmed-list source.

HTTP Archive is a different evidence chain from the DNS sweep, not a larger
version of one. DNS sees what a company publishes about itself; HTTP Archive
sees what its homepage actually served to a real browser on crawl day.

WHICH PRODUCTS COUNT, AND WHY - ALL OF IT MEASURED

Every product below was scored the same way (scripts/ha_corroborate.py):
restrict to domains where this product is the ONLY Salesforce detection AND
the domain is one the 10M DNS sweep actually queried, then ask what share of them
publish a Salesforce Org ID or Pardot record in their own DNS. The control is
the base rate - 0.38%, what a random swept domain scores.

    product                      solo domains   DNS-confirmed   x base
    Account Engagement (Pardot)        17,019           70.2%     186x
    Salesforce (core)                  30,888           12.1%      32x
    Salesforce Desk                     1,391           10.8%      29x
    Interaction Studio                    968            3.7%      10x
    Audience Studio                     1,530            0.5%       1x
    Marketing Cloud Email Studio            8            0.0%       0x

COUNTED: Account Engagement, Salesforce core, Desk. Also Commerce Cloud and
Service Cloud - both appear on zero domains by themselves, so they never admit
a row on their own and serve only to label one already admitted on other
evidence.

REJECTED, and the reasons differ:

  Audience Studio   0.5% against a 0.38% base is chance. A .krxd.net beacon is
                    routinely dropped by an ad partner or tag manager onto a
                    site with no Salesforce relationship. 1,530 domains would
                    have entered on it. This is the SPF tier exactly - cut for
                    matching 1.6% of a random control - and the only reason it
                    was caught is that it was measured instead of assumed.

  Interaction Studio 3.7%, 10x base. Above chance but far too weak for a list
                    whose whole claim is that every row carries a quotable
                    artifact.

  Email Studio      8 domains, none confirmed. Not enough to judge, so not
                    included.

  Heroku            Salesforce-owned but sold and run standalone. A dyno says
                    nothing about a CRM org, and it is the obvious thing a
                    naive "salesforce" filter sweeps up.

One prior was wrong and the data corrected it: Salesforce Desk looked like a
throwaway, since Desk.com was retired in 2018 and a 2026 detection should be
an abandoned embed. It scores 29x base, level with core Salesforce. Whatever
the rule is matching, it lands on real Salesforce customers, so it stays.

A caution on reading these numbers: they measure AGREEMENT with DNS, not
precision. DNS recall among real customers is only 45-65%, so disagreement can
mean DNS is blind rather than that HTTP Archive is wrong. Commerce Cloud is
the clear case - it corroborates at just 3.8%, but the domains are Bata,
Currys, Skechers, Michael Kors and Hot Topic, which are unmistakable
Demandware storefronts. Its fingerprint is Salesforce's own infrastructure
answering a request, which cannot be faked or left behind by a stale embed.
Low agreement there is a DNS blind spot, and that makes those rows more
valuable, not less. The rejections above are not based on agreement alone -
each one is a signal that is both unconfirmed AND mechanically explainable as
something a non-customer can emit.

Usage:
    python ha_ingest.py --in data/_ha_raw.csv --out data/ha_salesforce_origins.csv
"""
import argparse
import csv
import re
import sys

# Exact Wappalyzer names, as returned by the discovery pass against the
# 2026-11-01 crawl. strength: "hosting" means Salesforce infrastructure served
# the page; "instrumentation" means Salesforce code ran on someone else's.
COUNTED = {
    "Salesforce Marketing Cloud Account Engagement": ("Account Engagement", "instrumentation"),
    "Salesforce":                                    ("Salesforce core",    "instrumentation"),
    "Salesforce Desk":                               ("Desk",               "instrumentation"),
    "Salesforce Commerce Cloud":                     ("Commerce Cloud",     "hosting"),
    "Salesforce Service Cloud":                      ("Service Cloud",      "instrumentation"),
}

# Kept out on purpose. Counted and reported so the discard is visible rather
# than silent - a filter nobody can see the effect of is a filter nobody can
# check.
REJECTED = {
    "Salesforce Audience Studio":              "0.5% vs 0.38% base - chance",
    "Salesforce Interaction Studio":           "3.7%, 10x base - too weak",
    "Salesforce Marketing Cloud Email Studio": "8 domains, none confirmed",
    "Heroku":                                  "standalone PaaS, not CRM evidence",
}

OUT_FIELDS = ["domain", "products", "strength", "best_rank", "clients",
              "months_seen", "first_seen", "last_seen", "evidence_url", "evidence"]

# Tenure threshold. Measured, like everything else here: DNS confirmation
# climbs monotonically with the number of monthly crawls a detection appears
# in - 19.3% at one crawl, 38.5% at 19-24. The break is put at 19 because that
# is where the rate jumps rather than drifts (67x base below it, 102x above).
#
# The low end is the more interesting half of that result. A single-month
# detection still scores 51x the base rate, so a one-off sighting is a
# flickered render, not a false positive, and dropping those rows would throw
# away real customers to tidy up a number.
SUSTAINED = 19


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True, action="append",
                    help="crawl export(s); repeatable. Homepage and secondary-"
                         "page exports are both read, and a domain found in "
                         "either counts once.")
    ap.add_argument("--history",
                    help="multi-crawl export carrying months_seen/first_seen")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    out_rows = []
    rejected_only = 0
    rejected_hits, unknown = {}, {}

    # Tenure, where the history pass saw the domain. The single-crawl export
    # covers both desktop and mobile; the history pass is desktop-only, so
    # neither is a superset and both are read.
    hist = {}
    if a.history:
        with open(a.history, encoding="utf-8-sig", errors="replace") as fh:
            for r in csv.DictReader(fh):
                d = (r.get("domain") or "").strip().lower()
                if d:
                    hist[d] = r

    rows = []
    for path in a.inp:
        rows.extend(csv.DictReader(open(path, encoding="utf-8-sig", errors="replace")))
    seen = {(r.get("domain") or "").strip().lower() for r in rows}
    for d, hr in hist.items():
        if d not in seen:
            rows.append({"domain": d, "technologies": hr.get("technologies"),
                         "best_rank": hr.get("best_rank"),
                         "sample_page": hr.get("sample_page"), "clients": ""})

    if True:
        for r in rows:
            dom = (r.get("domain") or "").strip().lower()
            if not dom or "." not in dom:
                continue
            names = [t.strip() for t in re.split(r"[|,]", r.get("technologies") or "")
                     if t.strip()]
            labels, strengths = [], []
            for n in names:
                if n in COUNTED:
                    lab, st = COUNTED[n]
                    labels.append(lab)
                    strengths.append(st)
                elif n in REJECTED:
                    rejected_hits[n] = rejected_hits.get(n, 0) + 1
                else:
                    unknown[n] = unknown.get(n, 0) + 1
            if not labels:
                rejected_only += 1
                continue
            labels = sorted(set(labels))
            strength = "hosting" if "hosting" in strengths else "instrumentation"
            url = (r.get("sample_page") or "").strip()
            clients = (r.get("clients") or "").strip()
            h = hist.get(dom) or {}
            months = (h.get("months_seen") or "").strip()
            first = (h.get("first_seen") or "").strip()
            last = (h.get("last_seen") or "").strip()
            if months.isdigit() and int(months) > 1:
                tenure = " - seen in {} monthly crawls, {} to {}".format(
                    months, first, last)
            elif months:
                tenure = " - seen in 1 monthly crawl ({})".format(first)
            else:
                tenure = ""
            if strength != "hosting" and months.isdigit() and int(months) >= SUSTAINED:
                strength = "sustained"
            out_rows.append({
                "domain": dom,
                "products": " + ".join(labels),
                "strength": strength,
                "best_rank": (r.get("best_rank") or h.get("best_rank") or "").strip(),
                "clients": clients,
                "months_seen": months,
                "first_seen": first,
                "last_seen": last,
                "evidence_url": url,
                "evidence": "HTTP Archive detected {} on {}{}{}".format(
                    " + ".join(labels), url or dom,
                    " (desktop and mobile)" if clients == "2" else "", tenure),
            })

    best = {}
    rank_st = {"hosting": 0, "sustained": 1, "instrumentation": 2}
    for r in out_rows:
        prev = best.get(r["domain"])
        if prev is None or rank_st.get(r["strength"], 9) < rank_st.get(prev["strength"], 9):
            best[r["domain"]] = r
    out_rows = list(best.values())

    out_rows.sort(key=lambda r: (
        0 if r["products"].startswith("Account Engagement") else 1,
        int(r["best_rank"]) if r["best_rank"].isdigit() else 10 ** 12,
        r["domain"]))

    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
        w.writeheader()
        w.writerows(out_rows)

    both = sum(1 for r in out_rows if r["clients"] == "2")
    sus = sum(1 for r in out_rows if r["strength"] == "sustained")
    one = sum(1 for r in out_rows if r["months_seen"] == "1")
    print("wrote {:,} domains -> {}".format(len(out_rows), a.out))
    print("  seen on both desktop and mobile  {:,}".format(both))
    print("  sustained ({}+ monthly crawls)   {:,}".format(SUSTAINED, sus))
    print("  seen in only one crawl           {:,}  (still 51x base - kept)".format(one))
    print("  dropped, only rejected signals   {:,}".format(rejected_only))
    if rejected_hits:
        print("\n  rejected signals seen (reason):")
        for n, c in sorted(rejected_hits.items(), key=lambda x: -x[1]):
            print("    {:<46} {:>7,}  {}".format(n, c, REJECTED[n]))
    if unknown:
        print("\n  unrecognised, neither counted nor rejected - review:")
        for n, c in sorted(unknown.items(), key=lambda x: -x[1])[:10]:
            print("    {:<46} {:>7,}".format(n, c))
    return 0


if __name__ == "__main__":
    sys.exit(main())
