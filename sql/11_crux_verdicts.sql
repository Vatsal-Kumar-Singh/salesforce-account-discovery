-- Per-domain CrUX verdict for the domains we uploaded, restricted to origins
-- with measurable Chrome traffic in exactly one country.
--
-- The restriction is the whole point. Validated against registry-settled rows,
-- single-country origins agree 97.0% of the time and multi-country origins
-- 34.1% - so the loose version of this signal is worthless and the strict one
-- is as good as a registry. Multi-country origins are not resolved to their
-- largest market; they are left for a later stage to settle or leave blank.
--
-- Several origins can share a registrable domain (www, shop, careers...). A
-- domain only qualifies when every one of its origins points at the same
-- single country, which is why the HAVING clause counts distinct countries
-- across the whole group rather than trusting one origin's row.
WITH per_domain AS (
  SELECT
    NET.REG_DOMAIN(origin)       AS domain,
    ANY_VALUE(country_code)      AS cc,
    COUNT(DISTINCT country_code) AS n_countries
  FROM `chrome-ux-report.materialized.country_summary`
  WHERE yyyymm = @yyyymm
    AND NET.REG_DOMAIN(origin) IS NOT NULL
  GROUP BY domain
)
SELECT p.domain, UPPER(p.cc) AS cc
FROM `sfdc-discovery-96027.sfdc.geo_unplaced` u
JOIN per_domain p USING (domain)
WHERE p.n_countries = 1
