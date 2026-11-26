-- Secondary pages, not homepages.
--
-- Every HTTP Archive query in this project so far carried `is_root_page`,
-- which means it only ever looked at homepages. That is the wrong place to
-- look for Salesforce, and the repo already knew it: docs/FINDINGS.md records
-- that DocuSign was invisible in DNS and on its homepage, and that
-- docusign.com/support exposed /s/sfsites/ and service.force.com immediately.
-- Support and help portals are where Experience Cloud and Service Cloud live,
-- because that is what they are for.
--
-- HTTP Archive crawls secondary pages for a subset of origins, so this does
-- not cover the whole web - but where it does reach, it reaches exactly the
-- pages a homepage scan cannot see.
--
-- Same measured product list as everywhere else; the rejected signals stay
-- rejected here.
SELECT
  NET.REG_DOMAIN(page)                                    AS domain,
  STRING_AGG(DISTINCT t.technology ORDER BY t.technology) AS technologies,
  MIN(rank)                                               AS best_rank,
  MIN(page)                                               AS sample_page,
  COUNT(DISTINCT page)                                    AS pages,
  COUNT(DISTINCT client)                                  AS clients
FROM `httparchive.crawl.pages`, UNNEST(technologies) AS t
WHERE date = @crawl_date
  AND NOT is_root_page
  AND t.technology IN (
    'Salesforce',
    'Salesforce Marketing Cloud Account Engagement',
    'Salesforce Commerce Cloud',
    'Salesforce Service Cloud',
    'Salesforce Desk'
  )
  AND NET.REG_DOMAIN(page) IS NOT NULL
GROUP BY domain
