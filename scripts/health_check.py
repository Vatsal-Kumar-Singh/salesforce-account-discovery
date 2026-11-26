#!/usr/bin/env python3
"""health_check.py - is the confirmed list counting entities, or counting rows?

A list whose headline number is quoted to a prospect has to survive the
question "are these 115,257 different companies?". There are four distinct
ways the answer can be no, and they pull in opposite directions, so a single
"duplicates" count would hide more than it shows:

  OVER-MERGE    two different companies collapsed into one row because they
                share a domain label. `apple.com` and `apple.co.nz` need not
                be the same firm. Measured: the label matches a random domain
                3.1% of the time, so this is not hypothetical. Over-merge
                UNDERSTATES the count and, worse, attaches one company's
                evidence to another's name.

  UNDER-MERGE   one company counted twice because its two national sites were
                never recognised as the same entity. The Salesforce Org ID is
                the arbiter here: it is globally unique to a single Salesforce
                org, so two rows sharing one are the same org by definition,
                whatever their names look like.

  LOST DOMAINS  the builder keeps the FIRST domain it sees per key and drops
                the rest. The row survives; the extra domains do not. For a
                list used to target advertising that is a real loss, because
                campaigns target domains, not abstract companies.

  HOLLOW ROWS   rows with no domain at all, or a domain that cannot be used.

This script measures all four and prints what it would take to fix each. It
changes nothing.

Usage:
    python health_check.py --confirmed data/confirmed_salesforce_companies.csv \\
        --detections data/detected_accounts_partial.csv \\
        --ha data/ha_salesforce_origins.csv
"""
import argparse
import csv
import re
import sys
from collections import Counter, defaultdict

TWO_LEVEL = {"co", "com", "net", "org", "gov", "edu", "ac", "or", "ne", "go"}


def reg_domain(host):
    h = (host or "").strip().lower().rstrip(".")
    if not h:
        return ""
    p = h.split(".")
    if len(p) < 2:
        return h
    if len(p) >= 3 and p[-2] in TWO_LEVEL and len(p[-1]) == 2:
        return ".".join(p[-3:])
    return ".".join(p[-2:])


def label(domain):
    return re.sub(r"[^a-z0-9]", "", (domain or "").split(".")[0].lower())


def section(title):
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirmed", required=True)
    ap.add_argument("--detections")
    ap.add_argument("--ha")
    a = ap.parse_args()

    rows = list(csv.DictReader(open(a.confirmed, encoding="utf-8-sig",
                                    errors="replace")))

    # ---------------------------------------------------------------- shape
    section("1. SHAPE")
    doms = [(r.get("domain") or "").strip().lower() for r in rows]
    blank = sum(1 for d in doms if not d)
    nonblank = [d for d in doms if d]
    print("rows                         {:>9,}".format(len(rows)))
    print("rows with a usable domain    {:>9,}".format(len(nonblank)))
    print("rows with NO domain          {:>9,}   ({:.1f}%)".format(
        blank, 100.0 * blank / max(len(rows), 1)))
    print("distinct domains as stored   {:>9,}".format(len(set(nonblank))))
    dupdom = len(nonblank) - len(set(nonblank))
    print("rows sharing an exact domain {:>9,}   <- true duplicates".format(dupdom))
    if dupdom:
        c = Counter(nonblank)
        print("   worst offenders:")
        for d, n in c.most_common(5):
            if n > 1:
                print("     {:<40} {:>4} rows".format(d, n))

    # --------------------------------------------------- under-merge by org
    section("2. UNDER-MERGE - rows that are provably the same Salesforce org")
    by_org = defaultdict(set)
    for i, r in enumerate(rows):
        for oid in (r.get("salesforce_org_ids") or "").split(","):
            oid = oid.strip()
            if len(oid) in (15, 18) and oid.startswith("00D"):
                by_org[oid].add(i)
    shared = {o: s for o, s in by_org.items() if len(s) > 1}
    extra = sum(len(s) - 1 for s in shared.values())
    print("distinct Org IDs held        {:>9,}".format(len(by_org)))
    print("Org IDs on more than one row {:>9,}".format(len(shared)))
    print("surplus rows they imply      {:>9,}   <- same org, counted twice".format(extra))
    if shared:
        print("\n   examples (same Org ID, different rows):")
        for o, s in list(sorted(shared.items(), key=lambda x: -len(x[1])))[:6]:
            names = [rows[i].get("company") or "?" for i in sorted(s)][:4]
            print("     {}  {}".format(o, ", ".join(names)))

    # ------------------------------------------------------ over-merge risk
    section("3. OVER-MERGE - one row built from several different domains")
    src_by_label = defaultdict(set)
    for path in (a.detections, a.ha):
        if not path:
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for r in csv.DictReader(fh):
                    d = reg_domain(r.get("domain"))
                    if d and label(d):
                        src_by_label[label(d)].add(d)
        except OSError:
            print("   (could not read {})".format(path), file=sys.stderr)

    held = {label(d) for d in nonblank}
    multi = {k: v for k, v in src_by_label.items() if k in held and len(v) > 1}
    lost = sum(len(v) - 1 for v in multi.values())
    print("labels in the list            {:>9,}".format(len(held)))
    print("labels whose sources carried")
    print("  more than one domain        {:>9,}   ({:.1f}% of rows)".format(
        len(multi), 100.0 * len(multi) / max(len(held), 1)))
    print("domains dropped by the merge  {:>9,}   <- LOST, not deduplicated".format(lost))
    if multi:
        print("\n   examples - each is ONE row in the list:")
        for k, v in list(sorted(multi.items(), key=lambda x: -len(x[1])))[:8]:
            print("     {:<14} {}".format(k, ", ".join(sorted(v)[:6])))

    # ------------------------------------------------------------- evidence
    section("4. EVIDENCE MIX")
    conf = Counter(r.get("confidence") for r in rows)
    multi_src = sum(1 for r in rows
                    if (r.get("independent_sources") or "0").isdigit()
                    and int(r["independent_sources"]) > 1)
    for k, n in conf.most_common():
        print("  {:<46}{:>9,}".format(k or "(blank)", n))
    print("  {:<46}{:>9,}".format("corroborated by 2+ sources", multi_src))

    # --------------------------------------------------------------- verdict
    section("5. WHAT THE HEADLINE NUMBER REALLY IS")
    print("stated                        {:>9,}".format(len(rows)))
    print("  less same-org duplicates    {:>9,}".format(-extra))
    print("  less rows with no domain    {:>9,}".format(-blank))
    print("                              {:>9,}  defensible as distinct,".format(
        len(rows) - extra - blank))
    print("                                        domain-backed entities")
    print("\nSeparately, {:,} real domains were dropped by the merge and are".format(lost))
    print("recoverable - they are in the source files, just not in this list.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
