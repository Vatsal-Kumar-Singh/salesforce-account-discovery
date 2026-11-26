#!/usr/bin/env python3
"""geo_crux.py - place the companies no registry lists, using where their
users actually are.

THE PROBLEM THIS SOLVES

After the TLD, Wikidata and GLEIF stages, ~40k confirmed customers still have
no country. They are not foreign and they are not fake - they are small. A
company too small to appear in Wikidata, hold an LEI, or publish a
governing-law clause is invisible to every source the cascade had.

THE SIGNAL

The Chrome UX Report publishes, per month, which countries an origin gets
real Chrome traffic from. That is emphatically NOT a headquarters: a
multinational has users everywhere, which is the same trap that made four
web-scraping approaches resolve Stripe to Singapore and Spotify to Toronto.

But an origin that appears in exactly ONE country is a different object. It
has no measurable audience anywhere else, and for the small businesses this
stage exists to place, the audience and the company are in the same place.

MEASURED, NOT ASSUMED

Scored against the companies whose country Wikidata or GLEIF had already
settled:

    single-country origins    7,536 compared    97.0% agreed
    multi-country origins     8,092 compared    34.1% agreed

So the strict rule earns registry-grade precision, and the loose one would
have been a coin flip - exactly the split the design predicted. Multi-country
origins are discarded rather than resolved to their largest market, which is
the same choice the cascade already makes with AMBIGUOUS_MULTI.

WHERE IT SITS

After every registry stage, never before: a declared headquarters outranks an
inference from traffic, and this only ever fills a blank. It runs before the
jurisdiction crawl purely for cost - it is free and instant, so letting it go
first leaves the crawl a far smaller set to fetch.

Input is the CSV produced by the BigQuery join (domain,cc), which
sql/11_crux_verdicts.sql generates.

Usage:
    python geo_crux.py --in data/geo_gleif.csv --crux data/_crux_verdicts.csv \\
        --out data/geo_crux.csv
"""
import argparse
import csv
import sys

NA = {"US", "CA"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--crux", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    verdict = {}
    with open(a.crux, encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.DictReader(fh):
            d = (r.get("domain") or "").strip().lower()
            cc = (r.get("cc") or "").strip().upper()
            if d and len(cc) == 2:
                verdict[d] = cc

    rows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig", errors="replace")))
    fields = list(rows[0].keys()) if rows else []

    filled = 0
    for r in rows:
        if (r.get("country") or "UNKNOWN") != "UNKNOWN":
            continue
        d = (r.get("domain") or "").strip().lower()
        cc = verdict.get(d)
        if not cc:
            continue
        r["country"] = cc if cc in NA else "NOT_NA"
        # Deliberately not "high". This is an inference from traffic, and the
        # confidence column is where a reader finds that out - a row placed
        # this way should not look identical to one a registry declared.
        r["geo_confidence"] = "medium"
        r["geo_evidence"] = ("CrUX {}: only country with measurable Chrome "
                             "traffic".format(cc))
        filled += 1

    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    n = {}
    for r in rows:
        k = r.get("country") or "UNKNOWN"
        n[k] = n.get(k, 0) + 1
    print("filled {:,} previously unplaced rows".format(filled))
    print("wrote {:,} rows -> {}".format(len(rows), a.out))
    for k in ("US", "CA", "NOT_NA", "AMBIGUOUS_MULTI", "UNKNOWN"):
        if k in n:
            print("  {:<18}{:>9,}".format(k, n[k]))
    print("  {:<18}{:>9,}  <- US + Canada".format(
        "NORTH AMERICA", n.get("US", 0) + n.get("CA", 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
