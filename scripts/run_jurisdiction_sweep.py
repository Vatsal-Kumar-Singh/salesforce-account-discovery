#!/usr/bin/env python3
"""
run_jurisdiction_sweep.py - jurisdiction scrape across every unresolved domain.

Crash-safe and resumable, because this is a multi-hour crawl against 4,500+
third-party sites and it will be interrupted. Results stream to disk as they
land and `--resume` skips anything already decided.

Reports a running decision rate so the run can be judged early and abandoned
if the yield does not justify the hours, rather than discovering that at the
end.

Usage:
    python run_jurisdiction_sweep.py --in geo.csv --out jur.csv --workers 16
    python run_jurisdiction_sweep.py --in geo.csv --out jur.csv --resume
"""
import argparse, csv, os, sys, time
import concurrent.futures as cf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo_jurisdiction as gj

FIELDS = ["domain", "country", "geo_confidence", "geo_evidence"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    rows = list(csv.DictReader(open(a.inp, encoding="utf-8-sig")))
    todo = [r["domain"] for r in rows
            if r.get("country") in ("UNKNOWN", "") and r.get("domain")]
    todo = list(dict.fromkeys(todo))

    done = {}
    if a.resume and os.path.exists(a.out):
        for r in csv.DictReader(open(a.out, encoding="utf-8-sig")):
            if r.get("domain"):
                done[r["domain"]] = r
        print("[resume] {:,} already done".format(len(done)), file=sys.stderr)
    todo = [d for d in todo if d not in done]
    if a.limit:
        todo = todo[:a.limit]

    mode = "a" if done else "w"
    fh = open(a.out, mode, newline="", encoding="utf-8-sig")
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    if mode == "w":
        w.writeheader()
    fh.flush()

    print("  sweeping {:,} domains with {} workers".format(len(todo), a.workers),
          file=sys.stderr)
    t0 = time.time()
    n = dec = amb = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for d, got in zip(todo, ex.map(gj.classify_domain, todo)):
            n += 1
            if got:
                v, conf, ev = got
                if v == gj.AMBIG:
                    amb += 1
                else:
                    dec += 1
                w.writerow({"domain": d, "country": v,
                            "geo_confidence": conf, "geo_evidence": ev})
            else:
                # Record the attempt even though it produced nothing. Resume
                # rebuilds its done-set from this file, so without this row
                # every undecided domain is re-crawled on every resume - most
                # of a run spent re-confirming that sites with no governing-law
                # clause still have no governing-law clause. A blank country
                # is ignored by merge_jurisdiction.py, so this costs nothing
                # downstream.
                w.writerow({"domain": d, "country": "",
                            "geo_confidence": "", "geo_evidence": "no verdict"})
            if n % 50 == 0:
                fh.flush()
                el = time.time() - t0
                rate = n / max(el, 1)
                eta = (len(todo) - n) / max(rate, 0.01) / 3600
                print("  ...{:,}/{:,}  decided={:,} ({:.0f}%)  ambiguous={:,}  "
                      "{:.1f}/s  eta {:.1f}h".format(
                          n, len(todo), dec, 100.0 * dec / n, amb, rate, eta),
                      file=sys.stderr, flush=True)
    fh.close()
    print("\n  swept {:,}   decided {:,} ({:.0f}%)   ambiguous {:,}".format(
        n, dec, 100.0 * dec / max(n, 1), amb))
    print("  results -> {}".format(a.out))


if __name__ == "__main__":
    main()
