CREATE DATABASE IF NOT EXISTS noaa_storms
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE noaa_storms;

CREATE TABLE IF NOT EXISTS episodes (
    episode_id BIGINT PRIMARY KEY,
    source_year SMALLINT NOT NULL,
    source_file VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS states (
    state_id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    state_code VARCHAR(64) NOT NULL UNIQUE,
    state_name VARCHAR(100) NULL
);

CREATE TABLE IF NOT EXISTS event_types (
    event_type_id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    event_type_name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS event_sources (
    source_id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    source_name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS jurisdictions (
    jurisdiction_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    state_id SMALLINT UNSIGNED NOT NULL,
    jurisdiction_type ENUM('COUNTY','ZONE','OTHER') NOT NULL,
    jurisdiction_code VARCHAR(32) NULL,
    jurisdiction_name VARCHAR(150) NOT NULL,
    UNIQUE KEY uq_jurisdiction (state_id, jurisdiction_type, jurisdiction_code, jurisdiction_name),
    CONSTRAINT fk_jurisdiction_state FOREIGN KEY (state_id) REFERENCES states(state_id)
);

CREATE TABLE IF NOT EXISTS storm_events (
    event_id BIGINT PRIMARY KEY,
    episode_id BIGINT NOT NULL,
    event_type_id SMALLINT UNSIGNED NOT NULL,
    jurisdiction_id INT UNSIGNED NOT NULL,
    source_id SMALLINT UNSIGNED NOT NULL,
    begin_datetime DATETIME NOT NULL,
    end_datetime DATETIME NULL,
    magnitude DECIMAL(12,3) NULL,
    magnitude_type VARCHAR(32) NULL,
    injuries_direct INT UNSIGNED NOT NULL DEFAULT 0,
    injuries_indirect INT UNSIGNED NOT NULL DEFAULT 0,
    deaths_direct INT UNSIGNED NOT NULL DEFAULT 0,
    deaths_indirect INT UNSIGNED NOT NULL DEFAULT 0,
    property_damage_usd DECIMAL(20,2) NOT NULL DEFAULT 0,
    crop_damage_usd DECIMAL(20,2) NOT NULL DEFAULT 0,
    source_year SMALLINT NOT NULL,
    CONSTRAINT fk_event_episode FOREIGN KEY (episode_id) REFERENCES episodes(episode_id),
    CONSTRAINT fk_event_type FOREIGN KEY (event_type_id) REFERENCES event_types(event_type_id),
    CONSTRAINT fk_event_jurisdiction FOREIGN KEY (jurisdiction_id) REFERENCES jurisdictions(jurisdiction_id),
    CONSTRAINT fk_event_source FOREIGN KEY (source_id) REFERENCES event_sources(source_id)
);

CREATE TABLE IF NOT EXISTS event_locations (
    event_id BIGINT NOT NULL,
    location_index SMALLINT UNSIGNED NOT NULL,
    location_text VARCHAR(255) NOT NULL,
    latitude DECIMAL(9,6) NULL,
    longitude DECIMAL(9,6) NULL,
    CONSTRAINT pk_event_locations PRIMARY KEY (event_id, location_index),
    CONSTRAINT fk_location_event FOREIGN KEY (event_id) REFERENCES storm_events(event_id)
);

CREATE TABLE IF NOT EXISTS fatality_types (
    fatality_type_id SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    fatality_type_name VARCHAR(80) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS fatalities (
    fatality_id BIGINT PRIMARY KEY,
    event_id BIGINT NOT NULL,
    fatality_type_id SMALLINT UNSIGNED NOT NULL,
    fatality_date DATE NULL,
    age TINYINT UNSIGNED NULL,
    sex CHAR(1) NULL,
    location VARCHAR(255) NULL,
    CONSTRAINT fk_fatality_event FOREIGN KEY (event_id) REFERENCES storm_events(event_id),
    CONSTRAINT fk_fatality_type FOREIGN KEY (fatality_type_id) REFERENCES fatality_types(fatality_type_id)
);

-- These foreign-key indexes support the joins in the workload.
CREATE INDEX idx_events_episode ON storm_events(episode_id);
CREATE INDEX idx_events_type ON storm_events(event_type_id);
CREATE INDEX idx_events_jurisdiction ON storm_events(jurisdiction_id);
CREATE INDEX idx_events_source ON storm_events(source_id);
CREATE INDEX idx_fatalities_event ON fatalities(event_id);
CREATE INDEX idx_fatalities_type ON fatalities(fatality_type_id);

