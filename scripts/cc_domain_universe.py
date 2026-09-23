#!/usr/bin/env python3
"""
cc_domain_universe.py - build a large, quality-ordered domain universe, free.

Common Crawl's domain-level web graph ranks every registrable domain it has
seen by harmonic centrality. The ranks file is ~2.3 GB gzipped and covers
hundreds of millions of domains, but it is ORDERED, so streaming the front of
it gives the best N domains for a fraction of the download.

Why this instead of HTTP Archive: HTTP Archive's precomputed technology
detections are the richer source, but they live only in BigQuery, which needs
a Google login. This needs nothing. It gives a domain list rather than
detections, which is fine - sfdc_detect.py supplies the detection.

Scale reference: Tranco/Umbrella/Majestic each top out at 1M. This reaches
the same quality tier at 1M and keeps going into the tens of millions.

Usage:
    python cc_domain_universe.py --top 5000000 --out universe_5m.txt
    python cc_domain_universe.py --top 1000000 --out universe_1m.txt --graph cc-main-2026-mar-apr-may
"""
import argparse, gzip, io, sys, urllib.request

UA = "Mozilla/5.0 (compatible; DomainUniverse/1.0; +mailto:vatsal.singh@ivedha.com)"
BASE = "https://data.commoncrawl.org/projects/hyperlinkgraph"
DEFAULT_GRAPH = "cc-main-2026-jun-jul-aug"


def unreverse(host_rev: str) -> str:
    """CC stores hosts reversed: 'com.googleapis' -> 'googleapis.com'.
    Domain-level vertices are already registrable domains, so no PSL needed."""
    return ".".join(reversed(host_rev.split(".")))


def stream(graph: str, top: int, out_path: str, min_hosts: int, skip: int = 0):
    """Stream the ranked file and write the first `top` qualifying domains.

    `skip` resumes a truncated run: it re-streams from the start (a gzip
    stream cannot be seeked) but discards the first `skip` qualifying domains
    and appends the rest. A 10M pull is ~20 min of streaming and a read
    timeout part-way through is routine, so this beats starting over.
    """
    url = "{}/{}/domain/{}-domain-ranks.txt.gz".format(BASE, graph, graph)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    written = skipped = 0
    passed = 0            # qualifying domains seen, including those skipped
    seen = set()
    # 120s was too tight: the server stalls mid-stream on a long pull and the
    # whole run dies at ~95%. Observed exactly that at 9.54M of 10M.
    with urllib.request.urlopen(req, timeout=600) as resp:
        gz = gzip.GzipFile(fileobj=resp)          # decompress as it downloads
        with open(out_path, "a" if skip else "w", encoding="utf-8") as fh:
            for raw in gz:
                line = raw.decode("utf-8", "replace").rstrip("\n")
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) < 6:
                    continue
                host_rev, n_hosts = parts[4], parts[5]
                # n_hosts = how many distinct hostnames sit under this domain.
                # 1 is the long tail of parked/single-page domains; raising
                # this trades reach for density of real organisations.
                try:
                    if int(n_hosts) < min_hosts:
                        skipped += 1
                        continue
                except ValueError:
                    continue
                dom = unreverse(host_rev)
                if "." not in dom or dom in seen:
                    continue
                seen.add(dom)
                passed += 1
                if passed <= skip:            # already written by an earlier run
                    continue
                fh.write(dom + "\n")
                written += 1
                if written % 250_000 == 0:
                    print("  ...{:,} written ({:,} seen)".format(written, passed),
                          file=sys.stderr, flush=True)
                if passed >= top:
                    break
    return written, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=1_000_000)
    ap.add_argument("--out", default="domain_universe.txt")
    ap.add_argument("--graph", default=DEFAULT_GRAPH)
    ap.add_argument("--skip", type=int, default=0,
                    help="resume a truncated pull: discard the first N "
                         "qualifying domains and APPEND the rest")
    ap.add_argument("--min-hosts", type=int, default=2,
                    help="drop domains with fewer than N distinct hostnames "
                         "(1 = keep everything incl. parked; default 2)")
    a = ap.parse_args()

    print("graph: {}\ntarget: {:,} domains".format(a.graph, a.top), file=sys.stderr)
    n, skipped = stream(a.graph, a.top, a.out, a.min_hosts, a.skip)
    print("\nwrote {:,} domains -> {}".format(n, a.out))
    print("skipped {:,} below --min-hosts {}".format(skipped, a.min_hosts))


if __name__ == "__main__":
    main()
