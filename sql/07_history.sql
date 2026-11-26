-- Multi-crawl pass: the same detection, asked of every monthly crawl in a
-- window instead of one.
--
-- TWO REASONS, AND THE SECOND IS THE BIGGER ONE
--
-- 1. Detections flicker. A tag that failed to render on crawl day in November
--    was there in August, and the site itself did not change. Salesforce churn
--    is far slower than crawl noise, so any detection inside the window is
--    evidence - treating a single month as the whole truth throws away real
--    customers for a rendering accident.
--
-- 2. Tenure. first_seen / last_seen / months_seen say how long a company has
--    been running the product. "Commerce Cloud since 2019, seen in 23 of 24
--    crawls" is a different sales conversation from a single sighting last
--    month, and it is a proxy for both contract size and renewal timing that
--    is not otherwise purchasable for free.
--
-- months_seen also doubles as a confidence measure in its own right: a
-- fingerprint present in 20+ consecutive crawls is not a false positive.
--
-- Product list is the measured one from ha_ingest.py - the rejected signals
-- (Audience Studio, Interaction Studio, Email Studio, Heroku) stay out here
-- too, because running them over 24 crawls would multiply the noise, not
-- dilute it.
SELECT
  NET.REG_DOMAIN(page)                                    AS domain,
  STRING_AGG(DISTINCT t.technology ORDER BY t.technology) AS technologies,
  MIN(date)                                               AS first_seen,
  MAX(date)                                               AS last_seen,
  COUNT(DISTINCT date)                                    AS months_seen,
  MIN(rank)                                               AS best_rank,
  MIN(page)                                               AS sample_page
FROM `httparchive.crawl.pages`, UNNEST(technologies) AS t
WHERE date BETWEEN @from_date AND @to_date
  -- Desktop only. The table is clustered on client, so filtering it prunes
  -- the scan roughly 4x (12.11 GB estimated -> 2.73 GB actually billed on an
  -- equivalent query). Across 24 partitions that is the difference between
  -- ~305 GB and a fraction of the monthly free tier. The November snapshot
  -- already covers both clients; history only needs to establish tenure.
  AND client = 'desktop'
  AND is_root_page
  AND t.technology IN (
    'Salesforce',
    'Salesforce Marketing Cloud Account Engagement',
    'Salesforce Commerce Cloud',
    'Salesforce Service Cloud',
    'Salesforce Desk'
  )
  AND NET.REG_DOMAIN(page) IS NOT NULL
GROUP BY domain
