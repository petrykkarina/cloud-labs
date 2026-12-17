"""Schema of one measurement message and its validation.

Used twice: by the ingest function (reject bad requests with 400 before they
reach the queue) and by the processor (defence in depth: a message that is
somehow invalid fails and, after 3 deliveries, goes to the dead-letter queue).
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

# sensor_type -> allowed units of the incoming value
SENSOR_UNITS: dict[str, set[str]] = {
    "temperature": {"C", "F"},
    "humidity": {"%"},
    "light": {"lx"},
}

SENSOR_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# Measurements from the future are clock errors; allow a little skew.
MAX_CLOCK_SKEW = timedelta(minutes=5)


class ValidationError(ValueError):
    """Carries a list of human-readable problems for the 400 response."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _is_number(v: object) -> bool:
    # bool is a subclass of int in Python, but true/false is not a measurement.
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def parse_utc(value: object) -> datetime:
    """ISO 8601 with an explicit UTC offset (Z or +00:00)."""
    if not isinstance(value, str):
        raise ValueError("must be a string")
    try:
        ts = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("is not ISO 8601") from None
    if ts.tzinfo is None or ts.utcoffset() != timedelta(0):
        raise ValueError("must be in UTC (suffix Z or +00:00)")
    return ts.astimezone(timezone.utc)


def validate(msg: object, now: datetime | None = None) -> dict:
    """Return a normalised copy of the message or raise ValidationError."""
    if not isinstance(msg, dict):
        raise ValidationError(["body must be a JSON object"])
    errors: list[str] = []

    sensor_id = msg.get("sensor_id")
    if not isinstance(sensor_id, str) or not SENSOR_ID_RE.match(sensor_id):
        errors.append("sensor_id: required string, 1-64 chars [A-Za-z0-9._-]")

    sensor_type = msg.get("sensor_type")
    if sensor_type not in SENSOR_UNITS:
        errors.append(f"sensor_type: must be one of {sorted(SENSOR_UNITS)}")

    value = msg.get("value")
    if not _is_number(value):
        errors.append("value: required finite number")

    unit = msg.get("unit")
    if not isinstance(unit, str) or not unit:
        errors.append("unit: required string")
    elif sensor_type in SENSOR_UNITS and unit not in SENSOR_UNITS[sensor_type]:
        errors.append(f"unit: for {sensor_type} must be one of {sorted(SENSOR_UNITS[sensor_type])}")

    location = msg.get("location")
    lat = lon = None
    if not isinstance(location, dict):
        errors.append("location: required object with lat and lon")
    else:
        lat, lon = location.get("lat"), location.get("lon")
        if not _is_number(lat) or not -90 <= lat <= 90:
            errors.append("location.lat: number in -90..90")
        if not _is_number(lon) or not -180 <= lon <= 180:
            errors.append("location.lon: number in -180..180")

    measured_at = None
    try:
        measured_at = parse_utc(msg.get("measured_at"))
        if measured_at > (now or datetime.now(timezone.utc)) + MAX_CLOCK_SKEW:
            errors.append("measured_at: is in the future")
    except ValueError as exc:
        errors.append(f"measured_at: {exc}")

    if errors:
        raise ValidationError(errors)

    return {
        "sensor_id": sensor_id,
        "sensor_type": sensor_type,
        "value": float(value),
        "unit": unit,
        "location": {"lat": float(lat), "lon": float(lon)},
        "measured_at": measured_at.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
    }
