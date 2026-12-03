-- Score CrUX traffic-country against the registry verdicts already in hand.
--
-- Wikidata P159 and the GLEIF legal address are declarations of a
-- headquarters. CrUX says where an origin's users are. Those agree for a
-- local business and diverge for a multinational, and the only way to know
-- which this list is made of is to check against the rows a registry has
-- already settled.
--
-- Reported separately for single-country and multi-country origins, because
-- the whole proposal rests on restricting to the former.
WITH crux AS (
  SELECT NET.REG_DOMAIN(origin) AS domain,
         ANY_VALUE(country_code) AS cc,
         COUNT(DISTINCT country_code) AS n_countries
  FROM `chrome-ux-report.materialized.country_summary`
  WHERE yyyymm = @yyyymm AND NET.REG_DOMAIN(origin) IS NOT NULL
  GROUP BY domain
)
SELECT
  IF(c.n_countries = 1, 'single-country origin', 'multi-country origin') AS bucket,
  COUNT(*)                                                    AS compared,
  COUNTIF(UPPER(c.cc) = k.known_country)                      AS agreed,
  ROUND(100 * COUNTIF(UPPER(c.cc) = k.known_country) / COUNT(*), 1) AS pct
FROM `sfdc-discovery-96027.sfdc.geo_known` k
JOIN crux c USING (domain)
WHERE k.known_country IN ('US', 'CA', 'NOT_NA')
  AND k.known_country != 'NOT_NA'
GROUP BY bucket
ORDER BY bucket
