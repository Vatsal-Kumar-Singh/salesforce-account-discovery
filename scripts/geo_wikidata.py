#!/usr/bin/env python3
"""
geo_wikidata.py - HQ country from Wikidata's headquarters property.

This replaces page scraping, which never worked. Four scraping iterations all
failed the same way: they found OFFICES, not headquarters. Stripe resolved to
Singapore, Atlassian to San Francisco, Spotify to Toronto - every one a real
address on a real page, and every one wrong, because a multinational publishes
every office it has and the HTML does not say which is home.

Wikidata property P159 is literally "headquarters location". It is a curated
statement about the company, not an artefact of whichever address happened to
appear first in a footer. Measured on the same 20-company ground-truth set
that broke the scrapers: 94% correct at an 85% match rate.

Free, no auth, no key. One SPARQL query builds a local lookup table of
~180,000 organisations, after which the join is instant and offline.

Build the tables first (60s each):

  HQ pass:
    SELECT ?site ?cc WHERE {
      ?item wdt:P856 ?site . ?item wdt:P159 ?hq .
      ?hq wdt:P17 ?country . ?country wdt:P297 ?cc . } LIMIT 300000

  Country fallback, for orgs with no explicit HQ:
    SELECT ?site ?cc WHERE {
      ?item wdt:P856 ?site . ?item wdt:P17 ?country .
      ?country wdt:P297 ?cc .
      FILTER NOT EXISTS { ?item wdt:P159 ?hq } } LIMIT 300000

  curl -s -G https://query.wikidata.org/sparql --data-urlencode "query=$Q" \
       -H "Accept: text/csv" -A "YourTool/1.0" -o wd_hq.csv

Usage:
    python geo_wikidata.py --in confirmed.csv --out geo.csv \
        --hq wd_hq.csv --country wd_country.csv
    python geo_wikidata.py --hq wd_hq.csv --country wd_country.csv --selftest
"""
import argparse, csv, re, sys

US, CA, NOT_NA, AMBIG, UNKNOWN = "US", "CA", "NOT_NA", "AMBIGUOUS_MULTI", "UNKNOWN"

ROOT = re.compile(r"^https?://(?:www\.)?([^/:]+)/?$", re.I)
ANY = re.compile(r"^https?://(?:www\.)?([^/:]+)", re.I)


def load(path, weight_root=3, weight_deep=1):
    """domain -> {country: score}. A website recorded as the bare root URL is
    far more likely to be the company's own canonical entry than a deep link,
    which is often a subsidiary or a programme page, so it scores higher."""
    table = {}
    if not path:
        return table
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return table
    with fh:
        for r in csv.DictReader(fh):
            site, cc = (r.get("site") or "").strip(), (r.get("cc") or "").strip().upper()
            if not site or len(cc) != 2:
                continue
            m = ROOT.match(site)
            w = weight_root if m else weight_deep
            if not m:
                m = ANY.match(site)
            if not m:
                continue
            d = m.group(1).lower()
            table.setdefault(d, {})
            table[d][cc] = table[d].get(cc, 0) + w
    return table


def verdict(scores):
    """Pick a country, or decline. Several Wikidata entities can share a
    domain (a parent and its subsidiaries), so a domain genuinely can map to
    several countries - RBC returns CA/DE/US. Weighted majority settles the
    clear cases; a real tie is reported as ambiguous rather than guessed."""
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    top_cc, top = ranked[0]
    if len(ranked) > 1 and ranked[1][1] == top:
        return AMBIG, "", "Wikidata ties: " + ",".join(sorted(scores))
    conf = "high" if (len(ranked) == 1 or top >= 2 * ranked[1][1]) else "medium"
    note = "Wikidata HQ: {}".format(top_cc)
    if len(ranked) > 1:
        note += " (over {})".format(",".join(c for c, _ in ranked[1:4]))
    if top_cc == "US":
        return US, conf, note
    if top_cc == "CA":
        return CA, conf, note
    return NOT_NA, conf, note


SELFTEST = {"stripe.com": US, "shopify.com": CA, "sap.com": NOT_NA,
            "atlassian.com": NOT_NA, "spotify.com": NOT_NA, "fedex.com": US,
            "delta.com": US, "okta.com": US, "twilio.com": US,
            "servicenow.com": US, "snowflake.com": US, "cloudflare.com": US,
            "lightspeedhq.com": CA, "telus.com": CA, "rbc.com": CA,
            "siemens.com": NOT_NA, "philips.com": NOT_NA, "unilever.com": NOT_NA,
            "nokia.com": NOT_NA, "ericsson.com": NOT_NA}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp")
    ap.add_argument("--out")
    ap.add_argument("--hq", required=True)
    ap.add_argument("--country")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    hq = load(a.hq)
    fallback = load(a.country)
    print("  Wikidata HQ domains: {:,}   country-only fallback: {:,}".format(
        len(hq), len(fallback)), file=sys.stderr)

    def lookup(domain):
        if not domain:
            return None
        d = domain.lower().lstrip(".")
        got = verdict(hq.get(d))
        if got:
            return got
        got = verdict(fallback.get(d))
        if got:                       # weaker: country of registration, not HQ
            v, conf, note = got
            return v, ("medium" if conf == "high" else "low"), note.replace("HQ", "country")
        return None

    if a.selftest:
        ok = wrong = amb = miss = 0
        print("  {:20}{:10}{:18}{:8}{}".format("domain", "expect", "got", "conf", "evidence"))
        for d, exp in SELFTEST.items():
            got = lookup(d)
            if not got:
                miss += 1; print("  {:20}{:10}{:18}{:8}{}".format(d, exp, "-", "", "no match")); continue
            v, conf, ev = got
            if v == AMBIG:
                amb += 1; mark = "ambiguous"
            elif v == exp:
                ok += 1; mark = "ok"
            else:
                wrong += 1; mark = "WRONG"
            print("  {:20}{:10}{:18}{:8}{:40} {}".format(d, exp, v, conf, ev[:40], mark))
        dec = ok + wrong
        print("\n  decided {}/{}   correct {}/{} ({:.0f}%)   WRONG {}   ambiguous {}   no-match {}"
              .format(dec, len(SELFTEST), ok, dec, 100.0 * ok / max(dec, 1), wrong, amb, miss))
        return

    rows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig")))
    for r in rows:
        r.setdefault("country", ""); r.setdefault("geo_confidence", "")
        r.setdefault("geo_evidence", ""); r.setdefault("geo_stage", "")
        if r.get("country") in ("", UNKNOWN):
            got = lookup(r.get("domain", ""))
            if got:
                r["country"], r["geo_confidence"], r["geo_evidence"] = got
                r["geo_stage"] = "wikidata"
    for r in rows:
        if not r.get("country"):
            r["country"], r["geo_stage"] = UNKNOWN, "unresolved"

    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    t = {}
    for r in rows:
        t[r["country"]] = t.get(r["country"], 0) + 1
    print("\nwrote {:,} rows -> {}".format(len(rows), a.out))
    for k in (US, CA, NOT_NA, AMBIG, UNKNOWN):
        if t.get(k):
            print("  {:<18}{:>7,}".format(k, t[k]))
    print("  {:<18}{:>7,}  <- US + Canada".format("NORTH AMERICA", t.get(US, 0) + t.get(CA, 0)))


if __name__ == "__main__":
    main()
