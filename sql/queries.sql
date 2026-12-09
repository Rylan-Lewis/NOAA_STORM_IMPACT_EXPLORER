-- Execute section by section in Workbench, not the entire file at once.
-- Skip DROP statements when the index is absent.
-- Skip CREATE INDEX statements when the index already exists.
-- To display query results instead of a plan, run SELECT without EXPLAIN ANALYZE.

USE noaa_storms;

-- 1: Which event types have the highest reported damage?
EXPLAIN ANALYZE
SELECT
    t.event_type_name,
    COUNT(*) AS event_count,
    SUM(e.property_damage_usd) AS property_damage,
    SUM(e.crop_damage_usd) AS crop_damage,
    SUM(e.property_damage_usd + e.crop_damage_usd) AS total_damage
FROM storm_events e
JOIN event_types t
    ON e.event_type_id = t.event_type_id
GROUP BY t.event_type_id, t.event_type_name
ORDER BY total_damage DESC
LIMIT 10;

-- 2: States/areas with the most high-impact events
SELECT
    s.state_name,
    COUNT(*) AS high_impact_events,
    SUM(e.property_damage_usd + e.crop_damage_usd) AS total_damage
FROM storm_events e
JOIN jurisdictions j
    ON e.jurisdiction_id = j.jurisdiction_id
JOIN states s
    ON j.state_id = s.state_id
WHERE e.property_damage_usd + e.crop_damage_usd >= 1000000
   OR e.deaths_direct + e.deaths_indirect >= 1
GROUP BY s.state_id, s.state_name
ORDER BY high_impact_events DESC, s.state_name
LIMIT 10;

-- 3. Which event types cause the most reported deaths and injuries by season?
SELECT
    t.event_type_name,
    CASE
        WHEN MONTH(e.begin_datetime) IN (12, 1, 2) THEN 'Winter'
        WHEN MONTH(e.begin_datetime) IN (3, 4, 5) THEN 'Spring'
        WHEN MONTH(e.begin_datetime) IN (6, 7, 8) THEN 'Summer'
        ELSE 'Fall'
    END AS season,
    SUM(e.deaths_direct + e.deaths_indirect) AS deaths,
    SUM(e.injuries_direct + e.injuries_indirect) AS injuries
FROM storm_events e
JOIN event_types t
    ON e.event_type_id = t.event_type_id
GROUP BY t.event_type_id, t.event_type_name, season
ORDER BY deaths DESC, injuries DESC
LIMIT 10;


-- Query 4:Events beginning on May 1, 2024

-- Run the following DROP only if this index already exists.
DROP INDEX idx_events_begin_datetime ON storm_events;
ANALYZE TABLE storm_events;


-- a) before index
EXPLAIN ANALYZE
SELECT
    event_id,
    begin_datetime,
    jurisdiction_id,
    property_damage_usd,
    crop_damage_usd
FROM storm_events
WHERE begin_datetime >= '2024-05-01'
  AND begin_datetime < '2024-05-02'
ORDER BY begin_datetime, event_id;

-- b) create index
CREATE INDEX idx_events_begin_datetime
ON storm_events (begin_datetime);

ANALYZE TABLE storm_events;

-- c) after index
EXPLAIN ANALYZE
SELECT
    event_id,
    begin_datetime,
    jurisdiction_id,
    property_damage_usd,
    crop_damage_usd
FROM storm_events
WHERE begin_datetime >= '2024-05-01'
  AND begin_datetime < '2024-05-02'
ORDER BY begin_datetime, event_id;

-- Query 5: Which events had above-average reported damage?
SELECT
    e.event_id,
    t.event_type_name,
    e.begin_datetime,
    e.property_damage_usd + e.crop_damage_usd AS total_damage
FROM storm_events e
JOIN event_types t
    ON e.event_type_id = t.event_type_id
WHERE e.property_damage_usd + e.crop_damage_usd > (
    SELECT AVG(property_damage_usd + crop_damage_usd)
    FROM storm_events
)
ORDER BY total_damage DESC, e.event_id
LIMIT 10;



-- Query 6: What were the largest reported hailstones during 2020–2025?

-- Run the following DROP only if this index already exists.
DROP INDEX idx_events_type_magnitude ON storm_events;
ANALYZE TABLE storm_events;

-- a) before index
EXPLAIN ANALYZE 
SELECT
    e.event_id,
    e.begin_datetime,
    s.state_name,
    j.jurisdiction_name,
    e.magnitude AS hail_inches,
    e.property_damage_usd + e.crop_damage_usd AS total_damage
FROM storm_events e
JOIN event_types t
    ON e.event_type_id = t.event_type_id
JOIN jurisdictions j
    ON e.jurisdiction_id = j.jurisdiction_id
JOIN states s
    ON j.state_id = s.state_id
WHERE t.event_type_name = 'Hail'
  AND e.magnitude >= 2.0
ORDER BY e.magnitude DESC, e.event_id DESC
LIMIT 25;

-- b) create index
CREATE INDEX idx_events_type_magnitude
ON storm_events (event_type_id, magnitude);

ANALYZE TABLE storm_events;

-- c) after index
EXPLAIN ANALYZE
SELECT
    e.event_id,
    e.begin_datetime,
    s.state_name,
    j.jurisdiction_name,
    e.magnitude AS hail_inches,
    e.property_damage_usd + e.crop_damage_usd AS total_damage
FROM storm_events e
JOIN event_types t
    ON e.event_type_id = t.event_type_id
JOIN jurisdictions j
    ON e.jurisdiction_id = j.jurisdiction_id
JOIN states s
    ON j.state_id = s.state_id
WHERE t.event_type_name = 'Hail'
  AND e.magnitude >= 2.0
ORDER BY e.magnitude DESC, e.event_id DESC
LIMIT 25;


-- Query 7: Which fatality circumstances are most common for direct versus indirect deaths?
SELECT
    ft.fatality_type_name,
    COALESCE(NULLIF(TRIM(f.location), ''), 'Unknown')
        AS fatality_circumstance,
    COUNT(*) AS fatality_count
FROM fatalities f
JOIN fatality_types ft
    ON f.fatality_type_id = ft.fatality_type_id
GROUP BY
    ft.fatality_type_id,
    ft.fatality_type_name,
    COALESCE(NULLIF(TRIM(f.location), ''), 'Unknown')
ORDER BY fatality_count DESC,
         ft.fatality_type_name,
         fatality_circumstance
LIMIT 10;


-- Create this index only if it doesn't exist
CREATE INDEX idx_events_type_date
ON storm_events (event_type_id, begin_datetime);

-- Covering vs non covering index
SHOW INDEX FROM storm_events;
SELECT event_type_id
FROM event_types
WHERE event_type_name = 'Thunderstorm Wind'; 
-- Its event_type_id is 1 in this database.

-- Covering: Can be covered by idx_events_type_date
EXPLAIN ANALYZE
SELECT event_id, begin_datetime
FROM storm_events
WHERE event_type_id = 1
  AND begin_datetime >= '2024-01-01'
  AND begin_datetime < '2025-01-01';
  
-- Non-covering: Not covered by idx_events_type_date: requests damage too
EXPLAIN ANALYZE
SELECT event_id, begin_datetime, property_damage_usd
FROM storm_events
WHERE event_type_id = 1
  AND begin_datetime >= '2024-01-01'
  AND begin_datetime < '2025-01-01';