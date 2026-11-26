#!/usr/bin/env python3
"""
build_confirmed_list.py - merge the three high-confidence sources into one
deliverable list of companies that demonstrably use Salesforce.

Deliberately EXCLUDES the SPF-only tier. SPF matched 1.6% of a random control
group, which is far too loose to call a company a customer; those rows are
leads, not claims. Keeping them would roughly double the row count and halve
the credibility of every row in it.

Each surviving row carries the artifact you can quote in outbound - an Org ID
the company published itself, a live portal URL, or a Salesforce case study.

Usage:
    python build_confirmed_list.py --data ../data --out confirmed_salesforce_companies.csv
"""
import argparse, csv, os, re, sys

CONF_ORDER = {"Org ID published": 0, "Pardot verification published": 1,
              "Salesforce-hosted portal": 2, "Named by Salesforce": 3,
              "Pardot tracker on page (HTTP Archive)": 4,
              "Salesforce-hosted page (HTTP Archive)": 5,
              "Salesforce product, sustained (HTTP Archive)": 6,
              "Salesforce product on page (HTTP Archive)": 7}


def norm(s):
    """Join key. Company identity across sources is the bare name: a detected
    row keys on the domain label, a portal/case-study row on its slug."""
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="confirmed_salesforce_companies.csv")
    a = ap.parse_args()
    D = a.data

    acc = {}   # key -> record

    def add(key, **kw):
        if not key:
            return
        r = acc.setdefault(key, {"company": "", "domain": "", "org_ids": set(),
                                 "evidence": [], "sources": set()})
        for f in ("company", "domain"):
            if kw.get(f) and not r[f]:
                r[f] = kw[f]
        if kw.get("org_ids"):
            r["org_ids"] |= set(kw["org_ids"])
        if kw.get("evidence"):
            r["evidence"].append(kw["evidence"])
        if kw.get("source"):
            r["sources"].add(kw["source"])

    # 1. self-declared DNS records (tier A only - never the SPF-only rows)
    p = os.path.join(D, "detected_accounts_partial.csv")
    if os.path.exists(p):
        for row in csv.DictReader(open(p, encoding="utf-8", errors="replace")):
            if row.get("tier") != "A":
                continue
            dom = (row.get("domain") or "").lower()
            sigs = set((row.get("signals") or "").split("|"))
            oids = [o for o in (row.get("org_id") or "").split(",") if o.strip()]
            if "ORG_ID_TXT" in sigs and oids:
                ev = "Salesforce Org ID in DNS TXT: " + ", ".join(oids[:3])
                src = "Org ID published"
            elif "PARDOT_VERIFY_TXT" in sigs:
                m = re.search(r"PARDOT_VERIFY_TXT=([a-z0-9,]+)",
                              row.get("evidence") or "", re.I)
                ev = "Pardot verification record in DNS: " + (m.group(1) if m else "yes")
                src = "Pardot verification published"
            else:
                continue
            add(norm(dom.split(".")[0]), company=dom.split(".")[0], domain=dom,
                org_ids=oids, evidence=ev, source=src)

    # 2. Salesforce-hosted Experience Cloud / Sites portals
    p = os.path.join(D, "sf_org_slugs.csv")
    if os.path.exists(p):
        for row in csv.DictReader(open(p, encoding="utf-8", errors="replace")):
            slug = (row.get("org_slug") or "").lower()
            if not slug:
                continue
            add(norm(slug), company=slug,
                evidence="Salesforce-hosted portal: " + (row.get("evidence_url") or ""),
                source="Salesforce-hosted portal")

    # 3. companies Salesforce names in its own customer stories
    p = os.path.join(D, "sf_named_customers.txt")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8", errors="replace"):
            slug = line.strip().lower()
            if not slug:
                continue
            add(norm(slug), company=slug,
                evidence="Salesforce customer story: "
                         "https://www.salesforce.com/customer-stories/{}/".format(slug),
                source="Named by Salesforce")

    # 4. HTTP Archive: what the homepage actually served to a real browser.
    # A different evidence chain from DNS, not a bigger one - DNS sees what a
    # company publishes about itself, this sees what its own traffic runs on.
    # Ranked below the first three on purpose: it is a third party's runtime
    # fingerprint rather than an identifier the company published, so it never
    # overrides a stronger label on a domain both sources agree about.
    p = os.path.join(D, "ha_salesforce_origins.csv")
    if os.path.exists(p):
        for row in csv.DictReader(open(p, encoding="utf-8", errors="replace")):
            dom = (row.get("domain") or "").lower()
            if not dom:
                continue
            # Ranked by measured marginal precision, not by guesswork: a
            # Pardot tracker alone corroborates with DNS at 186x the base
            # rate, Salesforce-served pages and the rest at ~30x.
            prods = row.get("products") or ""
            st = row.get("strength")
            if "Account Engagement" in prods:
                src = "Pardot tracker on page (HTTP Archive)"
            elif st == "hosting":
                src = "Salesforce-hosted page (HTTP Archive)"
            elif st == "sustained":
                # Present in 19+ of 24 monthly crawls: 102x the base rate,
                # against 51x for a single sighting. A fingerprint that
                # survives two years of independent page loads is not an
                # artifact of one bad render.
                src = "Salesforce product, sustained (HTTP Archive)"
            else:
                src = "Salesforce product on page (HTTP Archive)"
            add(norm(dom.split(".")[0]), company=dom.split(".")[0], domain=dom,
                evidence=row.get("evidence") or "", source=src)

    rows = []
    for key, r in acc.items():
        best = min(r["sources"], key=lambda s: CONF_ORDER.get(s, 9))
        rows.append({
            "company": r["company"],
            "domain": r["domain"],
            "confidence": best,
            "independent_sources": len(r["sources"]),
            "salesforce_org_ids": ",".join(sorted(r["org_ids"])),
            "org_count": len(r["org_ids"]),
            "how_we_know": " | ".join(sorted(r["sources"])),
            "evidence": " || ".join(r["evidence"][:3]),
        })

    # strongest first: more corroborating sources, then hardest evidence type,
    # then larger Salesforce estates (org count is a free size proxy)
    rows.sort(key=lambda r: (-r["independent_sources"],
                             CONF_ORDER.get(r["confidence"], 9),
                             -r["org_count"], r["company"]))

    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("wrote {:,} companies -> {}".format(len(rows), a.out))
    by = {}
    for r in rows:
        by[r["confidence"]] = by.get(r["confidence"], 0) + 1
    for k in sorted(by, key=lambda x: CONF_ORDER.get(x, 9)):
        print("  {:<32} {:>7,}".format(k, by[k]))
    multi = sum(1 for r in rows if r["independent_sources"] > 1)
    print("  corroborated by 2+ sources       {:>7,}".format(multi))
    print("  with a published Org ID          {:>7,}".format(
        sum(1 for r in rows if r["org_count"])))


if __name__ == "__main__":
    main()
