#!/usr/bin/env python3
"""Turn the confirmed-companies CSV into a working spreadsheet.

Two sheets: a short Methodology sheet so the numbers can be defended without
re-reading the repo, and the filterable company list itself.
"""
import argparse, csv, re
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

NAVY = "1F3864"; GREY = "F2F2F2"; WHITE = "FFFFFF"
TIER_FILL = {
    "Org ID published":              "C6E0B4",   # strongest
    "Pardot verification published": "D9E8C8",
    "Salesforce-hosted portal":      "FFF2CC",
    "Named by Salesforce":           "FCE4D6",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    rows = list(csv.DictReader(open(a.csv, encoding="utf-8-sig")))
    wb = Workbook()

    # ---------------------------------------------------------- methodology
    s = wb.active
    s.title = "Methodology"
    s.sheet_view.showGridLines = False
    by = {}
    for r in rows:
        by[r["confidence"]] = by.get(r["confidence"], 0) + 1
    multi = sum(1 for r in rows if int(r["independent_sources"]) > 1)
    orgid = sum(1 for r in rows if r["org_count"] and int(r["org_count"]) > 0)

    block = [
        ("Confirmed Salesforce Customers", "title", ""),
        ("", "", ""),
        ("Companies in this list", "kv", "{:,}".format(len(rows))),
        ("", "", ""),
        ("HOW EACH COMPANY WAS CONFIRMED", "hdr", ""),
        ("Published its own Salesforce Org ID in public DNS", "kv",
         "{:,}".format(by.get("Org ID published", 0))),
        ("Published a Pardot verification record in public DNS", "kv",
         "{:,}".format(by.get("Pardot verification published", 0))),
        ("Runs a support/community portal on Salesforce infrastructure", "kv",
         "{:,}".format(by.get("Salesforce-hosted portal", 0))),
        ("Named by Salesforce in its own published customer stories", "kv",
         "{:,}".format(by.get("Named by Salesforce", 0))),
        ("", "", ""),
        ("Corroborated by 2 or more independent sources", "kv", "{:,}".format(multi)),
        ("Carry a quotable Salesforce Org ID", "kv", "{:,}".format(orgid)),
        ("", "", ""),
        ("WHAT WAS DELIBERATELY EXCLUDED", "hdr", ""),
        ("7,918 companies matched only on email-sending (SPF) records. That signal "
         "fires on 1.6% of random websites, so it is too loose to call a company a "
         "customer. Those rows are leads, not claims, and are not in this file.",
         "note", ""),
        ("", "", ""),
        ("LIMITS WORTH STATING BEFORE YOU USE THIS", "hdr", ""),
        ("This proves a company HAS Salesforce, not that it is live today. A DNS "
         "record left behind after a migration still reads as a hit, and a case "
         "study from 2019 says nothing about 2026. There is no churn signal here.",
         "note", ""),
        ("Confidence is not uniform. The DNS rows are self-declared by the company "
         "and hardest to argue with. Portals are solid but a few will be agencies "
         "or decommissioned sites. Case studies are vendor-confirmed but the "
         "stalest of the three.", "note", ""),
        ("Coverage is partial: the underlying sweep covered 360,000 of a planned "
         "10,000,000 domains (3.6%), prioritising the most prominent sites first.",
         "note", ""),
        ("", "", ""),
        ("USING IT", "hdr", ""),
        ("The evidence column holds the artifact for each row - an Org ID, a live "
         "portal URL, or a case-study link. Quoting it is what separates this from "
         "a bought list.", "note", ""),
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
            s.row_dimensions[r].height = 46
        r += 1
    s.column_dimensions["A"].width = 86
    s.column_dimensions["B"].width = 14

    # ------------------------------------------------------------ companies
    d = wb.create_sheet("Companies")
    headers = ["Company", "Domain", "Confidence", "Sources", "Salesforce Org IDs",
               "Org Count", "How We Know", "Evidence"]
    d.append(headers)
    for c in d[1]:
        c.font = Font(bold=True, color=WHITE, size=11)
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(vertical="center", horizontal="left")
    d.row_dimensions[1].height = 24

    for r in rows:
        d.append([r["company"], r["domain"], r["confidence"],
                  int(r["independent_sources"]),
                  r["salesforce_org_ids"][:600],
                  int(r["org_count"] or 0), r["how_we_know"], r["evidence"][:600]])

    thin = Side(style="thin", color="DDDDDD")
    for i, r in enumerate(rows, start=2):
        fill = TIER_FILL.get(r["confidence"])
        if fill:
            d.cell(row=i, column=3).fill = PatternFill("solid", fgColor=fill)
        for col in (4, 6):
            d.cell(row=i, column=col).alignment = Alignment(horizontal="center")
        for col in range(1, 9):
            d.cell(row=i, column=col).border = Border(bottom=thin)

    widths = [26, 30, 30, 9, 40, 10, 44, 70]
    for i, w in enumerate(widths, start=1):
        d.column_dimensions[get_column_letter(i)].width = w

    last = len(rows) + 1
    t = Table(displayName="ConfirmedCustomers", ref="A1:H{}".format(last))
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
    d.add_table(t)
    d.freeze_panes = "A2"
    d.auto_filter.ref = "A1:H{}".format(last)

    wb.save(a.out)
    print("wrote {:,} companies -> {}".format(len(rows), a.out))


if __name__ == "__main__":
    main()
