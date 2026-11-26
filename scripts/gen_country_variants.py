#!/usr/bin/env python3
"""gen_country_variants.py - build a targeted candidate universe of national
sites belonging to companies already confirmed as Salesforce customers.

WHY THIS IS NOT THE SAME AS GUESSING

Measured against the known-customer set, 45% of the domains we failed to find
are national variants of a company we DID find - ademe.es when we hold
ademe.fr, agibank.com when we hold agibank.com.br. The company was never the
problem; its other sites were.

The temptation is to mark those variants as customers by inference, because a
group usually runs one Salesforce org across its national sites. That is not
allowed here: every row in this project carries an artifact someone can quote,
and "its French sibling uses Salesforce" is not one.

So this script generates *candidates only*. They are then put through the same
DNS detector as every other domain, and a candidate earns a row only if it
publishes its own Salesforce Org ID or Pardot record. The company list is used
to aim the sweep, never to justify its results.

WHY IT SHOULD BEAT A RANKED SWEEP

The 10M ranked universe is exhausted and its last band returned 0.32%. This
universe is small and pre-qualified: every candidate belongs to a company
already known to run Salesforce, which is a far stronger prior than rank. If
the hit rate is not several times 0.32%, the idea is wrong and should be
dropped rather than scaled.

Short labels are skipped. A three-letter label like `afl` or `agis` collides
with unrelated companies across TLDs - the same collision that makes the
company join key match 3.1% of random domains - and a collision here would
manufacture a false customer rather than merely a duplicate row.

Usage:
    python gen_country_variants.py --confirmed data/confirmed_salesforce_companies.csv \\
        --exclude data/detected_accounts_partial.csv --out candidates.txt --sample 3000
"""
import argparse
import csv
import random
import sys

# Business-relevant suffixes. Deliberately includes the generics: a company
# found at acme.de may well also run acme.com, and that is the single most
# valuable variant to hold for targeting.
SUFFIXES = [
    "com", "net", "org", "co.uk", "de", "fr", "es", "it", "nl", "be",
    "se", "no", "dk", "fi", "pl", "ch", "at", "ie", "pt", "cz",
    "ca", "com.au", "co.nz", "jp", "co.jp", "in", "co.in", "com.br",
    "com.mx", "com.ar", "co.za", "ae", "sg", "com.sg", "hk", "co.kr",
    "com.tr", "co.il",
]

MIN_LABEL = 5


def label_of(domain):
    d = (domain or "").strip().lower().rstrip(".")
    return d.split(".")[0] if d else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirmed", required=True)
    ap.add_argument("--exclude", action="append", default=[],
                    help="CSV(s) with a `domain` column to treat as already known")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sample", type=int, default=0,
                    help="sample N companies instead of all; 0 = all")
    ap.add_argument("--seed", type=int, default=20261126)
    a = ap.parse_args()

    known = set()
    labels = {}
    with open(a.confirmed, encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.DictReader(fh):
            d = (r.get("domain") or "").strip().lower()
            if not d or "." not in d:
                continue
            known.add(d)
            lab = label_of(d)
            if len(lab) >= MIN_LABEL and lab.isalnum():
                labels.setdefault(lab, d)

    for p in a.exclude:
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                for r in csv.DictReader(fh):
                    d = (r.get("domain") or "").strip().lower()
                    if d:
                        known.add(d)
        except OSError:
            print("could not read {}".format(p), file=sys.stderr)

    keys = sorted(labels)
    skipped = len(set(label_of(d) for d in known if d)) - len(keys)
    if a.sample and a.sample < len(keys):
        random.seed(a.seed)
        keys = random.sample(keys, a.sample)

    out, dup = [], 0
    for lab in keys:
        for suf in SUFFIXES:
            cand = "{}.{}".format(lab, suf)
            if cand in known:
                dup += 1
                continue
            out.append(cand)

    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        for c in out:
            fh.write(c + "\n")

    print("companies usable        {:,}  (labels of {}+ chars)".format(len(labels), MIN_LABEL))
    print("  skipped as too short  ~{:,}".format(max(skipped, 0)))
    print("companies in this run   {:,}".format(len(keys)))
    print("candidates written      {:,} -> {}".format(len(out), a.out))
    print("  already known, cut    {:,}".format(dup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
