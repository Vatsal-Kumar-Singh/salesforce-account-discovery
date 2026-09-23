# Salesforce Account Discovery — Validated Source Stack

**Supersedes:** `salesforce-list-handoff.md`
**Method:** every source in the original handoff was live-tested on 2026-09-16. Nothing below is theoretical.
**Verdict:** the strategy (scored pool, not "the list") is right. The *source ranking* is substantially wrong — the two paths ranked #1 and #4 by expected yield produce almost nothing, and the single best free signal wasn't in the doc at all.

---

## 1. Headline: your #1 path yields ~zero

The handoff says Certificate Transparency is "the best free global signal," expects "tens of thousands of distinct org slugs," and calls it the "fastest path to thousands of Tier A/B accounts. Prove the concept here in a day."

I ran it. Here is what `crt.sh` actually returns for `%.my.salesforce.com`:

| | count |
|---|---|
| Certificate rows (non-expired) | 4,781 |
| Distinct hostname labels | 246 |
| …that are Salesforce's own instance names (`cs1`…`cs137`, `na*`, `eu*`) | **230** |
| …that are Salesforce's own properties (`trials`, `develop`, `scratch`, `ideaexchange`, `tryforfree`…) | **15** |
| …that could plausibly be a customer | **1** (`bt`) |

`%.sandbox.my.salesforce.com`: 3,341 rows → 43 distinct labels, every one a random hash (`sfdc-ei37dk`, `sfdc-3d0u2f`) or instance code. **Zero customer names.**

The reason is one line in the data: the bare wildcard **`*.my.salesforce.com` is present in CT**. Salesforce covers every customer My Domain with a single wildcard certificate, so individual customer org hostnames are *never* logged. This is structural, not a crawl gap. No amount of tailing CT logs fixes it.

**CT logs are a verification tool, not a discovery tool.** They only help on *customer-owned* domains (an Experience Cloud portal on `community.acme.com`), and to find those you must already know `acme.com` — which means CT tells you nothing you didn't have.

Also dead:
- **Certspotter free tier** — hard 10-second query timeout, fails on any high-volume domain. Not a usable fallback.
- **`psql -h crt.sh -p 5432`** — port unreachable from your network. Use the HTTPS JSON API (`?output=json`), which does work: 4,781 rows in 19s.

### Path B (Common Crawl) is also mis-specified

The CDX index is a **URL index**. It answers "was this URL crawled," not "which pages embed Salesforce." Querying `*.force.com` on the August 2026 crawl returns 2 blocks — essentially nothing, because Salesforce-hosted pages are login-gated and barely crawled.

Finding sites that *embed* Web-to-Lead or Pardot requires scanning **WAT files** — a petabyte-scale job, not the "query the CDX index" one-liner in the doc. Given the measured payoff below (~5%), it is not worth it.

---

## 2. The signal the doc missed — and it's the best one

Salesforce's domain-verification TXT record embeds the customer's own **15-character Org ID**:

```
bt.com          TXT   00D30000000nxrL
accenture.com   TXT   00D4P000000i2Tx
stripe.com      TXT   00D50000000JV6w
fedex.com       TXT   00Dao00001QLt8g
siemens.com     TXT   00D7Q000000J8E4
delta.com       TXT   00DWC00000BORwx
okta.com        TXT   00D3R0000008ix8
servicenow.com  TXT   00D0Y000000YH5k
```

This is **self-declared by the customer**, in public DNS, one query per domain. It is not inference — it is the company publishing its Salesforce org identifier. Precision is effectively 100%, and the Org ID itself is a durable join key (`nationwide.com` publishes two — evidence of a multi-org estate, which is a qualification signal on its own).

It comes from the open-source Wappalyzer fingerprint set (`enthec/webappanalyzer`), rule `dns.TXT: ^00D[A-Za-z0-9]{12}=` — free, and the same ruleset HTTP Archive uses.

### Measured detection rates

Tested against 40 large enterprises, DNS only, no crawling:

| Layer | Recall | Precision | Cost |
|---|---|---|---|
| **DNS** (Org-ID TXT + SPF + tracker CNAME) | **45%** (18/40) | ~100% | 1–13 queries/domain |
| Homepage markup, on DNS misses | +5% (1/22) | high | 1 fetch |
| Inner pages (`/contact`, `/support`, `/help`), on remaining misses | +6% (1/18) | high | up to 7 fetches |

The 22 DNS misses include HubSpot, MongoDB, Figma, Databricks, Workday and Shopify — several are Salesforce *competitors* or known non-users, so true recall against "actually runs Salesforce" is likely 55–65%, not 45%.

**The important consequence:** web crawling is nearly worthless here (+5–6% for 7× the requests). Your handoff's instinct — "Salesforce leaves no trace on a company's marketing website" — is correct and now quantified. That is also why BuiltWith/Wappalyzer-style technographics are weak on Salesforce, and why the paid vendor that actually works (TheirStack) reads **job postings** instead of crawling.

The one web pattern that does pay: **support/help portals on Experience Cloud**. DocuSign was invisible in DNS and on its homepage, but `docusign.com/support` exposes `/s/sfsites/` + `service.force.com`.

### Throughput reality check

The doc claims "1M domains is achievable in hours on one box." Measured:

| Method | Rate | 1M domains × 1 record | × 5 records |
|---|---|---|---|
| Public DoH (`dns.google`) | 8 q/s | 33 h | 168 h |
| `dnspython` async UDP, resolver pool | ~400–1500 q/s | 0.2–0.7 h | 1–3.5 h |

"Hours" is only true with `dnspython` over UDP against a rotating resolver pool. It is **not installed on your box** — `pip install dnspython` is a prerequisite, not a nicety.

---

## 3. Job postings are the real discovery engine — promote to Path #1

Salesforce is back-office, so the people who touch it show up in hiring long before anything shows up in DNS or HTML. Measured on public Greenhouse boards:

| Company | Jobs | JDs mentioning Salesforce/SFDC | Rate |
|---|---|---|---|
| Cloudflare | 359 | 77 | 21% |
| GitLab | 221 | 29 | 13% |
| Stripe | 649 | 39 | 6% |
| Airbnb | 161 | 20 | 12% |
| Databricks | 880 | 74 | 8% |
| Figma | 154 | 10 | 6% |

**Critical implementation detail: `SF_in_title = 0` for all six.** Not one company had "Salesforce" in a job *title*. Matching titles finds nothing — you must fetch and search full JD bodies (`?content=true` on Greenhouse). The handoff's Path E says "keyword-match Salesforce, SFDC…" without specifying this, and title-only matching is the natural default.

### The two-part unlock

**(a) Enumerate tenants from Common Crawl CDX.** This *is* the right use of a URL index, and it's what the doc should have pointed Path B at:

| Pattern (CC-MAIN-2026-34) | Pages | Distinct slugs on page 0 |
|---|---|---|
| `*.myworkdayjobs.com/*` | 5 | **213 enterprise tenants** (3m, aig, amgen, activision, aep, americanredcross…) |
| `boards.greenhouse.io/*` | 2 | 322 |
| `jobs.ashbyhq.com/*` | 2 | — |
| `apply.workable.com/*` | 1 | — |

Repeat across ~20 recent crawls to build a tenant universe in the thousands to low tens of thousands.

**(b) Query each tenant's public API.** All unauthenticated and free:

```
Workday (enterprise)  POST https://<t>.wd<N>.myworkdayjobs.com/wday/cxs/<t>/<site>/jobs
                           {"appliedFacets":{},"limit":20,"offset":0,"searchText":"Salesforce"}
Greenhouse            GET  https://boards-api.greenhouse.io/v1/boards/<slug>/jobs?content=true
SmartRecruiters       GET  https://api.smartrecruiters.com/v1/companies/<slug>/postings
Ashby                 POST https://api.ashbyhq.com/posting-api/job-board/<slug>
```

**Workday is the prize.** It's where large enterprises — the actual Salesforce buyers — post, and its API has a server-side `searchText` parameter. That means **one HTTP request per company** returns the Salesforce job count. Verified: NVIDIA returns `total: 18`, including "Senior Salesforce CPQ Developer". Greenhouse/Lever/Ashby skew startup/tech and need a full board download plus local grep.

### Job titles worth matching (you asked specifically)

Tiered by what they prove:

- **Proves a live org, deep footprint:** Salesforce Administrator · Salesforce Developer · Salesforce Technical Architect · Apex Developer · LWC Developer · CPQ Developer/Analyst · Salesforce Release/DevOps Engineer
- **Proves a live org, business side:** Revenue Operations · Sales Operations · Marketing Operations · CRM Manager · Deal Desk · Sales Systems Analyst
- **Proves a specific cloud:** Pardot/Marketing Cloud Specialist · Service Cloud Consultant · Field Service · Commerce Cloud Developer
- **Proves industry cloud (very high value — see §5):** Veeva CRM · nCino · Vlocity/Industries · Salesforce Health Cloud · Financial Services Cloud
- **Body-text keywords:** `Salesforce`, `SFDC`, `Apex`, `SOQL`, `Visualforce`, `Lightning Web Components`, `Sales Cloud`, `Service Cloud`, `Pardot`, `Marketing Cloud`, `MuleSoft`, `Tableau CRM`, `Einstein`

Volume and seniority are your depth proxy: 3 admin reqs ≫ one JD footer mention. An architect req implies a large, customised estate.

---

## 4. Public documents — all confirmed live

| Source | Status | Notes |
|---|---|---|
| **USAspending** `POST /api/v2/search/spending_by_award/` | ✅ no key | The Carahsoft trick is real. Found `CARAHSOFT TECHNOLOGY CORP` / "SALESFORCE COMMERCIAL SOFTWARE LICENSES" at **$8,874,476**, plus DoD direct buys. Returns named buyer, agency, amount, date. |
| **SEC EDGAR FTS** `https://efts.sec.gov/LATEST/search-index?q=...` | ✅ no key | 101 filings match `"Salesforce Service Cloud"`; 3,188 match `"Salesforce"` in 10-Ks. Returns CIK, company, form, date. |
| **EU TED** `POST https://api.ted.europa.eu/v3/notices/search` | ✅ no key | Query `FT~"salesforce"`. Returns buyer name + notice. |
| **UK Contracts Finder OCDS** | ⚠️ 200 OK | Endpoint live, but my `keyword=` param didn't filter — results came back unrelated. Needs the correct search parameter before use. |
| **Salesforce customer stories** `salesforce.com/customer-stories/` | ✅ | Clean named customers, one per URL: `cvs-health`, `fedex`, `engie`, `caixabank`, `goodyear`, `crocs`, `formula-one`, `finnair`, `ge-appliances`… Scrape the index + regional variants (`/ap/`, `/eu/`). Cross-validated: FedEx appears here *and* publishes an Org ID in DNS. |
| **Tranco top-1M** | ✅ | 9.7 MB zip, downloads fine. Your domain universe for the DNS sweep. |
| **HTTP Archive on BigQuery** | ✅ 1 TB/mo free | `httparchive.crawl.pages`, `technologies` field. Free Wappalyzer detections across millions of origins. Note the 2024 schema change — the old `httparchive.technologies.*` tables are gone. |
| **Wappalyzer fingerprints** `enthec/webappanalyzer` | ✅ open source | Exact regexes for 9 Salesforce products — see §6. Don't hand-roll these. |

Not tested, still worth a pass: AppExchange listing reviews (reviewer company is shown), Salesforce consulting-partner sites (client logos are a fast Tier A harvest), Dreamforce/World Tour speaker and sponsor lists, Trailblazer Community public profiles.

---

## 5. "Industry mandates" — the highest-intent segment you have

You asked whether any industry effectively mandates Salesforce. Three industry clouds are built *on* Salesforce, so hiring for them is proof of a Salesforce org:

- **Veeva CRM** → pharma / life sciences
- **nCino** → banking
- **Vlocity / Salesforce Industries** → comms, utilities, insurance, public sector

And one of them just became a timing play. **Veeva is leaving Salesforce.** Veeva did not renew its platform agreement; Veeva CRM on Salesforce infrastructure is supported only until **September 2030**, and every customer must move to either Veeva Vault CRM or Salesforce Life Sciences Cloud. Advisors are already pushing clients to start in 2026–27 rather than 2028.

That gives you a segment that is simultaneously:
- **enumerable** — Veeva publishes customers/case studies; "Veeva CRM" in a JD is an unambiguous marker
- **certain** — every one of them is a Salesforce customer *today*
- **time-boxed** — a forced platform decision with a public deadline
- **budgeted** — migration money, not discretionary spend

If you need one wedge to test messaging before ICP is defined, this is it.

---

## 6. Detection fingerprints, corrected

From the open Wappalyzer ruleset — these are the real, maintained regexes:

| Product | Signal |
|---|---|
| **Salesforce (core)** | DNS TXT `^00D[A-Za-z0-9]{12}=` · TXT `salesforce\.com` · cookie `com.salesforce` · JS `SFDCApp`, `SFDCPage`, `SFDCSessionVars` |
| **Service Cloud** | JS `embedded_svc` · script `service\.force\.com` |
| **Experience Cloud** | `/s/sfsites/auraFW/` · meta `salesforce-community` · JS `lwcRuntimeFlags` |
| **Commerce Cloud (Demandware)** | header `Server: Demandware eCommerce Server` · cookies `dwsid`, `dw_dnt` · script `/demandware\.static/` · URL `/on/demandware.store/` |
| **MC Account Engagement (Pardot)** | JS `piAId`, `piCId`, `piHostname` · headers `X-Pardot-LB`, `X-Pardot-Route` · DNS TXT `pardot` |
| **MC Email Studio** | links to `.exacttarget.com/` · CSP header containing `.exacttarget.com/` |
| **Audience Studio** | `.krxd.net` |
| **Interaction Studio** | `cdn.evgnet.com`, JS `Evergage` |
| **Web-to-Lead** | form action `webto.salesforce.com/servlet/servlet.WebToLead` · hidden input `oid=00D…` |

Two corrections to the handoff's fingerprint list: **Commerce Cloud / Demandware was missing entirely** (it's the most visible Salesforce product on the public web — every SFCC retail storefront exposes `dwsid` and `/demandware.static/`), and the `*.my.salesforce.com` hostname patterns should be dropped from *discovery* for the reason in §1.

---

## 7. Corrected build order

| # | Path | Why here | Effort |
|---|---|---|---|
| 1 | **DNS sweep of Tranco 1M** (`sfdc_detect.py`) | 45%+ recall, ~100% precision, Tier A Org IDs, 1–3 h with dnspython | ½ day |
| 2 | **CDX → ATS tenant enumeration → Workday/Greenhouse APIs** | Only way to see back-office Salesforce; enterprise coverage; one request per Workday tenant | 2–3 days |
| 3 | **Public docs**: USAspending + EDGAR + TED + salesforce.com/customer-stories | Named, quotable, auditable; validates layers 1–2 | 1 day |
| 4 | **HTTP Archive BigQuery** | Free breadth for Commerce Cloud / Pardot / Experience Cloud; free 1 TB/mo | 1 day |
| 5 | **Targeted HTTP crawl** of layer-1 misses, `/support` + `/contact` only | +5–6% only — do it last, or skip | 1 day |
| ~~6~~ | ~~crt.sh / Certificate Transparency~~ | **Cut.** §1 | — |
| ~~7~~ | ~~Common Crawl WAT content scan~~ | **Cut.** Petabyte scan for ~5% lift | — |

**Revised first milestone.** The handoff targets "10–25k domains at Tier A/B in a week." From layer 1 alone, at the measured 45% rate on a business-domain subset of Tranco 1M, 10–25k Tier A/B is realistic — but the mix changes: Tier A will be dominated by Org-ID-in-DNS rather than case studies, and Tier B by SPF/CNAME rather than CT.

### Architecture

```
CC CDX (ATS tenant enum) ─┐
Tranco 1M ────────────────┼─> domain / tenant universe
salesforce.com stories ───┤
USAspending · EDGAR · TED ┘
            │
            ├─ layer 1: DNS (Org-ID TXT, SPF, tracker CNAME)      ← primary
            ├─ layer 2: ATS API, searchText="Salesforce"          ← primary
            ├─ layer 3: public-doc name match                     ← Tier A confirm
            └─ layer 4: targeted HTTP on /support, /contact       ← marginal
            │
   normalize (tldextract + PSL) → dedupe on registrable domain
            │
   score → Tier A (Org ID or named doc) / B (≥40 technical) / C (jobs only)
            │
   exclude: Salesforce-owned, SIs/resellers/agencies, staffing, sandboxes, parked
            │
   salesforce_accounts.csv  (+ org_id, evidence_url, captured_at)
```

Scoring in `sfdc_detect.py` is weighted to measured precision, not guesswork: Org ID 60 · Web-to-Lead 45 · tracker CNAME 40 · Experience/Service/Commerce Cloud 40 · SPF 30–35 · soft markup 15–25. Tier A requires a self-declared Org ID or a named public document.

**Keep the handoff's §5 (firmographic enrichment), §6 (activation), §7 (compliance) as written** — they're sound and unaffected. One addition to §7: everything above is public API or public DNS, no page scraping at all in layers 1–3, which materially reduces your ToS surface versus the original plan.

---

## 8. What's shipped

**`sfdc_detect.py`** (same folder) — runnable now, no dependencies beyond stdlib.

```bash
python sfdc_detect.py --domains bt.com accenture.com fedex.com --out hits.csv
python sfdc_detect.py --file tranco_1m.txt --out pool.csv --workers 60
```

Smoke test, 8 domains:
```
checked 8  |  detected 5 (62%)  |  tier A: 5
[A] nationwide.com  100  ORG_ID_TXT=00DG0000000kZdU; CNAME_MARKETING=...cp-sap.sfmc-content.com
[A] accenture.com    60  ORG_ID_TXT=00D4P000000i2Tx
[A] bt.com           60  ORG_ID_TXT=00D30000000nxrL
[A] fedex.com        60  ORG_ID_TXT=00Dao00001QLt8g
[A] stripe.com       60  ORG_ID_TXT=00D50000000JV6w
```

Before the 1M run: `pip install dnspython` (33 h → ~1 h).

---

## 9. Two things to be honest about

**"Every company that uses Salesforce" is not achievable, by anyone.** With ~150k+ Salesforce customers worldwide and a measured ~55–65% technical detection ceiling, a free pipeline gets you a large, evidence-backed, auditable pool — not a census. Paid vendors don't have the census either; they have a bigger pool with worse evidence. Your advantage is that every row carries a verifiable artifact (an Org ID, a contract number, a job URL), which is exactly what makes the outbound land.

**The activation gap in your §6 is still the real risk.** A company list is not an audience. LinkedIn Matched Audiences needs ~300 matched companies and takes domains directly — that is the only free-ish activation path for this asset. Google/Meta Customer Match need hashed individual emails and will not work from a company list. Budget for contact discovery as a distinct project, not a footnote.

---

# Part II — How the market actually does it

Researched and tested 2026-09-16. Every vendor claim below is sourced from the vendor's own methodology page; every number quoted for a *method* is one I measured.

## 10. The vendor teardown

There are only five detection methods in this market. Every vendor is one or more of them plus a delivery layer.

| Method | Who runs it | What it sees | Salesforce verdict |
|---|---|---|---|
| **Web crawl / fingerprint** | BuiltWith (123k technologies, 100Ms of sites), Wappalyzer, Datanyze, SimilarTech | Script tags, cookies, headers, DNS | **Structurally weak.** Matches my measured +5–6%. |
| **Job-posting NLP** | TheirStack (242M jobs, 325k sources, ~297k/day), PredictLeads, Coresignal, Crustdata, Sumble | Back-office + internal systems | **The method that works.** |
| **Document mining + human verification** | HG Insights (13.2M company URLs, 240M installs, claims 90% accuracy) | Contracts, filings, case studies, "behind the firewall" | **Works. Largely replicable free.** |
| **Contributor network / panel / survey** | ZoomInfo (contributory data, 500M contacts), SalesIntel (2,000+ human researchers) | Private telemetry | **Not replicable.** The genuine moat. |
| **Self-reported / licensed** | Review sites (G2, TrustRadius — HG owns TrustRadius), integration directories, partner disclosures | Voluntary declarations | **Works, underused.** See §11. |

### What they admit in their own words

**ZoomInfo** splits collection into "passive" and "active," and is unusually candid about the limit:

> "Active signals only see front-end technologies. They don't reach backend systems, internal tools, or services running behind authenticated session walls."

Their passive list is the interesting part — *"job postings, employee skill profiles, conference attendee lists, and human-curated research"* — and they use Salesforce administration as the worked example of a posting revealing stack. They claim 300M+ company-technology pairings from **20+ source types**.

**HG Insights** positions explicitly against crawling:

> "HG Insights does not rely solely on web-scraping or digital signatures, which means it can surface behind-the-firewall technology usage that conventional methods miss."

Their method is *document* analysis plus human verification. That is the expensive half of what makes Salesforce data good — and documents are public, which is why §11 matters.

**Crustdata** reports the buyer-side demand signal directly: of teams asking them for technographics, the most common request "was not for a website crawl at all. It was to infer a company's tech stack from its job postings."

### The one conclusion that matters

**Nobody who is good at Salesforce data gets it by crawling websites.** The vendors that lead on back-office CRM either read job postings or mine documents — and both are free. What you *cannot* replicate is ZoomInfo's contributory telemetry and SalesIntel's 2,000 human researchers. Everything else in the commercial stack is reconstructable, which is what Part I set out.

This reframes the build: you are not attempting a scrappy imitation of BuiltWith. You are reproducing the HG Insights method (documents) and the TheirStack method (jobs) — the two that actually see Salesforce.

---

## 11. New methods — tested, with numbers

### 11.1 GDPR sub-processor disclosures — best new find

GDPR Article 28 requires a controller to disclose every third party that processes personal data on its behalf. Companies publish these lists on predictable paths, name **"Salesforce, Inc."** outright, and frequently state the purpose.

Measured across 28 B2B SaaS domains:

| | count |
|---|---|
| Domains exposing a sub-processor page | 13 / 28 |
| ...of those, naming Salesforce | **6 / 13 (46%)** |
| Overall Tier A yield | 6 / 28 (21%) |

Confirmed: Atlassian, Databricks, Datadog, Airtable, Contrast Security, Sitetracker. Evidence strings returned verbatim:

```
databricks.com   "salesforce.com, inc. ... Customer support"
datadoghq.com    "Salesforce, Inc. ... United States ... Customer support"
atlassian.com    "Salesforce, Inc. (Heroku ...)"
```

**Why this is the best addition: Databricks and Datadog were DNS misses.** This layer sees back-office usage that DNS and crawling both miss, it is a *legal filing* rather than an inference, and it often names the product line. It is the free stand-in for HG Insights' document mining.

Caveats: skews toward B2B SaaS and EU-exposed companies — they are the ones with a DPA obligation and a trust page — so it will not help much with private non-EU mid-market. Absence of Salesforce on an *existing* page is a genuine negative signal; store it as one.

**Shipped:** `sfdc_detect.py --subproc`. Tier A, weight 55.

```
[A] databricks.com        55  SUBPROCESSOR_DISCLOSURE=salesforce.com, inc. Customer support
[A] datadoghq.com         55  SUBPROCESSOR_DISCLOSURE=Salesforce, Inc. United States Customer support
[A] contrastsecurity.com  55  SUBPROCESSOR_DISCLOSURE=.../sub-processors-list
```

### 11.2 Salesforce's own sitemaps — 1,421 named customers in one minute

Part I treated public documents as "highest confidence, smallest volume." Wrong on volume. `salesforce.com/sitemap.xml` is a flat sitemap, and there are per-locale copies:

| Sitemap | customer-story URLs |
|---|---|
| `/eu/` | 3,680 |
| `/ap/` | 2,114 |
| `/uk/` | 1,462 |
| `/ca/` · `/de/` · `/fr/` · `/jp/` · `/au/` · `/in/` | 1,329 · 1,239 · 1,196 · 1,001 · 778 · 553 |

Deduped across 16 locales: **1,421 distinct named-customer slugs** — Air India, Air France, Absa Group, Agibank, ALDO, Aiful, Alken-Maes, KparK. Global, not US-only.

**Shipped:** `sf_named_customers.txt`. This is your Tier A seed set, your messaging example bank, and your accuracy benchmark for every other layer.

### 11.3 GitHub code search — real but noisy

`gh api search/code` on your authenticated account:

| Query | Results |
|---|---|
| `my.salesforce.com` | **43,264** |
| `login.salesforce.com instanceUrl` | 3,672 |
| `force.com consumer_key` | 2,944 |

Top hits are Salesforce ecosystem tooling (`restforce`, `ForceCLI`, `salesforcecli/*`), not customer orgs. To make this usable, exclude Salesforce-owned and SF-ecosystem orgs, then keep only `<slug>.my.salesforce.com` hostnames in config/env files under corporate GitHub orgs. Worth a day for a few hundred high-confidence hits with a hard artifact (repo URL + line number). Not a primary layer.

### 11.4 Vendor free tiers as an oracle

Several vendors publish free pages listing companies for SEO — useful for spot-checking:

| Source | Status |
|---|---|
| `enlyft.com/tech/products/salesforce-crm` | 200 — sample companies + firmographic splits |
| `webtechsurvey.com/technology/salesforce` | 200 |
| `sumble.com/tech/salesforce` | 200 — job-posting based |
| BuiltWith free API | Works, needs a free key (`API Key is incorrect` without one) |
| `trends.builtwith.com` | 202 — Cloudflare challenge |

Use these to **validate** your pool, not to build it. Scraping a vendor's list wholesale is both a ToS problem and an accuracy problem — you would inherit their crawler bias, which §10 says is the wrong bias for Salesforce.

### 11.5 Other signals worth adding

- **Marketing Cloud sending domains** — ZoomInfo calls this "email-domain fingerprinting." Beyond the SPF check, look for `click.*`, `e.*`, `email.*` CNAME'd to `exct.net` / `mcsv.net` / `sfmc-content.com`. Partly in the detector already; widen the prefix list.
- **Conference attendee/speaker lists** — ZoomInfo names these explicitly. Dreamforce runs **Sep 15–17, 2026** (this week). Session catalogue, sponsor and speaker lists are public and name customer companies *with the individual and their role* — better than a logo, because you get a person.
- **Salesforce Partner of the Year awards** and SI client pages — the 2027 winners post names IBM Consulting, Slalom and named ISVs with AppExchange listing IDs. SI case-study pages are a fast Tier A harvest.
- **Trailblazer / certification profiles** — `trailblazer.me/id`, `salesforce.com/trailblazer/verify` and Trailhead credential verification all return 200. Public profiles commonly name an employer; this is the free version of ZoomInfo's "employee skill profiles."

---

## 12. Dead ends — don't spend time here

| Attempted | Result |
|---|---|
| Censys API free search | **401** — community tier needs a key; free search retired |
| Shodan without key | **403** |
| Adzuna job API without key | **400** — free key on registration, worth 10 minutes |
| AppExchange review scraping | **404** on listing and REST paths; JS-gated |
| `inurl:` operators for Experience Cloud | DuckDuckGo HTML returned 0–3 results; dead for bulk discovery |
| BuiltWith trends website lists | 202 Cloudflare challenge |
| `appsruntheworld.com` customer DB | 404 |

---

## 13. Final stack ranking

| # | Layer | Type | Measured | Tier |
|---|---|---|---|---|
| 1 | **DNS** (Org-ID TXT, SPF, tracker CNAME) | active | 45% recall, ~100% precision | A / B |
| 2 | **ATS job postings** (Workday `searchText`, Greenhouse `content=true`) | passive | 6–21% of JDs at real users; 1 request per Workday tenant | B / C |
| 3 | **GDPR sub-processor pages** | document | 21% of SaaS domains; catches DNS misses | **A** |
| 4 | **Salesforce sitemaps + procurement + EDGAR + TED** | document | 1,421 named customers, free, ~1 min | **A** |
| 5 | **HTTP Archive BigQuery** | active | free breadth for Commerce/Pardot/Experience Cloud | B |
| 6 | **GitHub code search** | document | 43k raw, needs heavy filtering | A (small) |
| 7 | Targeted HTTP crawl (`/support`, `/contact`) | active | +5–6% | B |
| ~~8~~ | ~~Certificate Transparency~~ | — | **~0. See §1** | — |

Layers 3 and 4 are new since Part I, both Tier A, both document-based — precisely the HG Insights method, reproduced for free.

**Next experiment, highest value:** run `sf_named_customers.txt` (1,421 known-true accounts) through `sfdc_detect.py` with every layer on. That converts the recall figures above from "measured on 40 hand-picked enterprises" into a real precision/recall curve against ground truth, and tells you exactly where the next week should go.

---

# Part III — Ground-truth calibration

Run 2026-09-17. This is the experiment Part II ended on: take the 1,421 companies Salesforce itself names as customers, resolve them to domains, and measure what each detection layer actually catches. Every recall figure in Parts I and II was measured on 40 hand-picked large enterprises. This replaces them.

## 14. Method

| Step | Result |
|---|---|
| Named-customer slugs from Salesforce sitemaps | 1,421 |
| After removing descriptive/marketing slugs | 1,236 |
| Resolved to a **content-verified** domain | **856 (69%)** |
| Control group: random Tranco domains, ranks 10k–1M | 500 |

Resolution is slug → candidate domains (multiple forms × 27 TLDs) → A-record check → **homepage content must mention the company**, plus a strict rule that the domain label must equal the slug. Without that rule `360-mms-marketing` resolves happily to `360.com` (Qihoo).

Every one of the 856 is a *known* Salesforce customer, so every miss is a true false negative and recall is directly measurable. Precision is not measurable this way — there are no known negatives — which is what the control group is for.

## 15. Two bugs the calibration found

Both were inherited into my own detector and both are now fixed.

### 15.1 `mcsv.net` is Mailchimp, not Salesforce

The original handoff listed `*.mcsv.net` under "Marketing Cloud sending domains." It is not. `servers.mcsv.net` resolves to `205.201.128.0/20`, `198.2.128.0/18`, `148.105.0.0/16` — Mailchimp (Rocket Science Group), registered via MarkMonitor.

Impact, measured on the 500-domain control:

| | hits | rate |
|---|---|---|
| Control hits **with** `mcsv.net` in the fingerprint | 21/500 | 4.2% |
| Control hits **after** removing it | 9/500 | **1.8%** |

**57% of all control hits were Mailchimp.** On a 1M-domain sweep that is roughly **24,000 false rows** — enough to poison the pool and any ICP clustering done on top of it. Salesforce Marketing Cloud sending domains are `exacttarget.com`, `exct.net`, `sfmc-content.com`, `cust-spf.exacttarget.com`.

### 15.2 The Pardot verification record was invisible

Pardot/Account Engagement domain verification looks like `pardot954623=<hash>`. My pattern was `\bpardot\b`, and there is no word boundary between `pardot` and `954623`, so it never matched. That silently discarded an entire layer:

| | recall on 856 |
|---|---|
| `dns_pardotverify` (after fix) | **11.1%** |

It is the second-strongest DNS signal after SPF, and — like the Org ID — it is self-declared, so it is Tier A evidence. FedEx, Accenture, Deloitte and Nationwide each publish both an Org ID *and* a Pardot verification record.

One measurement caveat worth stating: because `SPF_PARDOT` now matches the bare token `pardot`, it also fires on these verification records. Separating them properly: true SPF includes (`_spf.salesforce.com` / ExactTarget) = **19.7%**, true Pardot SPF includes = 2.8%, Pardot verification records = 11.1%. The headline union is unaffected.

## 16. Results

### Per-layer recall — 856 confirmed Salesforce customers

| Layer | Recall | Notes |
|---|---|---|
| `dns_spf` (Salesforce / Marketing Cloud includes) | **19.7%** | largest single layer |
| `dns_pardotverify` | **11.1%** | self-declared, Tier A |
| `dns_cname` (tracker subdomain) | 7.5% | `go.` alone is 41 of 64 |
| `dns_orgid` | 6.3% | self-declared, Tier A |
| **DNS union (deduped)** | **30.4%** | |
| `http_markup` (sampled, n=300) | 11.3% | **+6.0 pts** over DNS |
| `subprocessor` (sampled, n=300) | 1.0% | **+0.3 pts** over DNS |
| **All layers (n=300 sample)** | **33.3%** | |

Self-declared signals alone (Org ID or Pardot verification): **15.4%**.

### Control: 500 random Tranco domains

| | DNS hit rate |
|---|---|
| Random web population | **1.8%** |
| Org ID specifically | **0.2%** |

**Lift: 17× on the DNS union, and the Org ID signal fires on 1 in 500 domains at random.** That is the precision story — these signals essentially never fire by accident. (Strictly, the 1.8% is a *base rate*, not a false-positive rate: some of those 9 control domains really are Salesforce customers. `greiner.com` in the control publishes a genuine Org ID.)

### The finding that matters: recall tracks web prominence, not company size

Joining the ground-truth set against Tranco rank, restricted to the most trustworthy resolutions (`.com` + title-verified, n=514):

| Tranco rank band | n | DNS recall |
|---|---|---|
| top 10k | 42 | 47.6% |
| 10k–50k | 69 | 52.2% |
| 50k–200k | 72 | 54.2% |
| 200k–1M | 84 | **54.8%** |
| unranked (>1M) | 247 | **27.1%** |

Recall is **flat at ~50–55% across the entire ranked range** and halves for companies too obscure to rank at all. It does not decay with company size — a rank-800k company is as detectable as a rank-5k one.

This resolves the apparent conflict with Part I's 45%. That figure came from 40 hand-picked large enterprises; it was a lucky approximation of the ranked-population number. The raw 30.4% here is dragged down by the 524 unranked companies in Salesforce's global case-study roster (small businesses, regional non-US firms), plus residual resolution error.

**The operational number: sweep Tranco 1M and expect ~50% recall, because Tranco 1M *is* the ranked population.**

### Resolution error is real and bounds these numbers

Recall by TLD exposed it:

| TLD | n | recall |
|---|---|---|
| `.com` | 573 | 40.1% |
| `.de` | 74 | **0.0%** |
| `.co.uk` | 67 | 3.0% |
| `.in` | 18 | 0.0% |

Zero out of 74 German domains is not a detection result, it is a resolution failure — when `.com` didn't verify, the resolver fell through to ccTLDs and matched same-name companies in other countries (`serasa.de` for Brazil's Serasa, `obayashi.in` for Japan's Obayashi). Roughly a third of the 856 are probably mismatched. **True recall on a correctly-resolved global population is therefore somewhere between the raw 30.4% and the ~50% measured on the clean subset** — and the clean-subset figure is the one to plan with.

## 17. What this changes

**Corrections to my own earlier claims:**

1. **Part II called GDPR sub-processor disclosure "the best new find."** It isn't, on a general population — **1.0% recall, +0.3 pts**. It scored 21% on my hand-picked B2B-SaaS list because sub-processor pages are a *SaaS* artifact. Salesforce's actual customer base is retailers, banks, airlines, manufacturers and government, and they don't publish DPAs. Keep the layer, but scope it: run it only against SaaS/tech targets, where it stays excellent and Tier A.

2. **Web markup is better than I said.** I measured +5–6% on hand-picked enterprises and called it "nearly worthless." On the real population it is **11.3% standalone and +6.0 pts incremental — the largest incremental layer of all.** The `/support` and `/help` Experience Cloud portals carry it. Promote it above sub-processor.

3. **The 45% DNS headline stands, but only for ranked companies.** For the long tail, halve it.

**Revised layer order:**

| # | Layer | Recall | Incremental | Scope |
|---|---|---|---|---|
| 1 | DNS union | 30–55% | — | everything |
| 2 | HTTP markup (`/support`, `/contact`) | 11.3% | **+6.0 pts** | everything |
| 3 | ATS job postings | not yet measured | — | companies that hire publicly |
| 4 | Sub-processor disclosure | 1.0% general / 21% SaaS | +0.3 pts | **SaaS targets only** |
| 5 | Named public docs | 1,421 in hand | — | Tier A seed |

**Projected yield for the Tranco 1M sweep.** At the measured 1.8% detection rate on random ranked domains, a full Tranco 1M pass yields roughly **18,000 detected domains**, landing inside the original handoff's 10–25k Tier A/B target. At ~50% recall that implies ~36,000 Salesforce users actually present in Tranco 1M (~3.6% penetration). With `dnspython` installed the sweep is 1–3 hours.

**The remaining big lever is job postings** — the only layer here still unmeasured, and the one Part II's vendor teardown says is the method that actually works for back-office CRM. That is the next experiment: run the Workday/Greenhouse layer against these same 856 and get its recall on the same ruler.

## 18. Detector changes shipped

- `mcsv.net` removed from SPF, CNAME and HTTP fingerprints
- `PARDOT_VERIFY_TXT` added as a Tier A signal (weight 55)
- **All** Org IDs collected, not just the first — Deloitte, FedEx, BT, Siemens and Nationwide each publish 5+, and the count is a free estate-size proxy. Emitted as `MULTI_ORG`.
- `--subproc` retained but should be reserved for SaaS target lists

---

## 19. Control, all layers — per-signal lift

The 500-domain random control finished with the expensive layers enabled (heavy sample n=300), giving a matched comparison against the ground-truth run.

| Layer | Recall (856 known customers) | Base rate (500 random) | Lift |
|---|---|---|---|
| `dns_pardotverify` | 11.1% | **0.0%** (0/500) | **no false fires in 500** |
| `http_markup` | 11.3% | 0.3% (1/300) | **38×** |
| `dns_cname` | 7.5% | 0.2% | 37× |
| `dns_orgid` | 6.3% | 0.2% | 31× |
| `dns_spf` | 27.1% | 1.6% | 17× |
| `subprocessor` | 1.0% | **0.0%** (0/300) | **no false fires in 300** |
| **All layers** | **33.3%** | **2.0%** | **17×** |

Three things fall out of this:

**The Pardot verification record is the best signal in the whole stack.** 11.1% recall — nearly double the Org ID's 6.3% — and it did not fire once in 500 random domains. It is self-declared, unambiguous, costs one TXT lookup, and until the §15.2 fix it was returning nothing at all. If you only ever implement one check, implement this one.

**Sub-processor disclosure is exact but narrow.** 0/300 on the control confirms ~100% precision, but 1.0% recall on a general population means it earns its place only on SaaS target lists, as §17 said. Precision was never the problem; reach is.

**SPF is the weakest link by precision.** It carries the most recall (27.1%) but also all of the control noise (8 of the 9 control hits). That is the right shape for a Tier B signal and the reason Tier A is reserved for self-declared records — but it means an SPF-only row should never be pitched as a confirmed customer.

Weighting in `sfdc_detect.py` already reflects this: self-declared records (Org ID, Pardot verify, sub-processor) are Tier A at 55–60, SPF sits at 30–35.

---

# Part IV — Scaling toward the full customer base

Goal restated: Salesforce has ~150,000 customers. Parts I–III built a precise detector and calibrated it. This part is about **coverage** — the universe you run it against, and the one free source that hands you six figures of domains directly.

## 20. HTTP Archive is a free BuiltWith, and it already found ~100,000 of them

This is the largest single finding in the project and it was sitting in §4 of Part I as a one-line "worth a day."

HTTP Archive crawls the Chrome UX Report origin list every month and runs the open Wappalyzer fingerprint set — **including the DNS TXT rules** for the Salesforce Org ID. Everything lands in BigQuery, free. Their public adoption API (`https://cdn.httparchive.org/v1`, no key) gives the counts:

| Technology | Desktop origins | Mobile origins |
|---|---:|---:|
| **Salesforce** (core) | **100,648** | 90,501 |
| **Marketing Cloud Account Engagement** (Pardot) | **66,289** | 54,642 |
| Salesforce Desk | 5,475 | 4,131 |
| Salesforce Commerce Cloud | 3,570 | 3,713 |
| Interaction Studio | 2,995 | 2,980 |
| Audience Studio | 2,141 | 2,203 |
| Salesforce Service Cloud | 1,899 | 1,901 |
| Marketing Cloud Email Studio | 25 | 22 |
| *(all origins crawled)* | *5,379,682* | *8,900,615* |

Two things to take from this.

**It independently validates the detector.** 100,648 / 5,379,682 = **1.87%** of crawled origins. My control group measured **1.8%** on 500 random Tranco domains — a different team, a different implementation, a 5.4M-origin crawl, same answer. That is about as good a cross-check as this project can get.

**It is a ready-made list of ~100k domains.** Deduping the family and unioning desktop + mobile, expect **roughly 120,000–150,000 distinct origins** carrying a Salesforce-family fingerprint. Against a 150,000-customer target, one free query gets you most of the way.

### The query

BigQuery **sandbox** is free with a Google account, needs no credit card, and gives 1 TB/month. This costs a few GB:

```sql
SELECT
  NET.REG_DOMAIN(page)                                   AS domain,
  ARRAY_AGG(DISTINCT t.technology ORDER BY t.technology) AS salesforce_products,
  ANY_VALUE(rank)                                        AS crux_rank
FROM `httparchive.crawl.pages`,
  UNNEST(technologies) AS t
WHERE date = '2026-08-01'          -- partition filter is REQUIRED
  AND client = 'desktop'
  AND is_root_page
  AND t.technology IN (
    'Salesforce',
    'Salesforce Commerce Cloud',
    'Salesforce Service Cloud',
    'Salesforce Experience Cloud',
    'Salesforce Marketing Cloud Account Engagement',
    'Salesforce Marketing Cloud Email Studio',
    'Salesforce Interaction Studio',
    'Salesforce Audience Studio',
    'Salesforce Desk')
GROUP BY domain
```

Notes that matter: `date` is the partition key and is required on every query. Run it again with `client = 'mobile'` and union — mobile crawls 8.9M origins vs desktop's 5.4M, so it adds real coverage. Run it across 12–24 monthly partitions and union to catch sites missed in any single crawl and to see adoption/churn over time. `rank` gives you a free CrUX popularity band for segmentation.

The `technologies` struct is `{technology STRING, categories ARRAY<STRING>, info ARRAY<STRING>}` — `info` sometimes carries a version.

### The advanced version: source-code search over the crawled web

`httparchive.crawl.requests` carries a **`response_body` STRING** field — the actual HTML. That makes it a free equivalent of PublicWWW/NerdyData, and it catches things Wappalyzer has no fingerprint for: Web-to-Lead form actions, hidden `oid=00D...` inputs, embedded Experience Cloud iframes.

```sql
SELECT DISTINCT NET.REG_DOMAIN(page) AS domain,
       REGEXP_EXTRACT(response_body, r'(00D[A-Za-z0-9]{12})') AS org_id
FROM `httparchive.crawl.requests`
WHERE date = '2026-08-01'
  AND client = 'desktop'
  AND is_root_page
  AND is_main_document                      -- critical: HTML only, not subresources
  AND REGEXP_CONTAINS(response_body,
        r'webto\.salesforce\.com|name=["\']oid["\'][^>]*00D|/s/sfsites/')
```

**Cost warning, and it is the real constraint.** BigQuery bills on bytes scanned in the referenced columns, and `response_body` is by far the largest column in the dataset. Restricting to `is_main_document` and one date/client partition is mandatory — without it a single query scans many terabytes. Start with `TABLESAMPLE SYSTEM (1 PERCENT)` to measure before running the full thing. The HTTP Archive docs explicitly steer people away from regexing bodies toward the pre-extracted `custom_metrics` for exactly this reason.

One genuine safety property: the BigQuery **sandbox** cannot overspend. A query that would exceed the free 1 TB simply fails instead of billing you, so the downside of a mis-sized query is a failed query, not an invoice.

### Why this is also the answer to "reverse-engineer BuiltWith"

BuiltWith is a crawler over a few hundred million domains with a proprietary fingerprint set. HTTP Archive is a crawler over 5–9M origins with the **open** fingerprint set, published free. For Salesforce specifically the gap barely matters, because §16 showed the fingerprints that fire are mostly DNS-based, not markup-based — and HTTP Archive runs those. You are not approximating BuiltWith here; for this one technology you are running substantially the same method on the same kind of data.

## 21. Your domain universe was 6× too small

Part I planned the DNS sweep against **Tranco 1M**. HTTP Archive/CrUX publishes **5.4M desktop and 8.9M mobile origins**, free, on BigQuery — and that is the population where the 1.8% base rate was measured.

| Universe | Size | Expected DNS detections @1.8% |
|---|---:|---:|
| Tranco 1M (Part I plan) | 1,000,000 | ~18,000 |
| **CrUX / HTTP Archive origins** | **~8.9M** | **~160,000** |

At the `dnspython` UDP rate (400–1500 q/s), 8.9M single TXT lookups is **2–6 hours**. There is no reason to sweep Tranco 1M when the bigger list is equally free. Pull it with:

```sql
SELECT DISTINCT NET.REG_DOMAIN(page) AS domain, rank
FROM `httparchive.crawl.pages`
WHERE date = '2026-08-01' AND client = 'mobile' AND is_root_page
```

Dedupe to registrable domain first — origins include subdomains, so 8.9M origins collapse to fewer distinct companies.

## 22. Common Crawl finally delivers what CT logs promised

Part I killed Certificate Transparency because Salesforce covers every customer My Domain with one wildcard cert. But **Experience Cloud / Sites portals are different**: they are public support, community and partner sites, so search engines and Common Crawl actually crawl them, and the hostname carries the customer's own org slug.

From a *single page* of a *single* Common Crawl index:

```
*.my.site.com  ->  1,189 distinct org slugs
1800accountant · 3dsystems · 3plearning · 1spatial · 360-payments ·
114bank · 1199seiutef · 24pet · 365businessfinance · 3plearning ...
```

These are customer names, with a crawl URL as the artifact — exactly the Tier A output the original handoff expected from crt.sh, obtained from the URL index instead.

**Harvested across the three most recent crawls:**

| Host pattern | Distinct org slugs |
|---|---:|
| `*.my.site.com` | 3,901 |
| `*.force.com` / `*.secure.force.com` | 1,533 |
| `*.my.salesforce-sites.com` | 1,321 |
| `*.lightning.force.com` | 166 |
| **Total distinct** | **6,921** |

Sample rows, each with its crawl URL as evidence:

```
10000degrees   my.site.com           https://10000degrees.my.site.com/robots.txt
1000miglia     my.site.com           https://1000miglia.my.site.com/customer/robots.txt
10k            force.com             https://10k.force.com/10kcommunity/s/login/
10over10       salesforce-sites.com  https://10over10.my.salesforce-sites.com/robots.txt
```

**That is 6,921 named Salesforce orgs from three crawls.** Common Crawl keeps ~100 historical indexes; running `--crawls 20` should push this into the **15,000–25,000** range, since portals come and go between crawls and the union grows faster than any single snapshot.

**Shipped:** `cc_experience_cloud.py` — enumerates all four host patterns across N recent crawls, strips Salesforce's own properties and sandbox suffixes (`acme--uat`), writes `org_slug, host_pattern, evidence_url`.

One operational note baked into the script: **the Common Crawl index rate-limits hard.** At 4 concurrent workers roughly two of every three index pages returned a silent 502 and the first harvest under-collected by ~70% (344 slugs where one page alone holds 1,187). The shipped version defaults to `--workers 1` with exponential backoff, rejects HTML error pages, and reports an explicit count of empty pages so a degraded run is visible rather than silent.

The remaining work on this source is slug → company resolution, which is the same problem §14 solved for customer-story slugs, at the same ~69% verification rate.

## 23. Negative result: CT subdomain enumeration adds nothing

Worth recording so nobody builds it. The idea was sound: rather than guessing 12 tracker prefixes (measured 7.5% recall), pull every subdomain a company has ever certificated from crt.sh and CNAME-check them all. crt.sh does return them richly — nationwide.com has 1,030 subdomains, fedex.com 4,025, including hosts no prefix list would guess (`pages.choosefedex.fedex.com`, `t.catalog.fedex.com`, `marketing.apac.fedex.com`).

Run against 18 DNS-miss domains (serially, with retries; crt.sh answered 15 of 18):

```
CT-CNAME sweep hits: 0/18 = 0.0%
```

**Zero lift.** If a company runs a Pardot tracker, the `go.` / `info.` / `email.` / `marketing.` guess already catches it; companies that miss those simply have no tracker CNAME at all. The exhaustive version costs one slow crt.sh query per domain and returns nothing extra. Keep the 12-prefix probe.

### Also dead: Trailblazer / certification profiles

ZoomInfo lists "employee skill profiles" as a passive source, and the obvious free analogue is Salesforce's own Trailblazer profiles and credential verification. The public pages load (`trailblazer.me/id`, `trailhead.salesforce.com/en/credentials/verification`, `salesforce.com/trailblazer/verify` all return 200) but **every data path behind them requires authentication** — `trailblazer.me/api/v1/profile` 302s to login, `profile.api.trailhead.com/graphql` 404s. There is no bulk enumeration. Salesforce Stack Exchange is public via the Stack Exchange API but has no structured employer field, only free-text `location` and `about_me`.

This is one of the places where ZoomInfo's moat is real: they get it from their contributory network, not from a public endpoint.

## 24. Apify, Apollo, and the other tools you asked about

**Apify** (store API is public, no key): 1,158 actors match "salesforce", 5,617 match "job postings". The directly relevant ones:

| Actor | Runs | What it gets you |
|---|---:|---|
| `jungle_synthesizer/salesforce-appexchange-scraper` | 869 | AppExchange/AgentExchange ISV listings + publisher contacts |
| `jungle_synthesizer/salesforce-consulting-partners-scraper` | 146 | Salesforce consulting partner directory |
| `fatihtahta/salesforce-appexchange-scraper` | 310 | listings with emails/phones |

Note what these actually are: **ISV and consulting-partner directories, not customer lists.** That is still Tier A — every Salesforce consulting partner and every AppExchange ISV runs Salesforce themselves — and it is a clean few thousand named orgs. It is not a route to the 150k. Apify is worth it here to skip writing a scraper for a JS-gated site, not as a data source in itself. AppExchange itself resists direct API access (listing and REST paths 404; the site is JS-gated), which is exactly why these actors exist.

**Apollo** supports filtering by 1,500+ technologies including Salesforce. The free plan lets you browse and size the segment, but export credits are capped hard (single-digit enriched records/month at the bottom tier), so it is a **validation oracle, not a bulk source**. Same verdict as the other vendor free tiers in §11.4: use it to check your pool, not to build it.

**Google dorking** does not work at scale. DuckDuckGo HTML returned 0–3 results for `inurl:my.site.com` and 0 for `"powered by Salesforce"`; the engines de-rank operator queries and rate-limit hard. **The Common Crawl URL index in §22 is the working replacement** — it is a dork over the whole crawled web, free, paginated, and it returned 1,189 slugs on one page where DuckDuckGo returned 3.

## 25. Coverage math

Stacking the free sources, deduped to registrable domain:

| Source | Expected distinct domains | Tier | Cost |
|---|---:|---|---|
| HTTP Archive BigQuery (desktop + mobile, multi-month) | **120,000–150,000** | B (A where Org ID) | free, ~minutes |
| DNS sweep over CrUX 8.9M origins | ~160,000 (heavy overlap with above) | A/B | free, 2–6 h |
| Common Crawl Experience Cloud slugs | 6,921 harvested (3 crawls) → 15,000–25,000 at 20 crawls | **A** | free, ~1 h |
| Salesforce customer stories | 1,421 named | **A** | done |
| Procurement (USAspending/TED/EDGAR) | thousands | **A** | free |
| Partner + AppExchange directories | few thousand | **A** | free |
| Job postings (Part V) | not yet measured | B/C | free |

The two big layers overlap heavily — both are ultimately reading the same DNS records — so the realistic deduped total is **roughly 150,000–200,000 candidate domains, with a Tier A core in the tens of thousands.**

That number deserves a caveat rather than a victory lap. It is the right order of magnitude against "150,000 customers," but the two are not the same set: the HTTP Archive population is web-visible organisations, and it will include Salesforce customers you cannot sell to alongside missing private companies with no web footprint. Treat it as a large, evidence-backed candidate pool, not a census — the framing from §9 has not changed, only the size.

**Build order revision:** run the HTTP Archive query *first*. It takes minutes, costs nothing, and produces more domains than every other layer combined. Everything else — the DNS sweep, Experience Cloud slugs, job postings — becomes enrichment and Tier A promotion on top of that spine, rather than the primary discovery mechanism.
