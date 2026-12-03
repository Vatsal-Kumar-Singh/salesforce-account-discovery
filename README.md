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
| **Confirmed customers** | **115,257** | Every row carries a quotable artifact |
| Detected accounts (DNS) | 89,131 | Caught by the detector. Tier A 37,516 · B 4,097 · C 47,518 |
| HTTP Archive domains | 110,448 | Wappalyzer detections over 24 monthly crawls, rejected products cut |
| Ground truth | 856 | Known Salesforce customers, used to calibrate every layer |

The confirmed list deliberately excludes the SPF-only tier. Its evidence mix:

| Evidence | Count | Chain |
|---|---:|---|
| Salesforce product, sustained 19+ crawls (HTTP Archive) | 24,496 | runtime |
| Salesforce product on page (HTTP Archive) | 23,935 | runtime |
| Pardot tracker on page (HTTP Archive) | 21,109 | runtime |
| Pardot verification published | 20,726 | DNS |
| Org ID published | 15,216 | DNS |
| Salesforce-hosted portal | 5,992 | crawl |
| Salesforce-hosted page (HTTP Archive) | 2,712 | runtime |
| Named by Salesforce | 1,071 | vendor |

**29,598 rows are corroborated by two or more independent sources**, up from
1,463 before HTTP Archive was added. That is the part worth noticing: the
second chain did not only add 48,295 companies, it put independent evidence
behind 28,135 that previously rested on a single DNS record.

The rows are ordered so this is actionable rather than decorative - the
`confidence` column separates all seven levels, so a campaign that needs
self-declared evidence can filter to the DNS and portal tiers and ignore the
rest. The 72,252 companies whose *best* evidence is HTTP Archive are real but
weaker than an Org ID published in a company's own DNS, and the file says so
on every row rather than averaging the distinction away.

The 10M-domain sweep is **complete: 10,000,000 of 10,000,000 scanned**. The
universe is exhausted at this depth, so the confirmed list no longer grows by
scanning further down the same ranked file.

Yield decayed with rank exactly as predicted - the band hit rate fell from
1.06% at 6M to 0.51% at 9M and 0.32% over the final 620k - but throughput did
not: a fresh process held 135-160/s over the stretch where an older one had
decayed to 86/s, so slowdown was a property of the process, not of the domain
list. The last million domains cost about two hours and returned roughly
3,000 detections. See *Yield expectations* before planning a deeper sweep.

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
| `apply_resolved_domains.py` | Replay cached slug→domain resolutions onto a rebuilt list. |
| `make_full_workbook.py` | Every confirmed customer in one sheet, with Region/Country filter columns. |
| `run_sweep_10m.ps1` | Launch a long sweep detached so it survives the shell. |
| `bq_run.py` | Run a BigQuery SQL file to CSV. Prices every query with a free dry run first and refuses anything over `--max-gb`. |
| `ha_ingest.py` | HTTP Archive export → confirmed-list source. Holds the per-product include/exclude decisions and the number behind each. |
| `ha_corroborate.py` | Scores each detected product against the DNS ground truth. This is what caught Audience Studio. |
| `bq_upload.py` | Load a local CSV into BigQuery so the big public tables can be joined against it. |
| `geo_crux.py` | Place companies no registry lists, from the one country their traffic comes from. |
| `geo_rdap_probe.py` | Measures whether RDAP is worth building. It is not - see below. |
| `build_confirmed_list.py` | Merges every source into the confirmed list. Holds the confidence ordering and the Org-ID entity merge. |
| `health_check.py` | Audits the list for over-merge, under-merge, dropped domains and hollow rows. Changes nothing. |
| `geo_classify.py` | Stage 1 of geography: TLD rules (`.ca`, `.gov`, `.edu`). Free and instant. |
| `geo_wikidata.py` | Headquarters from Wikidata P159. |
| `geo_gleif.py` | Registered legal address from the GLEIF LEI bulk file. |
| `run_jurisdiction_sweep.py` | Fetches terms/privacy pages for a governing-law clause. Slow, resumable, last resort. |
| `merge_jurisdiction.py` | Folds the sweep verdicts back into the geography state. |
| `make_leads_workbook.py` | The actionable sheet. `--strict` keeps only self-declared evidence and registry-declared geography. |
| `make_na_workbook.py` | The US/Canada subset, with both evidence chains carried per row. |
| `gen_country_variants.py` | Generates national-domain candidates for the DNS detector. Measured and abandoned - see below. |

```bash
pip install dnspython            # 50x faster DNS; without it you get 8 q/s

python scripts/sfdc_detect.py --domains bt.com accenture.com
python scripts/cc_domain_universe.py --top 2000000 --out universe.txt
python scripts/sfdc_detect.py --file universe.txt --out hits.csv --workers 80 --no-cnames
```

---

## HTTP Archive: a second, independent evidence chain

The DNS sweep sees what a company publishes about itself. HTTP Archive sees
what its homepage actually served to a real browser. Those are different
questions, and the second one is free: the `httparchive.crawl.pages` table on
BigQuery carries a Wappalyzer technology array for ~11.4M origins per crawl,
and BigQuery's sandbox gives 1 TB of query processing a month with no billing
account attached. The whole extraction cost about 45 GB.

**Ask the table which products exist; do not type them from memory.** Pardot
is carried as `Salesforce Marketing Cloud Account Engagement` - 90,442
origins. A hand-written product list would have dropped every one of them
without a word. `sql/01_discover_technologies.sql` exists for that reason.

### Which products count, and the measurement behind it

Each product was scored by restricting to domains where it was the *only*
Salesforce detection **and** the 10M sweep had actually queried that domain,
then asking what share publish Salesforce DNS records of their own. The
control is the base rate: 0.38%, what a random swept domain scores.

| Product | Solo domains | DNS-confirmed | vs base | Verdict |
|---|---:|---:|---:|---|
| Account Engagement (Pardot) | 17,019 | 70.2% | 186x | counted |
| Salesforce (core) | 30,888 | 12.1% | 32x | counted |
| Salesforce Desk | 1,391 | 10.8% | 29x | counted |
| Interaction Studio | 968 | 3.7% | 10x | rejected |
| Audience Studio | 1,530 | 0.5% | **1x** | rejected |
| Marketing Cloud Email Studio | 8 | 0.0% | 0x | rejected |

Commerce Cloud and Service Cloud appear on **zero** domains by themselves, so
they never admit a row on their own evidence - they only label one already
admitted. Heroku is excluded outright: Salesforce-owned, but sold and run
standalone, and the obvious thing a naive "salesforce" filter sweeps up.

**Audience Studio is the find.** 0.5% against a 0.38% base is chance. A
`.krxd.net` beacon gets dropped onto a site by an ad partner or tag manager
with no Salesforce relationship involved, and 1,530 domains would have entered
the list on it alone. This is the SPF tier repeating - cut for matching 1.6%
of a random control - and the only reason it was caught is that the marginal
precision was measured instead of the mechanism being trusted.

**One prior was wrong.** Salesforce Desk looked like a throwaway: Desk.com was
retired in 2018, so a 2026 detection should be an abandoned embed. It scores
29x base, level with core Salesforce. Whatever that rule matches, it lands on
real customers, so it stays.

### What these numbers do and do not say

They measure **agreement with DNS, not precision**. DNS recall among real
customers is only 45-65%, so disagreement can mean DNS is blind rather than
HTTP Archive being wrong. Commerce Cloud is the clear case: it corroborates at
just 3.8%, but the domains are Bata, Currys, Skechers, Michael Kors and Hot
Topic - unmistakable Demandware storefronts, whose fingerprint is Salesforce's
own infrastructure answering a request and cannot be faked or left behind by a
stale embed. Low agreement there marks a DNS blind spot, which makes those
rows more valuable, not less.

So a signal was rejected only when it was **both** unconfirmed **and**
mechanically explainable as something a non-customer can emit. Agreement alone
was never enough to cut one.

### Operational note

The `bq` CLI submits jobs correctly - BigQuery finishes these in 12-25 seconds
- then hangs before returning rows unless the query text is a byte-identical
cache hit. Editing one comment in a `.sql` file misses the cache and the CLI
stops returning anything, which is not a thing to build a pipeline on.
`scripts/bq_run.py` uses the Python client instead and keeps the cost guard.

---

### Tenure: ask every crawl, not one

There are 275 monthly crawls, 2011-06 through 2026-11. Querying one of them
throws away the two things the rest are good for.

Detections flicker - a tag that failed to render on crawl day was there the
month before, and the site did not change. And tenure is a signal in its own
right. Scored the same way as everything else, against the 0.38% base rate:

| Monthly crawls seen in | Domains | DNS-confirmed | vs base |
|---|---:|---:|---:|
| 1 | 5,235 | 19.3% | 51x |
| 2-3 | 6,326 | 20.5% | 54x |
| 4-6 | 8,145 | 23.1% | 61x |
| 7-12 | 14,363 | 22.9% | 61x |
| 13-18 | 12,698 | 25.3% | 67x |
| **19-24** | **63,488** | **38.5%** | **102x** |

Monotonic, and useful at both ends. Above 19 crawls a detection is about twice
as likely to be independently confirmed, which earns those rows their own
confidence tier. Below it, the more important half: **a single sighting still
scores 51x base**, so one-off detections are flickered renders rather than
false positives, and cutting them would discard real customers to tidy up a
number.

A 24-month window estimated at 315 GB and billed **71 GB**. The dry-run figure
is an upper bound that ignores cluster pruning, so it is useless for budgeting;
measuring the ratio on a 3-month slice first (37.71 GB estimated, 8.44 GB
billed) predicted the full run to within 1%. Measure the ratio before
committing to a wide scan.

---

## Yield expectations

Do not extrapolate linearly from a partial sweep. The universe is ordered by
importance, so the head is far richer than the tail:

| Sweep depth | Projected detections | Runtime @ ~147 domains/sec |
|---|---:|---:|
| 200k | ~12,000 | 22 min |
| 1M | ~25,000 | 1.9 h |
| 2M | ~34,000 | 3.8 h |
| 10M | ~71,000 projected / **89,131 actual** | 18.9 h |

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

## Bugs worth knowing about

All of these were found by measurement, and every one of them failed
*quietly* - a smaller number, never an error:

1. **`mcsv.net` is Mailchimp, not Salesforce.** It was in the original
   fingerprint list and accounted for 57% of all control-group hits — roughly
   24,000 false rows per million domains swept.
2. **`\bpardot\b` never matches `pardot954623=`** (no word boundary before a
   digit). That silently discarded the single best signal in the stack.
3. **A Wikidata HQ table that was only a slice.** Rebuilding against it
   produced *fewer* North American companies than the previous, smaller
   list - which real data cannot do. It had no entry for `fedex.com`,
   `nvidia.com` or `reddit.com`. Both tables are now cached in `data/`.
4. **Slug-only rows lost their domains on every rebuild.** `resolve_slugs.py`
   is far too slow to re-run, so its output was cached - but nothing read the
   cache back, leaving 5,953 companies unlocatable rather than unlocated.
5. **`RobotFileParser.read()` has no timeout.** A host that accepts the
   connection and then says nothing blocks its thread forever, and robots is
   checked before every fetch. In a 24-thread pool that is fatal, not slow:
   the sweep did under 50 domains in 85 minutes while still burning CPU and
   looking alive.
6. **`--resume` only remembered successes.** Undecided domains were re-crawled
   on every resume, so a restart spent most of its time re-confirming that
   sites with no governing-law clause still have none.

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

---

## Geography: which of them are North American

A second, independent question: of the confirmed customers, which are
headquartered in the US or Canada. Current answer: **38,999** (35,807 US,
3,192 Canada).

Read that number with its split, because the two halves are not equally
solid: **16,202 carry a registry-declared country** (`geo_confidence = high`
- a ccTLD, Wikidata P159, the GLEIF legal address, or a governing-law
clause), and **22,797 were placed by CrUX traffic** (`medium`). The second
group is an inference and roughly one in eleven of its US rows may be wrong.
Filter on `geo_confidence` when a campaign needs certainty rather than
reach.

### The mistake worth not repeating

Four web-scraping approaches were built and measured against 20 companies with
verified headquarters. **All of them found offices, not headquarters.**

| Approach | Decided | Correct | Wrong |
|---|---:|---:|---:|
| Address / postal-code matching | 9/20 | 44% | 5 |
| + governing law, + Impressum | 5/20 | 80% | 1 |
| + footer-link following | 4/20 | 50% | 2 |
| Governing law only | 2/20 | 100% | 0 |

Stripe resolved to Singapore. Atlassian to San Francisco. Spotify to Toronto.
Every one a real address on a real page, and every one wrong, because a
multinational publishes every office it has and the HTML never says which is
home. The strongest-*looking* signals were the most misleading.

One bug deserves its own line: **a Canadian postal-code regex also matches hex
colour codes.** `E0E0E0` is a valid `A1A1A1` shape, so companies were being
tagged Canadian based on their stylesheets.

### What actually works

Registries record a *declared* headquarters, which is the distinction scraping
could never make.

Counts below are North American rows each source decided, in cascade order -
every stage only sees what the previous one left undecided.

| Source | US | CA | Notes |
|---|---:|---:|---|
| **TLD rules** | 501 | 456 | `.edu`/`.gov`/`.mil`/`.us` are US-administered; `.ca` is Canada; any other ccTLD rules NA out |
| **Wikidata P159** | 2,548 | 184 | Literally "headquarters location". 100% correct on the ground-truth set |
| **GLEIF LEI registry** | 1,064 | 111 | Registered legal address for 3.5M entities. Reaches the mid-market Wikidata misses |
| **Jurisdiction scrape** | 3,306 | 121 | Governing-law clause in the terms. 23% verdict rate over 23,866 domains |

Canada leans on its ccTLD far harder than the US does: `.ca` is in real use,
`.us` is not, so the US side rests mostly on the other three.

**The cascade's centre of gravity moved as the list grew.** On the 24k list
Wikidata was the largest single source; on this 42k one the jurisdiction
scrape is, and the gap keeps widening. Measured over the last 4,649 companies
added, Wikidata contributed 23 further US rows and GLEIF 81, while the scrape
contributed 317. Wikidata's coverage has fallen from 11.3% of rows to 6.5%.

That is not a regression, it is the long tail arriving. The newest detections
sit deeper in the Common Crawl ranking, and a company too small for a Wikidata
entry or an LEI will still publish a governing-law clause in its terms.
Registry coverage is a fixed pool that thins as a list lengthens; scraped
legal text scales with the list itself. Any further growth here comes from
the scrape.

The sources turned out to be complementary rather than redundant: Wikidata
covers notable organisations, GLEIF covers the long tail, and they disagree
almost never.

### Ordering matters

Registry verdicts always beat scraped ones, and any company resolving to two
or more countries is reported `AMBIGUOUS_MULTI` rather than guessed. That
conflict rule is what took precision from 44% to 100%.

### Placing the companies no registry lists

After TLD, Wikidata and GLEIF, ~67k confirmed customers still had no country.
They are not foreign and not fake - they are small. A company too minor to
appear in Wikidata, hold an LEI or publish a governing-law clause is invisible
to every source the cascade had.

**RDAP was the obvious next idea and it is dead.** A 200-domain probe:
17% of domains returned a record at all, and **0% of those carried a country**.
GDPR redaction has gutted it. Four minutes to establish, via
`geo_rdap_probe.py`, which is why that script exists rather than a day of
plumbing.

**What worked was CrUX.** The Chrome UX Report publishes which countries an
origin receives real Chrome traffic from. That is *not* a headquarters - a
multinational has users everywhere, the same trap that resolved Stripe to
Singapore. But an origin with measurable traffic in exactly **one** country is
a different object, and for small businesses the audience and the company sit
in the same place.

Scored against rows Wikidata and GLEIF had already settled:

| | Compared | Agreed |
|---|---:|---:|
| single-country origins | 7,536 | **97.0%** |
| multi-country origins | 8,092 | 34.1% |

The strict rule earns registry-grade precision; the loose one is a coin flip.
Multi-country origins are discarded rather than resolved to their biggest
market - the same choice that took geography precision from 44% to 100%.

**The headline number was then checked for the obvious artifact.** A signal
that simply answered "US" to everything would score well on a US-heavy test
set and mislabel every small foreign company. Broken out by what the registry
said:

| Registry says | Compared | CrUX US | CrUX CA | CrUX other |
|---|---:|---:|---:|---:|
| NOT_NA | 16,750 | 618 | 23 | **16,109 (96.2%)** |
| US | 6,668 | **6,510 (97.6%)** | 18 | 140 |
| CA | 868 | 57 | **800 (92.2%)** | 11 |

Not degenerate: it keeps 96% of non-North-American companies out, and the test
set was 69% non-NA, so the 97% headline was if anything understated. Reading
down the verdict column instead, **US calls are 90.6% precise** - the weakest
of the three, because 618 non-NA companies have a mostly-American audience. So
roughly one in eleven CrUX-placed US rows may be wrong. Those rows carry
`geo_confidence = medium` and an evidence string naming CrUX, so they are
filterable rather than silently mixed in with registry verdicts.

The stage runs after every registry - a declared headquarters outranks an
inference from traffic - but before the jurisdiction crawl, purely because it
is free and instant and leaves the crawl far less to fetch.

### Dead ends, measured

- **RDAP / WHOIS registrant country** — 0 of 21 that answered carried a
  country. Registrars now redact globally, not just under GDPR.
- **Portal-page probing** — the external links are CDN and analytics hosts;
  the `lang` attribute is Salesforce's own `en-US` default.
- **IP geolocation** — never attempted. It reports where Cloudflare terminates
  the connection, which on this list is confidently wrong.
- **SEC EDGAR** — 4% name-match rate, and includes foreign filers (Komatsu,
  Shiseido), so each hit needs a second call to be usable.

### A prediction that did not hold

Going into the crawl over the HTTP Archive rows, the expectation was that the
UNKNOWN share would rise: those companies skew smaller and less
well-registered, so more of them should appear in no registry at all. It fell
slightly instead - 47.8% unknown at 43,005 companies, 45.7% at 91,300 - and
the jurisdiction crawl's decision rate went *up*, from 16% to a steady 19-20%
across 20,493 domains. Scraped legal text scales with the list in a way
registry coverage does not, and the effect was larger than the dilution from
smaller companies. Worth remembering before sizing the next pass off an
intuition about who is in the registries.

### Honest limit

**38,999 is a floor, not a count.** 30,352 companies have no country yet:
28,939 have a domain but appear in no registry, have no single-country traffic
signature and publish no governing-law clause, and 1,413 never resolved to a
domain at all. A further 3,181 resolve
to two or more countries and are reported `AMBIGUOUS_MULTI` rather than
guessed - RBC, for instance, ties across CA, DE and US in Wikidata. Absence from the North America file does not mean a company is
outside North America.

Run in this order. Each stage only looks at rows the one before it left
`UNKNOWN`, so the slow network stages face a shrinking set - which is the whole
reason the free registry lookups come first.

```bash
# the list itself
python scripts/build_confirmed_list.py          # all sources -> confirmed_salesforce_companies.csv
python scripts/health_check.py --confirmed data/confirmed_salesforce_companies.csv     --detections data/detected_accounts.csv --ha data/ha_salesforce_origins.csv

# geography, cheapest first
python scripts/apply_resolved_domains.py --in confirmed.csv --cache _slugs_resolved.json --out r.csv
python scripts/geo_classify.py --in r.csv --out geo1.csv --stage 1          # TLD rules
python scripts/geo_wikidata.py --in geo1.csv --out geo2.csv --hq wd_hq.csv --country wd_country.csv
python scripts/geo_gleif.py --zip gleif_lei2.zip --in geo2.csv --out geo3.csv
python scripts/geo_crux.py --in geo3.csv --crux _crux_verdicts.csv --out geo4.csv
python scripts/run_jurisdiction_sweep.py --in geo4.csv --out jur.csv --workers 24 --resume
python scripts/merge_jurisdiction.py --geo geo4.csv --sweep jur.csv --out data/geo_complete.csv

# deliverables
python scripts/make_leads_workbook.py --in data/geo_complete.csv --out Salesforce-Leads.xlsx
python scripts/make_leads_workbook.py --in data/geo_complete.csv --strict     --out Salesforce-Leads-HighConfidence.xlsx
python scripts/make_full_workbook.py --in data/geo_complete.csv --out All-Salesforce-Customers.xlsx
python scripts/make_na_workbook.py   --in data/geo_complete.csv --out North-America.xlsx
```

Only `confirmed_salesforce_companies.csv` and `geo_complete.csv` are versioned.
The `geo1..geo4` stages are each a 35MB copy of the same rows with one more
column filled in, so they are gitignored and rebuilt rather than stored.
