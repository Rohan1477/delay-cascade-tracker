-- The contract between the pipeline (writes) and the API (reads).
--
-- Times ending _utc look like '2026-09-03T12:00Z' and are used for ordering.
-- Times ending _local carry their UTC offset, like '2026-09-03T08:00-04:00', so one
-- value gives both the clock time at the airport and the exact instant.
-- Delays are whole minutes and signed: negative means early.

CREATE TABLE flights (
    flight_id           INTEGER PRIMARY KEY,
    flight_date         TEXT    NOT NULL,  -- operating day, 'YYYY-MM-DD'
    tail                TEXT    NOT NULL,
    flight_number       TEXT    NOT NULL,
    origin              TEXT    NOT NULL,
    dest                TEXT    NOT NULL,
    day_seq             INTEGER NOT NULL,  -- 1, 2, 3... by actual departure within tail and day
    chain_id            INTEGER NOT NULL,  -- unique across the database
    break_before        TEXT CHECK (break_before IN ('airport_mismatch', 'long_ground', 'other_date')),
                                           -- why a new chain starts here; NULL if it does not,
                                           -- or if this is the first leg of the day
    crs_dep_utc         TEXT    NOT NULL,
    dep_utc             TEXT    NOT NULL,
    crs_arr_utc         TEXT    NOT NULL,
    arr_utc             TEXT    NOT NULL,
    crs_dep_local       TEXT    NOT NULL,
    dep_local           TEXT    NOT NULL,
    crs_arr_local       TEXT    NOT NULL,
    arr_local           TEXT    NOT NULL,
    dep_delay           INTEGER NOT NULL,
    arr_delay           INTEGER NOT NULL,
    carrier_delay       INTEGER,           -- BTS fills the five causes only when arr_delay >= 15
    weather_delay       INTEGER,
    nas_delay           INTEGER,
    security_delay      INTEGER,
    late_aircraft_delay INTEGER,
    UNIQUE (tail, flight_date, day_seq)
);

-- One row per consecutive pair of legs inside a chain. Breaks produce no turn.
CREATE TABLE turns (
    prev_flight_id     INTEGER NOT NULL REFERENCES flights (flight_id),
    next_flight_id     INTEGER PRIMARY KEY REFERENCES flights (flight_id),
    airport            TEXT    NOT NULL,
    incoming_arr_delay INTEGER NOT NULL,
    sched_ground_min   INTEGER NOT NULL,
    next_dep_delay     INTEGER NOT NULL,
    absorbed_min       INTEGER NOT NULL,   -- incoming_arr_delay - next_dep_delay
    excluded_reason    TEXT CHECK (excluded_reason IN ('short_ground'))
                                           -- set when left out of absorption figures and the model
);

CREATE TABLE cascades (
    cascade_id           INTEGER PRIMARY KEY,
    flight_date          TEXT    NOT NULL,
    tail                 TEXT    NOT NULL,
    root_flight_id       INTEGER NOT NULL REFERENCES flights (flight_id),
    last_flight_id       INTEGER NOT NULL REFERENCES flights (flight_id),
    downstream_legs      INTEGER NOT NULL,
    downstream_delay_min INTEGER NOT NULL  -- sum of dep_delay over the downstream legs
);
CREATE INDEX cascades_by_day ON cascades (flight_date, downstream_delay_min DESC);

-- Precomputed results for GET /summary. One JSON value per key:
-- meta, row_counts, absorption_by_hub, cascade_starts_by_hour, model.
CREATE TABLE summary (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
