-- Base rate: is "Salesforce" at 141k a selective signal or a loose one?
--
-- The SPF tier was cut from this project because it matched 1.6% of a random
-- control - common enough among non-customers to be worthless. The same
-- question has to be asked of any new signal before it is merged, and the
-- cheapest form of it is the base rate: what share of ALL crawled origins
-- carry the fingerprint. A signal on 1% of the web is selective. One on 20%
-- is a coin flip with extra steps.
SELECT 'ALL ORIGINS' AS technology, COUNT(DISTINCT page) AS origins
FROM `httparchive.crawl.pages`
WHERE date = @crawl_date AND client = 'desktop' AND is_root_page
