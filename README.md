# Salesforce Account Discovery

Find companies that run Salesforce, using only free public sources — no vendor,
no API keys, no login. Every row carries evidence you can quote.

Salesforce is back-office, so unlike HubSpot or Marketo it leaves almost no
trace on a company's marketing site. That single fact invalidates most of the
obvious approaches and is why this repo exists: every source here was
**live-tested and measured**, and the ones that don't work are documented as
loudly as the ones that do.

---

## What's in hand

| | Count | What it is |
|---|---:|---|
| **Detected accounts** | **15,422** | Caught by the detector. Tier A 6,786 · B 776 · C 8,163 |
| Named orgs | 8,267 | From public documents; names, not yet resolved to domains |
| Ground truth | 856 | Known Salesforce customers, used to calibrate every layer |

The 10M-domain sweep that produced the detections is **~3.6% complete**
(360k scanned). See *Yield expectations* before extrapolating that number.

---

## The signal that matters

Companies publish their own Salesforce Org ID in public DNS as a domain
verification record:

```
bt.com          TXT   00D30000000nxrL
accenture.com   TXT   00D4P000000i2Tx
fedex.com       TXT   00Dao00001QLt8g   (+22 more — a 23-org estate)
```

This is **self-declared, not inferred**. Precision is effectively 100%, it
costs one DNS lookup, and the Org ID doubles as a durable join key. The count
of distinct Org IDs is a free proxy for estate size.

A Pardot verification record (`pardot954623=…`) is equally strong and slightly
more common — measured 11.1% recall vs 6.3%, and it did not fire once across
500 random control domains.

---

## Measured performance

Against 856 confirmed Salesforce customers, with a 500-domain random control:

| Layer | Recall | Control base rate | Lift |
|---|---:|---:|---:|
| Pardot verify TXT | 11.1% | **0.0%** | no false fires in 500 |
| Web markup (`/support`, `/contact`) | 11.3% | 0.3% | 38× |
| Tracker CNAME | 7.5% | 0.2% | 37× |
| Org ID TXT | 6.3% | 0.2% | 31× |
| SPF includes | 27.1% | 1.6% | 17× |
| GDPR sub-processor page | 1.0% general / 21% SaaS | 0.0% | no false fires |
| **All layers** | **33.3%** | **2.0%** | **17×** |

Recall tracks web prominence, not company size — flat at ~50% for anything
ranked in the top 1M, halving for companies too obscure to rank at all.

---

## Scripts

| Script | Purpose |
|---|---|
| `sfdc_detect.py` | The detector. DNS + optional web markup + GDPR sub-processor. Resumable, crash-safe. |
| `cc_domain_universe.py` | Build a ranked domain universe of any size from Common Crawl's web graph. Free, no auth. |
| `cc_experience_cloud.py` | Harvest named org slugs from Salesforce Experience Cloud portals in Common Crawl. |
| `ats_detect.py` | Salesforce signal from public job postings (Workday/Greenhouse/Lever/Ashby). |
| `calibrate.py` | Per-layer recall/precision against a ground-truth set. |
| `resolve_slugs.py` | Company name/slug → verified domain. |
| `run_sweep_10m.ps1` | Launch a long sweep detached so it survives the shell. |

```bash
pip install dnspython            # 50x faster DNS; without it you get 8 q/s

python scripts/sfdc_detect.py --domains bt.com accenture.com
python scripts/cc_domain_universe.py --top 2000000 --out universe.txt
python scripts/sfdc_detect.py --file universe.txt --out hits.csv --workers 80 --no-cnames
```

---

## Yield expectations

Do not extrapolate linearly from a partial sweep. The universe is ordered by
importance, so the head is far richer than the tail:

| Sweep depth | Projected detections | Runtime @ ~147 domains/sec |
|---|---:|---:|
| 200k | ~12,000 | 22 min |
| 1M | ~25,000 | 1.9 h |
| 2M | ~34,000 | 3.8 h |
| 10M | ~71,000 | 18.9 h |

Hit rate runs 16% at rank 10k, 1.8% at rank 1M, and well under 1% past 5M.
The fitted decay (`rate ≈ 7.2 × rank^-0.54`) independently reproduces the
1.8% measured on a Tranco sample — two unrelated measurements agreeing.

---

## What does NOT work

Documented so nobody rebuilds them:

- **Certificate Transparency** — Salesforce covers every customer My Domain
  with one wildcard cert, so customer hostnames are never logged. 246 labels
  found, 245 of them Salesforce's own infrastructure.
- **CT subdomain → CNAME sweep** — 0 lift on 18 domains. The 12-prefix guess
  already catches anyone who has a tracker.
- **Google dorking** — 0–3 results for `inurl:` queries. Common Crawl's URL
  index is the working replacement.
- **Trailblazer / certification profiles** — every data path is auth-walled.
- **Common Crawl WAT content scan** — petabyte scale for ~5% lift.

---

## Two bugs worth knowing about

Both were found by measurement and both would have quietly poisoned the data:

1. **`mcsv.net` is Mailchimp, not Salesforce.** It was in the original
   fingerprint list and accounted for 57% of all control-group hits — roughly
   24,000 false rows per million domains swept.
2. **`\bpardot\b` never matches `pardot954623=`** (no word boundary before a
   digit). That silently discarded the single best signal in the stack.

---

## Honest limits

"Every company that uses Salesforce" is not achievable — not by this, and not
by the paid vendors either. Against ~150,000 customers worldwide, a realistic
free ceiling is **150k–200k candidate domains** across all layers, with a
Tier A core in the tens of thousands.

The pool is also not the same *set* as Salesforce's customer base: it skews to
web-visible organisations, so it includes customers you cannot sell to and
misses private companies with no web footprint.

What it does have, that a bigger bought list does not, is a verifiable
artifact on every row — an Org ID, a contract number, a portal URL, a job
posting. That evidence is what makes the outbound land.

Full methodology, including the vendor teardown (how BuiltWith, HG Insights
and ZoomInfo actually source this) and every calibration run, is in
[`docs/FINDINGS.md`](docs/FINDINGS.md).
