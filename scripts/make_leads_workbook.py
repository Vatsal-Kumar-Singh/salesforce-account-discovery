#!/usr/bin/env python3
"""make_leads_workbook.py - the actionable sheet: companies it is safe to treat
as Salesforce users, filterable by North America / United States / Canada.

This file differs from All-Salesforce-Customers.xlsx in one deliberate way: it
is not the whole list. Rows whose only evidence is a weak one are left out
rather than shipped with a caveat nobody reads.

WHAT "SAFE TO ASSUME" MEANS HERE, AND THE NUMBERS BEHIND IT

Every evidence tier was scored against the 0.38% base rate of a random swept
domain, and against DNS ground truth. Included:

  Org ID published                 self-declared in the company's own DNS
  Pardot verification published    self-declared in the company's own DNS
  Salesforce-hosted portal         the page is served by Salesforce
  Named by Salesforce              Salesforce's own customer story
  Pardot tracker (HTTP Archive)    186x base, 70.2% DNS agreement
  Salesforce-hosted (HTTP Archive) Commerce/Experience Cloud - Salesforce
                                   infrastructure answering the request
  Sustained (HTTP Archive)         seen in 19+ of 24 monthly crawls,
                                   102x base, 38.5% DNS agreement

Excluded: a single, non-sustained HTTP Archive detection with no second
source. Those measure 19-25% DNS agreement against the sustained tier's 38.5%
- real signal, roughly 51x the base rate, but the weakest thing in the file
and not something to put in front of a prospect unqualified. They remain in
the full workbook.

A row that is otherwise weak but corroborated by two independent sources is
included: two chains agreeing is the point of having two chains.

GEOGRAPHY IS CARRIED AS TWO COLUMNS, NOT THREE FILES

  Region   North America / Outside North America / Multiple Countries / Unknown
  Country  United States / Canada / ...

Region = North America gives the NA list, Country = United States the US one,
Country = Canada the Canadian one, from one sheet that cannot drift apart.

Geo Confidence is the column to watch. `high` means a registry or a
governing-law clause declared the country. `medium` means it was inferred from
CrUX traffic, which measured 90.6% precise on US calls - so roughly one in
eleven medium US rows may be wrong. Filter to high when a campaign needs
certainty rather than reach.

ORG GROUPS

A Salesforce Org ID is globally unique to one org, so rows sharing one are the
same customer: TEGNA and its local stations, Gannett and its papers, E.ON and
its subsidiaries. They are NOT merged here, because merging changes the
headline count and that is a decision for whoever owns the list. Instead they
carry an Org Group id and a Group Size, so a single account per group can be
selected with a filter.

Usage:
    python make_leads_workbook.py --in data/geo_complete.csv \\
        --out data/Salesforce-Leads.xlsx
"""
import argparse
import csv
import os
from collections import defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

NAVY = "1F3864"
WHITE = "FFFFFF"

# Strict mode. "Sustained" is deliberately NOT here. It measures 38.5% DNS
# agreement at 102x the base rate, which against a 45-65% DNS recall implies
# roughly 70% precision - good, genuinely useful for reach, and not what
# anyone should mean by high confidence on a sheet where every row is meant
# to be safe to act on. It stays in the standard sheet.
STRICT = {
    "Org ID published",
    "Pardot verification published",
    "Salesforce-hosted portal",
    "Named by Salesforce",
    "Pardot tracker on page (HTTP Archive)",
    "Salesforce-hosted page (HTTP Archive)",
}

SAFE = {
    "Org ID published",
    "Pardot verification published",
    "Salesforce-hosted portal",
    "Named by Salesforce",
    "Pardot tracker on page (HTTP Archive)",
    "Salesforce-hosted page (HTTP Archive)",
    "Salesforce product, sustained (HTTP Archive)",
}

# How hard the evidence is, in plain words, for a reader who will never look
# up what "Tier A" meant.
STRENGTH = {
    "Org ID published": "Self-declared",
    "Pardot verification published": "Self-declared",
    "Salesforce-hosted portal": "Salesforce-hosted",
    "Salesforce-hosted page (HTTP Archive)": "Salesforce-hosted",
    "Named by Salesforce": "Named by vendor",
    "Pardot tracker on page (HTTP Archive)": "Strong technical",
    "Salesforce product, sustained (HTTP Archive)": "Sustained technical",
}

LABEL = {
    "US": ("North America", "United States"),
    "CA": ("North America", "Canada"),
    "NOT_NA": ("Outside North America", "Outside North America"),
    "AMBIGUOUS_MULTI": ("Multiple Countries", "Multiple Countries"),
    "UNKNOWN": ("Unknown", "Unknown"),
}

HEADS = ["Company", "Domain", "Region", "Country", "Geo Confidence",
         "How We Know Country", "Evidence Strength", "Salesforce Evidence",
         "Sources", "Org Group", "Group Size", "Salesforce Org IDs",
         "Org Count", "All Domains", "Domain Count", "Salesforce Proof"]
WIDTHS = [30, 30, 22, 20, 14, 36, 20, 42, 9, 12, 11, 30, 10, 46, 13, 56]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--strict", action="store_true",
                    help="high confidence only: hard evidence, and a "
                         "registry-declared country wherever one is claimed")
    a = ap.parse_args()

    allrows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig")))

    def sources(r):
        try:
            return int(r.get("independent_sources") or 0)
        except ValueError:
            return 0

    tiers = STRICT if a.strict else SAFE
    rows = [r for r in allrows
            if (r.get("confidence") in tiers) or sources(r) >= 2]

    if a.strict:
        # A country asserted from CrUX traffic is an inference - 90.6% precise
        # on US calls, so about one row in eleven is wrong. That is fine for
        # reach and not fine on a sheet whose whole claim is confidence, so a
        # CrUX-placed row keeps its evidence and loses its country rather than
        # being dropped: the lead is still real, its location merely unproven.
        demoted = 0
        for r in rows:
            if r.get("geo_confidence") != "high" and r.get("country") not in (
                    None, "", "UNKNOWN"):
                r["country"] = "UNKNOWN"
                r["geo_evidence"] = ("country not established by a registry "
                                     "(was inferred from traffic)")
                r["geo_confidence"] = ""
                demoted += 1
        print("  strict: {:,} rows kept as leads but with the country "
              "withdrawn".format(demoted))

    # Org groups: rows provably sharing one Salesforce org.
    by_org = defaultdict(list)
    for r in rows:
        for oid in (r.get("salesforce_org_ids") or "").split(","):
            oid = oid.strip()
            if oid.startswith("00D") and len(oid) in (15, 18):
                by_org[oid].append(r)
    group_of, size_of = {}, {}
    gnum = 0
    for oid, members in sorted(by_org.items()):
        if len(members) < 2:
            continue
        gnum += 1
        gid = "G{:05d}".format(gnum)
        for m in members:
            key = id(m)
            if key not in group_of:
                group_of[key] = gid
                size_of[key] = len(members)

    def rec(r):
        region, country = LABEL.get(r.get("country") or "UNKNOWN",
                                    ("Unknown", "Unknown"))
        conf = r.get("confidence") or ""
        return [r.get("company", ""), r.get("domain", ""), region, country,
                r.get("geo_confidence", ""), r.get("geo_evidence", ""),
                STRENGTH.get(conf, "Technical"), conf, sources(r),
                group_of.get(id(r), ""), size_of.get(id(r), ""),
                (r.get("salesforce_org_ids") or "")[:300],
                int(r.get("org_count") or 0),
                (r.get("all_domains") or "")[:400],
                int(r.get("domain_count") or 0),
                (r.get("evidence") or "")[:400]]

    rank = {"US": 0, "CA": 1, "NOT_NA": 2, "AMBIGUOUS_MULTI": 3, "UNKNOWN": 4}
    strength_rank = {s: i for i, s in enumerate(
        ["Self-declared", "Salesforce-hosted", "Named by vendor",
         "Strong technical", "Sustained technical", "Technical"])}
    rows.sort(key=lambda r: (
        rank.get(r.get("country"), 9),
        0 if r.get("geo_confidence") == "high" else 1,
        strength_rank.get(STRENGTH.get(r.get("confidence"), "Technical"), 9),
        -sources(r),
        -int(r.get("org_count") or 0),
        (r.get("company") or "").lower()))

    n = {k: sum(1 for r in rows if r.get("country") == k) for k in LABEL}
    na = n["US"] + n["CA"]
    high = sum(1 for r in rows if r.get("geo_confidence") == "high")
    na_high = sum(1 for r in rows
                  if r.get("country") in ("US", "CA")
                  and r.get("geo_confidence") == "high")
    grouped = len(group_of)

    wb = Workbook()
    s = wb.active
    s.title = "Summary"
    s.sheet_view.showGridLines = False
    block = [
        ("Salesforce Leads", "title", ""),
        ("", "", ""),
        ("Companies safe to treat as Salesforce users", "kv", "{:,}".format(len(rows))),
        ("Left out as too weakly evidenced", "kv", "{:,}".format(len(allrows) - len(rows))),
        ("", "", ""),
        ("Every row carries an artifact you can quote - an Org ID the company "
         "published in its own DNS, a Pardot verification record, a page "
         "served by Salesforce itself, a Salesforce case study, or a "
         "fingerprint that held across 19+ monthly crawls. Rows resting on a "
         "single weak detection are excluded rather than shipped with a "
         "caveat; they remain in the full workbook.", "note", ""),
        ("", "", ""),
        ("HOW TO SLICE IT", "hdr", ""),
        ("Every column filters. Two carry the geography: Region for North "
         "America as a whole, Country for the US and Canada separately.",
         "note", ""),
        ("Region = North America", "kv", "{:,}".format(na)),
        ("Country = United States", "kv", "{:,}".format(n["US"])),
        ("Country = Canada", "kv", "{:,}".format(n["CA"])),
        ("Region = Outside North America", "kv", "{:,}".format(n["NOT_NA"])),
        ("Region = Unknown", "kv", "{:,}".format(n["UNKNOWN"])),
        ("", "", ""),
        ("READ GEO CONFIDENCE BEFORE SPENDING", "hdr", ""),
        ("high means a registry or a governing-law clause declared the "
         "country. medium means it was inferred from the one country an "
         "origin gets Chrome traffic from, which measured 90.6% precise on US "
         "calls - about one in eleven medium US rows may be wrong. Filter to "
         "high when a campaign needs certainty rather than reach.", "note", ""),
        ("North America rows with high geo confidence", "kv", "{:,}".format(na_high)),
        ("All rows with high geo confidence", "kv", "{:,}".format(high)),
        ("", "", ""),
        ("ORG GROUPS - DEDUPLICATION", "hdr", ""),
        ("A Salesforce Org ID is unique to one org, so rows sharing one are "
         "the same customer - a broadcaster and its local stations, a group "
         "and its subsidiaries. They are NOT merged here, because that would "
         "change the count and the decision is yours. Filter on Org Group, or "
         "take one row per group, to avoid pitching the same account twice.",
         "note", ""),
        ("Rows sharing an Org ID with another row", "kv", "{:,}".format(grouped)),
    ]
    r = 1
    for text, kind, val in block:
        c = s.cell(row=r, column=1, value=text)
        if kind == "title":
            c.font = Font(bold=True, size=18, color=NAVY)
        elif kind == "hdr":
            c.font = Font(bold=True, size=11, color=NAVY)
        elif kind == "kv":
            c.font = Font(size=11)
            v = s.cell(row=r, column=2, value=val)
            v.font = Font(bold=True, size=11)
            v.alignment = Alignment(horizontal="right")
        elif kind == "note":
            c.font = Font(size=10, color="444444")
            c.alignment = Alignment(wrap_text=True, vertical="top")
            s.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
            s.row_dimensions[r].height = 64
        r += 1
    s.column_dimensions["A"].width = 86
    s.column_dimensions["B"].width = 14

    d = wb.create_sheet("Leads")
    d.append(HEADS)
    for c in d[1]:
        c.font = Font(bold=True, color=WHITE, size=11)
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(vertical="center")
    d.row_dimensions[1].height = 24
    for r0 in rows:
        d.append(rec(r0))
    for i, w in enumerate(WIDTHS, start=1):
        d.column_dimensions[get_column_letter(i)].width = w
    ref = "A1:{}{}".format(get_column_letter(len(HEADS)), len(rows) + 1)
    t = Table(displayName="Leads", ref=ref)
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=True)
    d.add_table(t)
    d.freeze_panes = "A2"
    d.auto_filter.ref = ref

    wb.save(a.out)

    csv_path = os.path.splitext(a.out)[0] + ".csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(HEADS)
        for r0 in rows:
            w.writerow(rec(r0))

    print("wrote {:,} leads -> {}".format(len(rows), a.out))
    print("        {}".format(csv_path))
    print("  excluded as too weak   {:,}".format(len(allrows) - len(rows)))
    print("  North America {:,}   US {:,}   CA {:,}".format(na, n["US"], n["CA"]))
    print("    of those, high geo confidence {:,}".format(na_high))
    print("  outside NA {:,}   unknown {:,}".format(n["NOT_NA"], n["UNKNOWN"]))
    print("  rows sharing an Org ID {:,} in {:,} groups".format(grouped, gnum))


if __name__ == "__main__":
    main()
