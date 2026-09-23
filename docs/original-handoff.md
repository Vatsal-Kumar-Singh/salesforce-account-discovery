# Handoff: Build a Free, Global List of Salesforce-Using Companies

**Owner:** Vatsal Singh (GTM Engineering, Ivedha)
**Purpose:** Source a large pool of companies that use Salesforce, for paid-social/search audience targeting and automated outbound.
**Constraints:** No Clay. No paid data vendors. Free/public sources and self-built scrapers only. ICP is not yet defined — so build the widest defensible pool first, segment later.

---

## 1. The core reality

There is no complete public list of Salesforce customers. Salesforce is a back-office CRM, so unlike HubSpot or Marketo it usually leaves **no trace on a company's marketing website**. Any list is inference, not truth.

This changes the goal. Do not try to build "the list." Build a **scored pool**:

| Tier | Meaning | Source type |
|---|---|---|
| A — Confirmed | Company publicly documented as a Salesforce customer, or owns Salesforce-issued infrastructure | Public documents, TLS certificates |
| B — Strong technical | Salesforce fingerprint found in DNS or web assets | Common Crawl, DNS lookups |
| C — Behavioral | Actively hiring for or staffing Salesforce roles | Public job-board APIs |

Ship Tier A + B to ads and outbound. Use Tier C to expand and to time outreach.

---

## 2. Detection fingerprints (what to actually search for)

**Infrastructure (strongest):**
- Hostnames on `*.my.salesforce.com`, `*.force.com`, `*.my.site.com`, `*.lightning.force.com`, `*.sandbox.my.salesforce.com`
- Custom My Domain hosts (e.g. `acme.my.salesforce.com`)
- Experience Cloud / Communities portals on a company's own domain, CNAME'd to Salesforce
- Pardot / Marketing Cloud Account Engagement: `pi.pardot.com`, `go.<company>.com` CNAMEs, `*.pardot.com`
- Marketing Cloud sending domains: `*.exacttarget.com`, `*.mcsv.net`, `*.sfmc-content.com`

**DNS records:**
- SPF containing `_spf.salesforce.com`, `_spf.pardot.com`, `_spf.exacttarget.com`, `cust-spf.exacttarget.com`
- MX or DKIM selectors referencing Salesforce/ExactTarget

**Page markup:**
- `webto.salesforce.com/servlet/servlet.WebToLead` form actions
- Hidden input `oid=00D...` (the Salesforce org ID — a unique customer identifier)
- Embedded Service chat: `service.force.com`, `embeddedservice` bootstrap scripts
- `salesforce_liveagent`, `sfdcPage`, `SfdcApp` in scripts

---

## 3. Free source stack — in build order

### Path A — Certificate Transparency (best free global signal)

Every publicly-trusted TLS certificate is logged. Salesforce issues certs for customer org subdomains, which means **CT logs contain a large, directly queryable set of Salesforce customer identifiers**.

- **crt.sh** (Sectigo) — free web UI and free read-only PostgreSQL access
  - Postgres: `psql -h crt.sh -p 5432 -U guest certwatch`
  - Query identity names matching `%.my.salesforce.com`, `%.force.com`, `%.my.site.com`, `%.sandbox.my.salesforce.com`
- The subdomain label is usually the customer's own brand or My Domain slug → map slug to company name/domain
- Also query customer-owned domains whose certs are issued to Salesforce-operated SANs (community/portal domains)
- Free alternatives if crt.sh rate-limits: Google CT log APIs, `certspotter` free tier, self-hosted CT log tailing

**Expected yield:** tens of thousands of distinct org slugs. Highest signal-to-noise of any free source.

### Path B — Common Crawl (global web-wide scan, free)

Common Crawl publishes a full-web crawl (petabyte scale) with free public indexes.

- **CDX index API** (free, no key): query for URL patterns containing `force.com`, `my.salesforce.com`, `pardot.com`, `webto.salesforce.com`
  - `https://index.commoncrawl.org/CC-MAIN-<crawl-id>-index?url=*.force.com&output=json`
- **Columnar index (Parquet on S3)** — query with DuckDB locally for free; far faster than CDX for large scans
- **WAT files** — contain every outbound link and script src per page. Scan for Salesforce script/form hosts to find companies *embedding* Salesforce on their own sites (Web-to-Lead, chat, Pardot).
- Requester-pays S3 is avoidable: use the HTTPS mirror at `data.commoncrawl.org`

**Expected yield:** the widest net. Noisy — must dedupe to registrable domain and drop Salesforce's own properties, agencies, and dev sandboxes.

### Path C — Domain universe + free DNS verification

Once you have a candidate universe, SPF/MX checks are just DNS queries — effectively free and fast.

**Free domain universes:**
- **Tranco list** — top 1M+ sites, free download, research-grade and stable
- **Majestic Million** — free CSV
- **Common Crawl host-level graph** — hundreds of millions of hosts, free
- **ICANN CZDS** — free access to gTLD zone files (requires a short application; gives near-complete `.com` etc.)

**Verification script:** resolve each domain's TXT (SPF), MX, and `_dmarc`, plus probe common Pardot CNAMEs (`go.`, `info.`, `email.`, `marketing.`). Flag Salesforce/Pardot/ExactTarget includes. Use `dnspython` with async resolution and a public resolver pool; 1M domains is achievable in hours on one box.

### Path D — Public documents (highest confidence, smallest volume)

All free, all scrapable, all explicitly public:
- **Salesforce's own customer stories** — `salesforce.com` customer-success and case-study sections; each page names a real customer
- **AppExchange** — listing reviews display reviewer company; partner listings include customer case studies
- **Dreamforce / World Tour / TrailblazerDX** — sponsor, exhibitor, and speaker lists name customer companies
- **Trailblazer Community & Trailhead** — public profiles frequently name employer
- **SEC EDGAR full-text search API** (free, no key) — query `"Salesforce"` across 10-Ks, 20-Fs, S-1s; catches public-company deployments and material vendor relationships
- **Government procurement** (very strong, fully public):
  - `USAspending.gov` API — free, no key; search awards for Salesforce and its resellers (Carahsoft is the dominant public-sector reseller — searching Carahsoft awards mentioning Salesforce is a high-yield trick)
  - `SAM.gov` / FPDS — US federal contract detail
  - UK **Contracts Finder** and Digital Marketplace; EU **TED**; Canada **CanadaBuys**; India **CPPP/GeM**
  - Yields named public-sector Salesforce buyers with contract value and dates — useful for both targeting and messaging
- **Salesforce partner/SI websites** — implementation partners publish client logos and case studies. Scraping the top few hundred partner sites is a fast, clean Tier A harvest.

### Path E — Job postings (free via ATS APIs, not job aggregators)

Skip Indeed/LinkedIn scraping (ToS risk, blocked). Instead hit the **public JSON endpoints of ATS platforms** — free and unauthenticated:
- Greenhouse: `boards-api.greenhouse.io/v1/boards/<company>/jobs`
- Lever: `api.lever.co/v0/postings/<company>`
- Ashby, Workable, SmartRecruiters, Recruitee — all expose similar public board APIs
- Enumerate company slugs (from Path A–D outputs, or from ATS sitemaps), then keyword-match `Salesforce`, `SFDC`, `Apex`, `Sales Cloud`, `Service Cloud`, `Pardot`, `Marketing Cloud`, `Veeva`, `nCino`

Bonus: role seniority and volume proxy how *deep* the Salesforce footprint is — a company hiring 3 Salesforce admins is a much better target than one mentioning it in a JD footer.

---

## 4. Pipeline architecture for Claude Code

```
[Path A: crt.sh SQL]      ──┐
[Path B: Common Crawl]    ──┤
[Path D: public docs]     ──┼──> raw_candidates.parquet (source, raw_identifier, evidence_url, captured_at)
[Path E: ATS APIs]        ──┘
                                        │
                          normalize: slug/host -> registrable domain (tldextract + Public Suffix List)
                                        │
                          dedupe + entity resolution (domain as primary key; name fuzzy-match secondary)
                                        │
                          [Path C] enrich: DNS SPF/MX/CNAME probe on every domain
                                        │
                          score() -> tier A / B / C + confidence 0-100
                                        │
                          exclusion filters: Salesforce-owned, SIs/agencies/resellers,
                          staffing firms, sandboxes, parked domains, competitors
                                        │
                                  salesforce_accounts.csv
```

**Stack:** Python 3, `httpx` (async), `psycopg` (crt.sh), `duckdb` (Common Crawl Parquet + all local joins), `dnspython`, `tldextract`, `selectolax` or `lxml` for HTML, `polars` or pandas. Persist to Parquet, output CSV. No paid dependency anywhere.

**Scoring sketch:**
- Salesforce-issued hostname in CT logs: **+50**
- SPF/MX includes Salesforce/Pardot/ExactTarget: **+40**
- Web-to-Lead form or org ID on site: **+35**
- Named in Salesforce/partner case study or public procurement award: **+45**
- Pardot CNAME present: **+30**
- ≥1 Salesforce job posting in last 12 months: **+20** (+10 more if ≥3)
- Employee with SFDC title/cert (only if free source available): **+10**

Tier A ≥ 45 with a confirmed source · Tier B ≥ 40 technical · Tier C 20–39. Cap at 100.

**Cost:** compute and bandwidth only. Common Crawl scanning is the heaviest — start with the CDX/columnar index rather than fetching WARCs.

---

## 5. Because ICP is undefined

Build the pool first, then slice it — do not gate the build on ICP.

Attach free firmographic dimensions at enrichment time so any future ICP definition is a filter, not a rebuild:
- **Country / language** — TLD, site `lang`, address scrape from `/contact`
- **Industry** — classify homepage text (keyword rules now; a small local model later)
- **Size proxy** — Tranco rank, job-posting volume, count of distinct Salesforce subdomains, procurement contract value
- **Public vs private** — presence in EDGAR
- **Stack neighbors** — other technographics visible in the same Common Crawl page data (HubSpot, Marketo, Workday, SAP) — powerful for positioning
- **Sector flags** — Veeva (life sciences), nCino (banking), Vlocity (comms/utilities) indicate industry-specific Salesforce clouds

Then let the *data* propose the ICP: cluster the pool, cross-reference against Ivedha's closed-won accounts, and see which segments over-index.

---

## 6. Activation notes

The pool is **companies**. Ad platforms want **people**. This gap is where most technographic projects die.

- **LinkedIn Matched Audiences** — accepts a company/domain list directly. Best fit for this asset. Needs ~300 matched companies minimum; layer job title/function on top.
- **Google & Meta Customer Match** — require hashed emails/phones of *individuals*, so a company list alone will not work. B2B work-email match rates are weak (roughly 20–40% on Meta, better on Google/YouTube). Deprioritize until contacts exist.
- **Account-based display** (RollWorks, StackAdapt, Demandbase, 6sense) — take a company list without individual emails, but are paid platforms.
- **Automated outbound** — the technographic *is* the hook. Reference the specific evidence ("saw you're running Service Cloud with a Pardot instance on `go.acme.com`"). Free contact discovery is the next bottleneck: pattern-inferred emails + free verification, or website `/team` and `/about` scrapes.

---

## 7. Compliance guardrails

Non-negotiable, and worth writing into the code:
- Respect `robots.txt` and rate-limit every target; identify the crawler with a real user agent and contact address
- Prefer official public APIs and bulk datasets (crt.sh, Common Crawl, EDGAR, USAspending, ATS boards) over scraping rendered pages
- Do not scrape LinkedIn or gated review sites — ToS and legal exposure, and they block hard anyway
- CT logs, Common Crawl, EDGAR and procurement portals are explicitly public data; keep the evidence URL on every row so any claim is auditable
- Outbound must respect GDPR/CAN-SPAM: lawful basis, suppression list, one-click opt-out, and no EU personal data without a documented basis

---

## 8. Suggested build order

1. **Path A (crt.sh)** — fastest path to thousands of Tier A/B accounts. Prove the concept here in a day.
2. **Path D (public docs + procurement)** — clean named customers, great for messaging examples and for validating Path A's accuracy.
3. **Path C (DNS verify)** — run against Tranco 1M to confirm and expand.
4. **Path B (Common Crawl)** — heaviest lift, largest payoff. Do it once Paths A/C have taught you which fingerprints matter.
5. **Path E (ATS)** — layer on for intent and timing.
6. **Score, exclude, export** — then slice for ICP hypotheses.

**First milestone to aim for:** 10–25k domains at Tier A/B with evidence URLs, built entirely free, inside a week.
