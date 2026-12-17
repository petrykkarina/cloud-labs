"""PostgreSQL access for the functions.

Connections are the scarce resource of a serverless + relational setup: every
function instance opens its own connections, and Flex Consumption may run
several instances at once, while the B1ms server allows only ~50 connections.
So each instance keeps ONE small pool (DB_POOL_MAX, default 3), created lazily
and reused by all invocations on that instance, and the function app is capped
at maximum_instance_count instances in Terraform. See docs/DATA.md.
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)

_pool: ConnectionPool | None = None
_lock = threading.Lock()
_SCHEMA = (Path(__file__).with_name("schema.sql")).read_text()
_SCHEMA_LOCK_ID = 727301  # arbitrary constant for pg_advisory_xact_lock


def pool() -> ConnectionPool:
    """One pool per worker process, opened on first use (not at import time)."""
    global _pool
    if _pool is None:
        with _lock:
            if _pool is None:
                p = ConnectionPool(
                    conninfo=os.environ["DATABASE_URL"],
                    min_size=1,
                    max_size=int(os.environ.get("DB_POOL_MAX", "3")),
                    max_idle=120,          # close idle connections after 2 min
                    timeout=15,            # wait at most 15 s for a free connection
                    check=ConnectionPool.check_connection,  # drop broken ones
                    kwargs={"connect_timeout": 10, "application_name": "iot-functions"},
                    open=True,
                )
                _ensure_schema(p)
                _pool = p
    return _pool


def _ensure_schema(p: ConnectionPool) -> None:
    with p.connection() as conn, conn.transaction():
        # Several instances may start at once; only one runs the DDL at a time.
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK_ID,))
        conn.execute(_SCHEMA)
    log.info("database schema ensured")


def previous_value(conn, sensor_id: str, measured_at: str) -> float | None:
    row = conn.execute(
        """SELECT value FROM measurements
           WHERE sensor_id = %s AND measured_at < %s
           ORDER BY measured_at DESC LIMIT 1""",
        (sensor_id, measured_at),
    ).fetchone()
    return None if row is None else row[0]


def insert_measurement(conn, msg: dict, result: dict, message_id: str, received_at: str) -> bool:
    """Insert once. False means this measurement is already stored (duplicate)."""
    row = conn.execute(
        """INSERT INTO measurements (
               sensor_id, sensor_type, measured_at, value, unit, value_alt, unit_alt,
               raw_value, raw_unit, delta, in_range, is_anomaly, anomaly_reason,
               lat, lon, message_id, received_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (sensor_id, measured_at) DO NOTHING
           RETURNING id""",
        (
            msg["sensor_id"], msg["sensor_type"], msg["measured_at"],
            result["value"], result["unit"], result["value_alt"], result["unit_alt"],
            msg["value"], msg["unit"], result["delta"], result["in_range"],
            result["is_anomaly"], result["anomaly_reason"],
            msg["location"]["lat"], msg["location"]["lon"], message_id, received_at,
        ),
    ).fetchone()
    return row is not None


def history(sensor_id: str, since: datetime, until: datetime, limit: int) -> list[dict]:
    with pool().connection() as conn:
        cur = conn.cursor(row_factory=dict_row)
        rows = cur.execute(
            """SELECT sensor_id, sensor_type, measured_at, value, unit, value_alt, unit_alt,
                      raw_value, raw_unit, delta, in_range, is_anomaly, anomaly_reason,
                      lat, lon, message_id, processed_at
               FROM measurements
               WHERE sensor_id = %s AND measured_at >= %s AND measured_at <= %s
               ORDER BY measured_at DESC
               LIMIT %s""",
            (sensor_id, since, until, limit),
        ).fetchall()
    return rows


def stats() -> dict:
    """Numbers for the demo: rows, duplicates, anomalies, processing latency."""
    with pool().connection() as conn:
        cur = conn.cursor(row_factory=dict_row)
        totals = cur.execute(
            """SELECT count(*)                                    AS rows,
                      count(DISTINCT (sensor_id, measured_at))     AS distinct_measurements,
                      count(*) - count(DISTINCT message_id)        AS duplicate_message_ids,
                      count(*) FILTER (WHERE is_anomaly)           AS anomalies,
                      count(*) FILTER (WHERE NOT in_range)         AS out_of_range,
                      min(measured_at)                             AS first_measured_at,
                      max(measured_at)                             AS last_measured_at,
                      round(avg(extract(epoch FROM processed_at - received_at))::numeric, 3)
                                                                   AS avg_ingest_to_db_s
               FROM measurements"""
        ).fetchone()
        by_sensor = cur.execute(
            """SELECT sensor_id, sensor_type, count(*) AS rows,
                      count(*) FILTER (WHERE is_anomaly) AS anomalies,
                      max(measured_at) AS last_measured_at
               FROM measurements GROUP BY sensor_id, sensor_type ORDER BY sensor_id"""
        ).fetchall()
        conns = cur.execute(
            """SELECT count(*) AS connections,
                      current_setting('max_connections')::int AS max_connections
               FROM pg_stat_activity
               WHERE application_name = 'iot-functions'"""
        ).fetchone()
    return {**totals, "by_sensor": by_sensor, **conns}
