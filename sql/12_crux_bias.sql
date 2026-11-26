-- Is the 97% agreement real, or an artifact of a US-heavy validation set?
--
-- A signal that simply answered "US" to everything would score well on a list
-- that is mostly US, and would then quietly mislabel every small non-US
-- company in the unplaced set. The headline number cannot distinguish those
-- two worlds. A per-country breakdown can: precision is read down the CrUX
-- verdict, recall across the registry truth, and a degenerate signal shows up
-- as high US recall with poor precision everywhere else.
WITH per_domain AS (
  SELECT NET.REG_DOMAIN(origin) AS domain,
         ANY_VALUE(country_code) AS cc,
         COUNT(DISTINCT country_code) AS n_countries
  FROM `chrome-ux-report.materialized.country_summary`
  WHERE yyyymm = @yyyymm AND NET.REG_DOMAIN(origin) IS NOT NULL
  GROUP BY domain
)
SELECT
  k.known_country                                   AS registry_says,
  COUNT(*)                                          AS compared,
  COUNTIF(UPPER(p.cc) = 'US')                       AS crux_us,
  COUNTIF(UPPER(p.cc) = 'CA')                       AS crux_ca,
  COUNTIF(UPPER(p.cc) NOT IN ('US', 'CA'))          AS crux_other
FROM `sfdc-discovery-96027.sfdc.geo_known` k
JOIN per_domain p USING (domain)
WHERE p.n_countries = 1
  AND k.known_country IN ('US', 'CA', 'NOT_NA')
GROUP BY registry_says
ORDER BY compared DESC
