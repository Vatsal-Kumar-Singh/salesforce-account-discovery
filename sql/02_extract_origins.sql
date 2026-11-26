-- Extraction pass: every origin where HTTP Archive's Wappalyzer run found a
-- Salesforce product, on the 2026-11-01 crawl, across both clients.
--
-- The product list is not from memory. It is exactly what the discovery pass
-- (01_discover_technologies.sql) found present in the table, which is the only
-- way to stay in step with Wappalyzer renames - "Pardot" is carried here as
-- "Salesforce Marketing Cloud Account Engagement", and a hand-written list
-- would have dropped 90,442 origins without saying so.
--
-- WHAT IS DELIBERATELY NOT HERE
--
-- Heroku (3,241 origins) is excluded. It is Salesforce-owned and it is the
-- obvious thing a naive "salesforce" filter sweeps up, but it is sold and run
-- standalone - a dyno says nothing about a CRM org. Counting it would repeat
-- the mistake the SPF tier already taught this project: a signal common among
-- non-customers drags down the precision of everything it is mixed into, and
-- the mix is what gets quoted to a prospect.
--
-- Salesforce Desk (6,813 origins) IS collected here but is tagged, not
-- trusted. Desk.com was retired in 2018, so a 2026 detection is either an
-- abandoned embed or a loose rule. It is carried through so its corroboration
-- rate against the DNS ground truth can be measured, and dropped downstream
-- if it does not hold up. Collecting and judging are separate steps.
--
-- `clients` records whether the detection appeared on the desktop crawl, the
-- mobile crawl, or both. Both is a stronger row: a fingerprint that survives
-- two independent page loads is not a one-off rendering artifact.
SELECT
  NET.REG_DOMAIN(page)                                    AS domain,
  STRING_AGG(DISTINCT t.technology ORDER BY t.technology) AS technologies,
  MIN(rank)                                               AS best_rank,
  MIN(page)                                               AS sample_page,
  COUNT(DISTINCT client)                                  AS clients
FROM `httparchive.crawl.pages`, UNNEST(technologies) AS t
WHERE date = @crawl_date
  AND is_root_page
  AND t.technology IN (
    'Salesforce',
    'Salesforce Marketing Cloud Account Engagement',
    'Salesforce Commerce Cloud',
    'Salesforce Service Cloud',
    'Salesforce Interaction Studio',
    'Salesforce Audience Studio',
    'Salesforce Marketing Cloud Email Studio',
    'Salesforce Desk'
  )
  AND NET.REG_DOMAIN(page) IS NOT NULL
GROUP BY domain
ORDER BY best_rank NULLS LAST
