#!/usr/bin/env python3
"""Attach cached slug -> domain resolutions to rows that have no domain.

Portal and case-study rows arrive as a bare slug ("shopify"), with no website.
Every downstream geography source is keyed on a domain, so until a slug is
resolved those rows cannot be located at all - they are not foreign, they are
invisible.

resolve_slugs.py does the resolving and is slow, because each candidate domain
has to be fetched and its page content checked against the slug. Its output is
cached as a JSON array of [slug, domain, method], so a rebuilt list can reuse
the work instead of re-running the crawl. This script is that reuse step.

Only fills an empty domain; never overwrites one that came from DNS detection.

Usage:
    python apply_resolved_domains.py --in confirmed.csv --cache _slugs_resolved.json --out out.csv
"""
import argparse, csv, json, re, sys


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--cache", required=True, action="append",
                    help="repeatable; later caches do not override earlier hits")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    lookup = {}
    for path in a.cache:
        try:
            entries = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError) as e:
            print("  skipped {}: {}".format(path, e), file=sys.stderr)
            continue
        n = 0
        for e in entries:
            if not isinstance(e, (list, tuple)) or len(e) < 2:
                continue
            slug, dom = e[0], (e[1] or "").strip().lower()
            if dom and norm(slug) not in lookup:
                lookup[norm(slug)] = dom
                n += 1
        print("  {}: {:,} usable resolutions".format(path, n))

    rows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig")))
    blank = filled = 0
    for r in rows:
        if (r.get("domain") or "").strip():
            continue
        blank += 1
        dom = lookup.get(norm(r.get("company")))
        if dom:
            r["domain"] = dom
            filled += 1

    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    print("  {:,} rows had no domain; filled {:,}, still blank {:,}".format(
        blank, filled, blank - filled))
    print("  wrote {:,} rows -> {}".format(len(rows), a.out))


if __name__ == "__main__":
    main()
