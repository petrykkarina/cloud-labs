-- One table for all sensor types (see docs/DATA.md for the reasoning).
-- Applied by the functions on first connection (CREATE ... IF NOT EXISTS),
-- because the database has no public endpoint to run migrations from a laptop.

CREATE TABLE IF NOT EXISTS measurements (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sensor_id      text             NOT NULL,
    sensor_type    text             NOT NULL
                   CHECK (sensor_type IN ('temperature', 'humidity', 'light')),
    measured_at    timestamptz      NOT NULL,
    -- value after processing, in the canonical unit of its type (C, %, lx)
    value          double precision NOT NULL,
    unit           text             NOT NULL,
    -- the same value in a secondary unit (F for temperature, fc for light)
    value_alt      double precision,
    unit_alt       text,
    -- what the sensor actually sent
    raw_value      double precision NOT NULL,
    raw_unit       text             NOT NULL,
    -- change since the previous measurement of the same sensor
    delta          double precision,
    in_range       boolean          NOT NULL,
    is_anomaly     boolean          NOT NULL,
    anomaly_reason text,
    lat            double precision NOT NULL,
    lon            double precision NOT NULL,
    message_id     text             NOT NULL,   -- id returned by the ingest (202)
    received_at    timestamptz      NOT NULL,   -- when the ingest accepted it
    processed_at   timestamptz      NOT NULL DEFAULT now(),

    -- Idempotency: a measurement is identified by sensor + time. A redelivered
    -- or re-sent message hits this constraint and INSERT ... ON CONFLICT DO
    -- NOTHING skips it. The unique index behind it, (sensor_id, measured_at),
    -- also serves the history query "WHERE sensor_id = ? AND measured_at
    -- BETWEEN ? AND ? ORDER BY measured_at DESC" (index scan backward).
    CONSTRAINT measurements_sensor_time_key UNIQUE (sensor_id, measured_at)
);
