-- Does the Wappalyzer `info` array carry anything usable - a version, or
-- better, a Salesforce Org ID lifted from a web-to-lead form? An Org ID would
-- promote these rows to the same self-declared tier the DNS sweep produces,
-- and would join directly to the existing estate-size data.
SELECT t.technology, i AS info_value, COUNT(DISTINCT page) AS origins
FROM `httparchive.crawl.pages`, UNNEST(technologies) AS t, UNNEST(t.info) AS i
WHERE date = @crawl_date AND client = 'desktop' AND is_root_page
  AND STARTS_WITH(t.technology, 'Salesforce')
GROUP BY 1, 2
ORDER BY origins DESC
LIMIT 40
