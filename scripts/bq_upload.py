#!/usr/bin/env python3
"""bq_upload.py - load a small local CSV into BigQuery so it can be joined.

Needed because the useful public tables are too large to pull down and filter
locally: CrUX carries ~12M domains, and the only sane way to ask "what does it
say about my 91,300" is to put the 91,300 next to it and let BigQuery do the
join.

Tables land in a dataset in the caller's own project. On the BigQuery sandbox
every table carries a 60-day expiry automatically, so this leaves nothing
behind that needs cleaning up or that can quietly accrue storage cost.

Usage:
    python bq_upload.py --csv data/_geo_for_crux.csv --project P \\
        --dataset sfdc --table geo_known
"""
import argparse
import sys

from google.cloud import bigquery


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--dataset", default="sfdc")
    ap.add_argument("--table", required=True)
    ap.add_argument("--location", default="US")
    a = ap.parse_args()

    client = bigquery.Client(project=a.project)

    ds_id = "{}.{}".format(a.project, a.dataset)
    ds = bigquery.Dataset(ds_id)
    ds.location = a.location
    try:
        client.create_dataset(ds, exists_ok=True)
    except Exception as e:                                # noqa: BLE001
        print("could not create dataset {}: {}".format(ds_id, e), file=sys.stderr)
        return 1

    table_id = "{}.{}".format(ds_id, a.table)
    # Explicit all-STRING schema from the file's own header rather than
    # autodetect. Autodetect combined with skip_leading_rows consumes the
    # header as data and names the columns string_field_0, string_field_1...,
    # which silently breaks every query written against the real names. Typing
    # is not wanted here anyway - these tables exist to be joined on, and a
    # guessed INTEGER column is a liability when a later file has a blank.
    import csv as _csv
    with open(a.csv, encoding="utf-8-sig") as _fh:
        header = next(_csv.reader(_fh))
    schema = [bigquery.SchemaField(h.strip(), "STRING") for h in header]

    cfg = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.CSV,
        skip_leading_rows=1,
        schema=schema,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )
    with open(a.csv, "rb") as fh:
        job = client.load_table_from_file(fh, table_id, job_config=cfg)
    job.result()

    t = client.get_table(table_id)
    print("loaded {:,} rows, {} columns -> {}".format(
        t.num_rows, len(t.schema), table_id))
    print("  columns: {}".format(", ".join(f.name for f in t.schema)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
