USE noaa_storms;

ALTER TABLE states
MODIFY state_code VARCHAR(64) NOT NULL;

SELECT
    event_id,
    begin_datetime,
    end_datetime,
    property_damage_usd,
    crop_damage_usd
FROM noaa_storms.storm_events
WHERE event_id IN (902190, 874601, 882999)
ORDER BY event_id;


SELECT
    table_name,
    ROUND(data_length / 1024 / 1024, 2) AS data_mib,
    ROUND(index_length / 1024 / 1024, 2) AS secondary_indexes_mib,
    ROUND(
        (data_length + index_length) / 1024 / 1024, 2
    ) AS total_mib
FROM information_schema.tables
WHERE table_schema = 'noaa_storms'
ORDER BY data_length + index_length DESC;

SELECT
    ROUND(
        SUM(data_length + index_length) / 1024 / 1024, 2
    ) AS database_total_mib
FROM information_schema.tables
WHERE table_schema = 'noaa_storms';