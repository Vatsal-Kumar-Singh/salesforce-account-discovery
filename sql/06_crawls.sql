SELECT COUNT(*) AS partitions, MIN(partition_id) AS oldest, MAX(partition_id) AS newest
FROM `httparchive.crawl.INFORMATION_SCHEMA.PARTITIONS`
WHERE table_name = 'pages' AND partition_id != '__NULL__'
