-- Where an origin's actual users are, from the Chrome UX Report.
--
-- This is NOT a headquarters signal and must never be treated as one. It says
-- where the traffic comes from. For a multinational that is meaningless -
-- the same trap that made four web-scraping approaches resolve Stripe to
-- Singapore and Spotify to Toronto.
--
-- It is proposed here for one specific population: the ~40k companies left
-- unplaced after every registry stage. Those are, almost by definition, small
-- businesses that appear in no registry - and a small business whose entire
-- audience is in one country is in that country. The inference is weak for
-- big companies and strong for exactly the ones still missing.
--
-- So the rule is strict: a verdict only where the origin appears in ONE
-- country, nothing where it appears in several. That is the same choice the
-- cascade already makes with AMBIGUOUS_MULTI, which took geography precision
-- from 44% to 100%.
--
-- Nothing is merged from this until it is scored against the companies whose
-- country a registry already settled.
SELECT
  NET.REG_DOMAIN(origin)                            AS domain,
  ARRAY_AGG(DISTINCT country_code ORDER BY country_code) AS countries,
  COUNT(DISTINCT country_code)                      AS n_countries
FROM `chrome-ux-report.materialized.country_summary`
WHERE yyyymm = @yyyymm
  AND NET.REG_DOMAIN(origin) IS NOT NULL
GROUP BY domain
HAVING n_countries = 1
