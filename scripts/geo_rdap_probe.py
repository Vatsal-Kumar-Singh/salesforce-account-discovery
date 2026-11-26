#!/usr/bin/env python3
"""geo_rdap_probe.py - measure whether RDAP is worth building before building it.

RDAP is the structured replacement for WHOIS. Registries serve it free, with
no key, and a domain record *can* carry a registrant country. If it usually
does, it closes a large part of the geography gap for nothing. If GDPR
redaction has gutted it, that is worth knowing in twenty minutes rather than
after a day of plumbing.

This script answers one question on a sample and then stops: of N domains we
could not place, how many return a usable country code, and does that code
look like a headquarters or like a registrar's own address?

The second half of that question is the one that matters. The project already
learned, expensively, that scraped web addresses find offices rather than
headquarters - four approaches, all wrong, Stripe to Singapore and Spotify to
Toronto. A registrant country has the same failure mode available to it: many
companies register domains through an agent, and an agent's country is not a
headquarters. So the probe reports the country distribution, not just the
hit rate. A result where a suspicious share of domains are registered in one
small country is a registrar artifact, not a finding.

Usage:
    python geo_rdap_probe.py --in data/geo_complete.csv --n 200
"""
import argparse
import csv
import json
import random
import sys
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

UA = "salesforce-account-discovery/1.0 (research; contact via repository)"


def rdap(domain, timeout=12):
    """One RDAP lookup via the public bootstrap redirector."""
    url = "https://rdap.org/domain/" + domain
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/rdap+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError,
            ValueError):
        return None


def country_of(doc):
    """Pull a registrant country from an RDAP document, if it declares one.

    vCard addresses are positional arrays; the country is the last element of
    the 'adr' value, and the ISO code may instead sit in the parameters.
    """
    if not isinstance(doc, dict):
        return None, None
    for ent in doc.get("entities") or []:
        roles = [r.lower() for r in (ent.get("roles") or [])]
        if not any(r in roles for r in ("registrant", "administrative", "technical")):
            continue
        vcard = ent.get("vcardArray")
        if not (isinstance(vcard, list) and len(vcard) > 1):
            continue
        for field in vcard[1]:
            if not (isinstance(field, list) and len(field) >= 4):
                continue
            if field[0] != "adr":
                continue
            params = field[1] if isinstance(field[1], dict) else {}
            cc = params.get("cc")
            if cc:
                return str(cc).upper()[:2], roles[0]
            val = field[3]
            if isinstance(val, list) and val and val[-1]:
                return str(val[-1]).upper()[:2], roles[0]
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    pool = []
    with open(a.inp, encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.DictReader(fh):
            if r.get("country") == "UNKNOWN" and (r.get("domain") or "").strip():
                pool.append(r["domain"].strip().lower())
    if not pool:
        print("no unplaced domains with a domain name", file=sys.stderr)
        return 1

    random.seed(20261126)
    sample = random.sample(pool, min(a.n, len(pool)))
    print("{:,} unplaced domains; probing {:,}".format(len(pool), len(sample)))

    ok = Counter()
    served = 0
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for dom, doc in zip(sample, ex.map(rdap, sample)):
            if doc is None:
                continue
            served += 1
            cc, role = country_of(doc)
            if cc:
                ok[cc] += 1

    got = sum(ok.values())
    print("\n  RDAP served a record      {:>5,} / {:,}  ({:.0f}%)".format(
        served, len(sample), 100.0 * served / len(sample)))
    print("  of those, gave a country  {:>5,}        ({:.0f}%)".format(
        got, 100.0 * got / max(served, 1)))
    print("  usable share of sample    {:>5,}        ({:.0f}%)".format(
        got, 100.0 * got / len(sample)))

    if ok:
        print("\n  country distribution - a spike in one small country means"
              "\n  registrar addresses, not headquarters:")
        for cc, n in ok.most_common(12):
            print("    {:<4} {:>5,}  {:>5.1f}%".format(cc, n, 100.0 * n / got))
    print("\n  Verdict threshold: below ~15% usable this is not worth building;"
          "\n  a US/CA share wildly above the list's own mix means the codes"
          "\n  are registrar artifacts and must not be trusted as HQ.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
