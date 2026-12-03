#!/usr/bin/env python3
"""bq_run.py - run a BigQuery SQL file and write the result to CSV.

Why this exists rather than `bq query --format=csv`: the bq CLI reliably
submits the job (BigQuery finishes these in 12-25 seconds) and then hangs
before delivering rows, except on an exact-text cache hit. Editing a single
comment in a .sql file changes the query text, misses the cache, and the CLI
stops returning anything. That makes it unusable for a pipeline where the
queries get edited.

The Python client reads results over the normal API and streams them out, so
it does not care whether the query was cached.

Cost control is kept, not dropped: --dry-run reports the bytes a query would
scan without running it, and running without --yes refuses any query above
--max-gb. HTTP Archive partitions are large enough that a careless WHERE
clause can spend a meaningful share of the 1 TB monthly free tier in one go.

Usage:
    python bq_run.py --sql sql/03_base_rate.sql --project P --dry-run
    python bq_run.py --sql sql/02_extract_origins.sql --project P \\
        --param crawl_date:DATE:2026-11-01 --out data/_ha_raw.csv
"""
import argparse
import csv
import sys

from google.cloud import bigquery

GB = 1024.0 ** 3


def parse_param(spec):
    """name:TYPE:value, matching the bq CLI's own --parameter syntax."""
    name, type_, value = spec.split(":", 2)
    return bigquery.ScalarQueryParameter(name, type_, value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sql", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--out")
    ap.add_argument("--param", action="append", default=[])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-gb", type=float, default=60.0,
                    help="refuse to run a query scanning more than this")
    ap.add_argument("--yes", action="store_true",
                    help="run even if the estimate exceeds --max-gb")
    a = ap.parse_args()

    sql = open(a.sql, encoding="utf-8").read()
    params = [parse_param(p) for p in a.param]
    client = bigquery.Client(project=a.project)

    # Always price it first. A dry run is free and takes about a second.
    dry = client.query(sql, job_config=bigquery.QueryJobConfig(
        query_parameters=params, dry_run=True, use_query_cache=False))
    gb = dry.total_bytes_processed / GB
    print("would scan {:,.2f} GB".format(gb), file=sys.stderr)
    if a.dry_run:
        return 0
    if gb > a.max_gb and not a.yes:
        print("refusing: {:,.2f} GB exceeds --max-gb {:,.2f}. Pass --yes to "
              "override.".format(gb, a.max_gb), file=sys.stderr)
        return 2

    job = client.query(sql, job_config=bigquery.QueryJobConfig(
        query_parameters=params))
    rows = job.result()
    billed = (job.total_bytes_billed or 0) / GB
    print("job {} done, {:,.2f} GB billed{}".format(
        job.job_id, billed, " (cache hit)" if job.cache_hit else ""),
        file=sys.stderr)

    names = [f.name for f in rows.schema]
    out = open(a.out, "w", newline="", encoding="utf-8") if a.out else sys.stdout
    try:
        w = csv.writer(out)
        w.writerow(names)
        n = 0
        for r in rows:
            w.writerow(["" if v is None else v for v in r])
            n += 1
            if a.out and n % 50000 == 0:
                print("  {:,} rows".format(n), file=sys.stderr)
    finally:
        if a.out:
            out.close()
    print("wrote {:,} rows{}".format(n, " -> " + a.out if a.out else ""),
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
