-- Salesforce-native ISVs. Using any of these REQUIRES a Salesforce org - they
-- are built ON the platform and cannot run without one. That makes them a
-- harder signal than most core fingerprints, and they concentrate in the
-- industries FINDINGS.md flagged as effectively Salesforce-mandated:
-- Veeva -> pharma, nCino -> banking, Vlocity -> comms/utilities/public sector.
SELECT t.technology, COUNT(DISTINCT page) AS origins
FROM `httparchive.crawl.pages`, UNNEST(technologies) AS t
WHERE date = @crawl_date AND client = 'desktop' AND is_root_page
  AND REGEXP_CONTAINS(LOWER(t.technology),
    r'veeva|ncino|vlocity|conga|apttus|fonteva|blackthorn|nonprofit success|'
    r'formassembly|clicktools|gainsight|copado|owndata|certinia|financialforce|'
    r'rootstock|propertybase|vena|accounting seed|drawloop|steelbrick|cloudcraze|'
    r'mulesoft|tableau|slack|quip|evergage|krux|pardot|demandware|exacttarget')
GROUP BY t.technology
ORDER BY origins DESC
