-- Discovery pass: what Salesforce-family technology names does HTTP Archive
-- actually carry, and how many origins does each one reach?
--
-- Run this BEFORE the extraction query. The Wappalyzer ruleset renames
-- products (Pardot -> "Marketing Cloud Account Engagement", Demandware ->
-- "Salesforce Commerce Cloud"), so hard-coding names from memory silently
-- drops whole product lines. This asks the table instead.
--
-- Cost: scans only `page` and `technologies` on one date partition.
SELECT
  t.technology,
  COUNT(DISTINCT page) AS origins
FROM `httparchive.crawl.pages`, UNNEST(technologies) AS t
WHERE date = @crawl_date
  AND client = 'desktop'
  AND is_root_page
  AND (
    REGEXP_CONTAINS(LOWER(t.technology),
      r'salesforce|pardot|demandware|exacttarget|force\.com|visualforce')
    OR LOWER(t.technology) IN (
      'heroku', 'mulesoft', 'tableau', 'slack', 'krux', 'evergage',
      'interaction studio', 'audience studio', 'commerce cloud', 'mapanything'
    )
  )
GROUP BY t.technology
ORDER BY origins DESC
