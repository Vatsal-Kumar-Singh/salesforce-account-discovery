#!/usr/bin/env python3
"""ha_corroborate.py - decide, per product, whether an HTTP Archive detection
is evidence or noise. Measured, not asserted.

THE TEST

We already hold a ~100%-precision ground truth: 37k domains that publish a
Salesforce Org ID or a Pardot verification record in their own DNS. And we
know exactly which domains we asked - the 10M swept universe. That lets us
ask the only question that matters:

    Of the domains HTTP Archive flags AND we independently DNS-checked,
    what share did DNS confirm?

The comparison point is not 100%. DNS recall was measured at 45-65% against
known customers, because plenty of real Salesforce shops publish nothing in
DNS. So a product whose detections are confirmed at roughly that rate is
telling the truth. A product confirmed far below the base rate of the swept
universe is firing on something other than Salesforce customers.

The base rate is the control: the share of ALL swept domains with DNS
evidence, i.e. what a random guess would score. A signal must beat it by a
wide margin to be worth anything - this is the same test that cut the SPF
tier, which matched 1.6% of a random control.

Usage:
    python ha_corroborate.py --ha data/_ha_raw.csv \\
        --detections data/detected_accounts_partial.csv \\
        --universe <path to universe_10m.txt>
"""
import argparse
import csv
import os
import re
import sys


def reg_domain(host):
    """Crude registrable-domain reduction, good enough for set membership.
    Handles the common two-label public suffixes we actually hit."""
    host = (host or "").strip().lower().rstrip(".")
    if not host:
        return ""
    parts = host.split(".")
    if len(parts) < 2:
        return host
    two = {"co", "com", "net", "org", "gov", "edu", "ac", "or", "ne", "go"}
    if len(parts) >= 3 and parts[-2] in two and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ha", required=True)
    ap.add_argument("--detections", required=True)
    ap.add_argument("--universe", required=True)
    a = ap.parse_args()

    # 1. ground truth: domains whose own DNS declares a Salesforce org
    tier_a, any_tier = set(), set()
    with open(a.detections, encoding="utf-8", errors="replace") as fh:
        for r in csv.DictReader(fh):
            d = reg_domain(r.get("domain"))
            if not d:
                continue
            any_tier.add(d)
            if r.get("tier") == "A":
                tier_a.add(d)

    # 2. the domains we actually asked - anything outside this was never
    #    checked, so its absence from the ground truth means nothing
    universe = set()
    with open(a.universe, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            d = reg_domain(line)
            if d:
                universe.add(d)

    base = 100.0 * len(tier_a & universe) / max(len(universe), 1)
    print("ground truth   {:,} domains with self-declared DNS evidence".format(len(tier_a)))
    print("swept universe {:,} domains we actually queried".format(len(universe)))
    print("BASE RATE      {:.2f}%  <- what a random domain scores\n".format(base))

    # 3. per product, restricted to domains inside the swept universe
    per = {}
    overlap_total = 0
    with open(a.ha, encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.DictReader(fh):
            d = reg_domain(r.get("domain"))
            if not d or d not in universe:
                continue
            overlap_total += 1
            for t in re.split(r"[|,]", r.get("technologies") or ""):
                t = t.strip()
                if not t:
                    continue
                s = per.setdefault(t, {"n": 0, "hit": 0})
                s["n"] += 1
                if d in tier_a:
                    s["hit"] += 1

    print("{:,} HTTP Archive domains fall inside the swept universe\n".format(overlap_total))
    print("{:<48} {:>8} {:>8} {:>8}".format("product", "checked", "DNS-conf", "rate"))
    print("-" * 76)
    for t, s in sorted(per.items(), key=lambda x: -x[1]["n"]):
        rate = 100.0 * s["hit"] / max(s["n"], 1)
        flag = ""
        if rate < base * 2:
            flag = "  <-- at or near chance, do not trust"
        elif rate < 15:
            flag = "  <-- weak"
        print("{:<48} {:>8,} {:>8,} {:>7.1f}%{}".format(t, s["n"], s["hit"], rate, flag))

    # 4. what this source would actually add
    ha_all = set()
    with open(a.ha, encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.DictReader(fh):
            d = reg_domain(r.get("domain"))
            if d:
                ha_all.add(d)
    print("\nHTTP Archive domains            {:,}".format(len(ha_all)))
    print("  already in our detections     {:,}".format(len(ha_all & any_tier)))
    print("  NEW, never seen by the sweep  {:,}".format(len(ha_all - any_tier)))
    print("  of those, outside the 10M universe entirely {:,}".format(
        len(ha_all - any_tier - universe)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
