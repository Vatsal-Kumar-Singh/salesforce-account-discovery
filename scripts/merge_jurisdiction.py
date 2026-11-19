#!/usr/bin/env python3
"""Fold jurisdiction-sweep verdicts into the geo file.

Only fills rows still UNKNOWN - never overrides a registry verdict. Wikidata
and GLEIF record a declared headquarters; the scrape infers one, so the
registry wins wherever both have an opinion.
"""
import argparse, csv

UNKNOWN = "UNKNOWN"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--geo", required=True)
    ap.add_argument("--sweep", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    sweep = {}
    for r in csv.DictReader(open(a.sweep, encoding="utf-8-sig")):
        d = (r.get("domain") or "").lower()
        if d and r.get("country"):
            sweep[d] = r

    rows = list(csv.DictReader(open(a.geo, encoding="utf-8-sig")))
    filled = 0
    for r in rows:
        if r.get("country") not in (UNKNOWN, ""):
            continue
        s = sweep.get((r.get("domain") or "").lower())
        if not s:
            continue
        r["country"] = s["country"]
        r["geo_confidence"] = s.get("geo_confidence", "")
        r["geo_evidence"] = s.get("geo_evidence", "")
        r["geo_stage"] = "jurisdiction-scrape"
        filled += 1

    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    t = {}
    for r in rows:
        t[r["country"]] = t.get(r["country"], 0) + 1
    print("  merged {:,} jurisdiction verdicts".format(filled))
    print("  wrote {:,} rows -> {}".format(len(rows), a.out))
    for k in ("US", "CA", "NOT_NA", "AMBIGUOUS_MULTI", UNKNOWN):
        if t.get(k):
            print("    {:<18}{:>7,}".format(k, t[k]))
    print("    {:<18}{:>7,}  <- US + Canada".format(
        "NORTH AMERICA", t.get("US", 0) + t.get("CA", 0)))


if __name__ == "__main__":
    main()
