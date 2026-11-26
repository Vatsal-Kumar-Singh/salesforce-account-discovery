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
                                 "evidence": [], "sources": set(),
                                 "domains": set()})
        if kw.get("domain"):
            # Keep every domain, not just the first. A company detected at
            # adidas.ae, adidas.at, adidas.be ... is one company, and merging
            # it is right - but silently dropping the other domains threw away
            # 11,980 real, evidenced targets, and campaigns are aimed at
            # domains rather than at abstract companies.
            r["domains"].add(kw["domain"].strip().lower())
        if kw.get("company") and not r["company"]:
            r["company"] = kw["company"]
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

    # ---------------------------------------------------------------
    # Merge records that are provably the same Salesforce org.
    #
    # An Org ID is globally unique to one org, so two records carrying the
    # same one are one customer however different their names look: TEGNA and
    # its local stations, Gannett and its papers, Marriott and its brands.
    # One org is one contract, one admin team and one renewal, so pitching
    # them separately pitches the same account several times.
    #
    # Sharing is transitive - if A shares an org with B and B with C, all
    # three are one cluster - so this is connected components, not pairs.
    # That carries a risk worth naming: one wrong Org ID could chain hundreds
    # of unrelated companies into a single blob. Measured before enabling,
    # the largest component is 70 members and is genuinely one entity, so the
    # risk did not materialise - but the size distribution is printed below
    # so it cannot creep in unnoticed later.
    keys = list(acc)
    pos = {k: i for i, k in enumerate(keys)}
    parent = list(range(len(keys)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry

    by_org = {}
    for k in keys:
        for oid in acc[k]["org_ids"]:
            oid = (oid or "").strip()
            if oid.startswith("00D") and len(oid) in (15, 18):
                by_org.setdefault(oid, []).append(pos[k])
    for members in by_org.values():
        for j in members[1:]:
            union(members[0], j)

    comps = {}
    for k in keys:
        comps.setdefault(find(pos[k]), []).append(k)

    merged_acc, absorbed, sizes = {}, 0, {}
    for root, members in comps.items():
        if len(members) == 1:
            merged_acc[members[0]] = acc[members[0]]
            continue
        sizes[len(members)] = sizes.get(len(members), 0) + 1
        absorbed += len(members) - 1
        recs = [acc[m] for m in members]
        # The parent usually holds the most orgs; ties go to the record with
        # the most independent corroboration, then the shortest name.
        rep_i = max(range(len(recs)), key=lambda i: (
            len(recs[i]["org_ids"]), len(recs[i]["sources"]),
            -len(recs[i]["company"] or "")))
        rep = recs[rep_i]
        out = {"company": rep["company"], "domain": rep["domain"],
               "org_ids": set(), "evidence": [], "sources": set(),
               "domains": set(),
               "aka": sorted({r["company"] for r in recs
                              if r["company"] and r["company"] != rep["company"]})}
        for r in recs:
            out["org_ids"] |= r["org_ids"]
            out["sources"] |= r["sources"]
            out["domains"] |= r["domains"]
            out["evidence"].extend(r["evidence"])
        merged_acc[members[rep_i]] = out

    if absorbed:
        print("merged same-org records: {:,} absorbed into {:,} clusters".format(
            absorbed, len(sizes) and sum(sizes.values())))
        print("  cluster sizes: " + ", ".join(
            "{}x{}".format(k, v) for k, v in sorted(sizes.items())[:12]))
        print("  largest cluster: {} members".format(max(sizes) if sizes else 0))
    acc = merged_acc

    # Generic TLDs first when a company has several domains. The primary
    # domain feeds the geography cascade's TLD stage, so picking whichever
    # happened to be seen first can assert a country outright: bmw.at would
    # place BMW in Austria. A .com makes no geographic claim and leaves the
    # question to the registry stages, which can actually answer it.
    # Ranked, not merely split into generic and not. geo_classify already
    # treats io/co/ai/app/dev/cloud as saying nothing geographically - they
    # are ccTLDs (Colombia, BIOT, Anguilla) used generically - so none of them
    # asserts a false country. But they still make poor primaries: sorting by
    # length alone picked adidas.co over adidas.com. com/org/net first, then
    # the other geographically-silent suffixes, then ccTLDs last.
    SILENT = {"io", "co", "ai", "app", "dev", "cloud", "me", "tv", "cc"}
    TLD_RANK = {"com": 0, "org": 1, "net": 2}

    def primary(domains):
        if not domains:
            return ""
        def score(d):
            suffix = d.rsplit(".", 1)[-1]
            rank = TLD_RANK.get(suffix, 3 if suffix in SILENT else 4)
            return (rank, len(d), d)
        return sorted(domains, key=score)[0]

    rows = []
    for key, r in acc.items():
        best = min(r["sources"], key=lambda s: CONF_ORDER.get(s, 9))
        all_doms = sorted(r["domains"])
        aka = r.get("aka") or []
        rows.append({
            "company": r["company"],
            "domain": primary(r["domains"]),
            "also_known_as": ",".join(aka),
            "all_domains": ",".join(all_doms),
            "domain_count": len(all_doms),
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
    extra = sum(r["domain_count"] for r in rows if r["domain_count"] > 1)
    multi = sum(1 for r in rows if r["domain_count"] > 1)
    print("  holding more than one domain     {:>7,}".format(multi))
    print("  domains carried in total         {:>7,}".format(
        sum(r["domain_count"] for r in rows)))


if __name__ == "__main__":
    main()
