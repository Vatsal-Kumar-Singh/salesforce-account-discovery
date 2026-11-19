#!/usr/bin/env python3
"""
geo_gleif.py - HQ country from the GLEIF LEI registry.

GLEIF publishes, free and openly, the registered legal address and the
headquarters address of ~3.5 million legal entities. Two reasons it is the
right third source:

  * It records a REGISTERED address, which is the legal domicile. That is the
    exact distinction four web-scraping attempts failed on - they found
    offices, because a multinational publishes every office it has.
  * It reaches far deeper into the mid-market than Wikidata, which only covers
    notable organisations and left 5,673 of our domains unmatched.

MATCHING IS THE RISK HERE, not the data. Our company field is a slug
("shopify", "rbc"), while GLEIF holds full legal names ("SHOPIFY INC.",
"ROYAL BANK OF CANADA"). Normalising away legal suffixes makes the first pair
match exactly and the second not match at all - which is the correct outcome.
Substring matching would "solve" the second case and wreck the first: a slug
like "bpd" would hit every entity containing those letters.

So: exact match on the suffix-stripped name only, a minimum length, and any
name resolving to more than one country is reported ambiguous rather than
guessed.

Usage:
    python geo_gleif.py --zip gleif_lei2.zip --in geo.csv --out geo2.csv
    python geo_gleif.py --zip gleif_lei2.zip --selftest
"""
import argparse, csv, io, re, sys, zipfile

US, CA, NOT_NA, AMBIG, UNKNOWN = "US", "CA", "NOT_NA", "AMBIGUOUS_MULTI", "UNKNOWN"

# Legal-form suffixes across the jurisdictions that actually show up here.
SUFFIX = re.compile(
    r"\b("
    r"inc|incorporated|llc|l\.l\.c|llp|lp|ltd|limited|plc|corp|corporation|co|company|"
    r"gmbh|ag|kg|kgaa|mbh|ug|ohg|"
    r"sa|s\.a|sas|sarl|sl|srl|spa|s\.p\.a|nv|bv|b\.v|cv|"
    r"ab|as|a\/s|aps|oy|oyj|asa|"
    r"pty|pte|pvt|private|public|"
    r"holding|holdings|group|groupe|gruppe|international|intl|"
    r"the|and|of"
    r")\b", re.I)
NONWORD = re.compile(r"[^a-z0-9]+")

MIN_LEN = 5          # below this, slug collisions dominate


def norm_name(s):
    s = (s or "").lower()
    s = SUFFIX.sub(" ", s)
    s = NONWORD.sub("", s)
    return s


def build_index(zip_path, limit=0):
    """normalised legal name -> {country: count}. Prefers the headquarters
    address and falls back to the legal address; both are registered data,
    not a scraped office."""
    idx = {}
    z = zipfile.ZipFile(zip_path)
    member = [m for m in z.namelist() if m.lower().endswith(".csv")][0]
    with z.open(member) as fh:
        rdr = csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace"))
        cols = rdr.fieldnames or []
        def pick(*cands):
            for c in cands:
                for f in cols:
                    if f.lower().replace("_", ".") == c.lower():
                        return f
            return None
        f_name = pick("Entity.LegalName", "entity.legalname")
        f_hq = pick("Entity.HeadquartersAddress.Country", "entity.headquartersaddress.country")
        f_la = pick("Entity.LegalAddress.Country", "entity.legaladdress.country")
        f_st = pick("Entity.EntityStatus", "entity.entitystatus")
        if not f_name or not (f_hq or f_la):
            raise SystemExit("unexpected GLEIF columns: {}".format(cols[:10]))
        n = 0
        for row in rdr:
            n += 1
            if limit and n > limit:
                break
            if f_st and (row.get(f_st) or "").upper() not in ("ACTIVE", ""):
                continue          # retired entities say nothing about today
            nm = norm_name(row.get(f_name))
            if len(nm) < MIN_LEN:
                continue
            cc = (row.get(f_hq) or row.get(f_la) or "").strip().upper()
            if len(cc) != 2:
                continue
            d = idx.setdefault(nm, {})
            d[cc] = d.get(cc, 0) + 1
    return idx, n


def verdict(scores):
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    top_cc, top = ranked[0]
    if len(ranked) > 1 and ranked[1][1] == top:
        return AMBIG, "", "GLEIF ties: " + ",".join(sorted(scores))
    conf = "high" if (len(ranked) == 1 or top >= 2 * ranked[1][1]) else "medium"
    note = "GLEIF registered address: {}".format(top_cc)
    if len(ranked) > 1:
        note += " (over {})".format(",".join(c for c, _ in ranked[1:4]))
    return (US if top_cc == "US" else CA if top_cc == "CA" else NOT_NA), conf, note


SELFTEST = {"shopify": CA, "stripe": US, "telus": CA, "siemens": NOT_NA,
            "ericsson": NOT_NA, "unilever": NOT_NA, "snowflake": US,
            "lightspeedhq": CA, "philips": NOT_NA, "nokia": NOT_NA}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--in", dest="inp")
    ap.add_argument("--out")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    print("  indexing GLEIF...", file=sys.stderr)
    idx, scanned = build_index(a.zip, a.limit)
    print("  scanned {:,} records -> {:,} distinct normalised names".format(scanned, len(idx)),
          file=sys.stderr)

    if a.selftest:
        ok = wrong = amb = miss = 0
        print("  {:18}{:10}{:18}{:8}{}".format("name", "expect", "got", "conf", "evidence"))
        for nm, exp in SELFTEST.items():
            got = verdict(idx.get(norm_name(nm)))
            if not got:
                miss += 1; print("  {:18}{:10}{:18}{:8}{}".format(nm, exp, "-", "", "no match")); continue
            v, conf, ev = got
            if v == AMBIG:
                amb += 1; mark = "ambiguous"
            elif v == exp:
                ok += 1; mark = "ok"
            else:
                wrong += 1; mark = "WRONG"
            print("  {:18}{:10}{:18}{:8}{:42} {}".format(nm, exp, v, conf, ev[:42], mark))
        dec = ok + wrong
        print("\n  decided {}/{}   correct {}/{} ({:.0f}%)   WRONG {}   ambiguous {}   no-match {}"
              .format(dec, len(SELFTEST), ok, dec, 100.0 * ok / max(dec, 1), wrong, amb, miss))
        return

    rows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig")))
    added = 0
    for r in rows:
        if r.get("country") not in ("", UNKNOWN):
            continue
        # try the domain label first, then the company slug - they differ for
        # rows whose domain was resolved rather than given
        cands = [r.get("company", "")]
        if r.get("domain"):
            cands.insert(0, r["domain"].split(".")[0])
        for c in cands:
            got = verdict(idx.get(norm_name(c)))
            if got:
                r["country"], r["geo_confidence"], r["geo_evidence"] = got
                r["geo_stage"] = "gleif"; added += 1
                break
    for r in rows:
        if not r.get("country"):
            r["country"], r["geo_stage"] = UNKNOWN, "unresolved"
    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    t = {}
    for r in rows:
        t[r["country"]] = t.get(r["country"], 0) + 1
    print("\n  GLEIF decided {:,} more".format(added))
    print("wrote {:,} rows -> {}".format(len(rows), a.out))
    for k in (US, CA, NOT_NA, AMBIG, UNKNOWN):
        if t.get(k):
            print("  {:<18}{:>7,}".format(k, t[k]))
    print("  {:<18}{:>7,}  <- US + Canada".format("NORTH AMERICA", t.get(US, 0) + t.get(CA, 0)))


if __name__ == "__main__":
    main()
