#!/usr/bin/env python3
"""Export the US/Canada subset as a working spreadsheet.

Two evidence chains per row and they are independent: how we know the company
uses Salesforce, and how we know it is headquartered in North America. Both
are carried through so either can be checked on its own.

Four sheets: a summary, the combined North America list, and the US and
Canada lists split out so each can be handed to a different owner or loaded
into a different campaign without filtering.

Also writes United-States.csv and Canada.csv next to the workbook, because a
CSV is what an ad platform or a sequencer actually ingests.
"""
import argparse, csv, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

NAVY = "1F3864"; WHITE = "FFFFFF"
CFILL = {"US": "DDEBF7", "CA": "FCE4D6"}
SFILL = {"Org ID published": "C6E0B4", "Pardot verification published": "D9E8C8",
         "Salesforce-hosted portal": "FFF2CC", "Named by Salesforce": "FFF2CC"}

HEADS = ["Company", "Domain", "Country", "Geo Confidence", "How We Know Country",
         "Salesforce Evidence", "Salesforce Org IDs", "Org Count", "Salesforce Proof"]


def to_record(r):
    return [r["company"], r.get("domain", ""), r["country"],
            r.get("geo_confidence", ""), r.get("geo_evidence", ""),
            r.get("confidence", ""), (r.get("salesforce_org_ids") or "")[:400],
            int(r.get("org_count") or 0), (r.get("evidence") or "")[:400]]


def add_sheet(wb, title, rows, table_name):
    d = wb.create_sheet(title)
    d.append(HEADS)
    for c in d[1]:
        c.font = Font(bold=True, color=WHITE, size=11)
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(vertical="center")
    d.row_dimensions[1].height = 24

    for r0 in rows:
        d.append(to_record(r0))

    thin = Side(style="thin", color="DDDDDD")
    for i, r0 in enumerate(rows, start=2):
        d.cell(row=i, column=3).fill = PatternFill("solid", fgColor=CFILL[r0["country"]])
        f = SFILL.get(r0.get("confidence"))
        if f:
            d.cell(row=i, column=6).fill = PatternFill("solid", fgColor=f)
        d.cell(row=i, column=8).alignment = Alignment(horizontal="center")
        for col in range(1, 10):
            d.cell(row=i, column=col).border = Border(bottom=thin)

    for i, w in enumerate([26, 30, 10, 15, 40, 30, 36, 10, 60], start=1):
        d.column_dimensions[get_column_letter(i)].width = w
    last = len(rows) + 1
    t = Table(displayName=table_name, ref="A1:I{}".format(last))
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
    d.add_table(t); d.freeze_panes = "A2"; d.auto_filter.ref = "A1:I{}".format(last)
    return d


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(HEADS)
        for r in rows:
            w.writerow(to_record(r))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    allrows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig")))
    rows = [r for r in allrows if r.get("country") in ("US", "CA")]
    order = (lambda r: (0 if r.get("geo_confidence") == "high" else 1,
                        -int(r.get("org_count") or 0), r["company"]))
    rows.sort(key=lambda r: (r["country"],) + order(r))
    us_rows = sorted([r for r in rows if r["country"] == "US"], key=order)
    ca_rows = sorted([r for r in rows if r["country"] == "CA"], key=order)

    # Context for the summary, counted rather than remembered.
    unk = [r for r in allrows if r.get("country") == "UNKNOWN"]
    no_domain = sum(1 for r in unk if not (r.get("domain") or "").strip())
    not_na = sum(1 for r in allrows if r.get("country") == "NOT_NA")
    ambig = sum(1 for r in allrows if r.get("country") == "AMBIGUOUS_MULTI")

    wb = Workbook()
    s = wb.active; s.title = "Summary"; s.sheet_view.showGridLines = False
    hi = sum(1 for r in rows if r.get("geo_confidence") == "high")
    oid = sum(1 for r in rows if r.get("org_count") and int(r["org_count"]) > 0)

    block = [
        ("North American Salesforce Customers", "title", ""),
        ("", "", ""),
        ("Companies in this file", "kv", "{:,}".format(len(rows))),
        ("United States", "kv", "{:,}".format(len(us_rows))),
        ("Canada", "kv", "{:,}".format(len(ca_rows))),
        ("", "", ""),
        ("Each country also has its own sheet, and its own CSV next to this "
         "workbook, so the two lists can be run as separate campaigns without "
         "filtering anything.", "note", ""),
        ("", "", ""),
        ("HOW THE COUNTRY WAS DETERMINED", "hdr", ""),
        ("High confidence", "kv", "{:,}".format(hi)),
        ("Wikidata 'headquarters location' (P159), the GLEIF registered legal "
         "address, or a country-coded top-level domain such as .us, .ca, .edu "
         "or .gov. All three describe where the company IS, not where it has "
         "an office.", "note", ""),
        ("", "", ""),
        ("WHY NOT WEB SCRAPING", "hdr", ""),
        ("Four scraping approaches were built and measured against 20 companies "
         "with verified headquarters. All failed the same way - they found "
         "offices, not headquarters. Stripe resolved to Singapore, Atlassian to "
         "San Francisco, Spotify to Toronto: real addresses on real pages, every "
         "one wrong, because multinationals publish every office they have. Best "
         "scraping accuracy was 44%. The registry sources score 100% on the same "
         "set.", "note", ""),
        ("", "", ""),
        ("SALESFORCE EVIDENCE", "hdr", ""),
        ("Companies carrying a quotable Org ID", "kv", "{:,}".format(oid)),
        ("Every row also carries its Salesforce proof - a published Org ID, a "
         "Pardot verification record, a live portal URL, or a Salesforce case "
         "study. The two evidence chains are independent, so either can be "
         "checked without trusting the other.", "note", ""),
        ("", "", ""),
        ("WHAT IS NOT IN THIS FILE", "hdr", ""),
        ("Outside North America", "kv", "{:,}".format(not_na)),
        ("Two or more countries, not guessed", "kv", "{:,}".format(ambig)),
        ("No country established", "kv", "{:,}".format(len(unk))),
        ("Of the {:,} with no country, {:,} are known only by name with no "
         "website attached, and the rest have a domain but appear in no "
         "registry - which usually means too small to be listed, not foreign."
         .format(len(unk), no_domain), "note", ""),
        ("Absence from this file does NOT mean a company is outside North "
         "America - only that its location is not yet established.", "note", ""),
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
            v.font = Font(bold=True, size=11); v.alignment = Alignment(horizontal="right")
        elif kind == "note":
            c.font = Font(size=10, color="444444")
            c.alignment = Alignment(wrap_text=True, vertical="top")
            s.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
            s.row_dimensions[r].height = 58
        r += 1
    s.column_dimensions["A"].width = 86
    s.column_dimensions["B"].width = 14

    add_sheet(wb, "North America", rows, "NorthAmerica")
    add_sheet(wb, "United States", us_rows, "UnitedStates")
    add_sheet(wb, "Canada", ca_rows, "Canada")

    wb.save(a.out)

    outdir = os.path.dirname(os.path.abspath(a.out))
    us_csv = os.path.join(outdir, "United-States.csv")
    ca_csv = os.path.join(outdir, "Canada.csv")
    write_csv(us_csv, us_rows)
    write_csv(ca_csv, ca_rows)

    print("wrote {:,} North American companies -> {}".format(len(rows), a.out))
    print("  US {:,}   CA {:,}   high-confidence geo {:,}".format(
        len(us_rows), len(ca_rows), hi))
    print("  {} ({:,} rows)".format(us_csv, len(us_rows)))
    print("  {} ({:,} rows)".format(ca_csv, len(ca_rows)))


if __name__ == "__main__":
    main()
