from datetime import datetime, timezone

import pytest

from telemetry.validation import ValidationError, validate

NOW = datetime(2026, 12, 17, 21, 0, tzinfo=timezone.utc)


def good(**over):
    msg = {
        "sensor_id": "temp-lviv-01",
        "sensor_type": "temperature",
        "value": 21.5,
        "unit": "C",
        "location": {"lat": 49.84, "lon": 24.03},
        "measured_at": "2026-12-17T20:59:59.123Z",
    }
    msg.update(over)
    return msg


def errors_of(msg):
    with pytest.raises(ValidationError) as e:
        validate(msg, now=NOW)
    return " | ".join(e.value.errors)


def test_valid_message_is_normalised():
    out = validate(good(value=21, measured_at="2026-12-17T20:59:59.123+00:00"), now=NOW)
    assert out["value"] == 21.0 and isinstance(out["value"], float)
    assert out["measured_at"] == "2026-12-17T20:59:59.123Z"


@pytest.mark.parametrize("field,value,expected", [
    ("sensor_id", "", "sensor_id"),
    ("sensor_id", 42, "sensor_id"),
    ("sensor_type", "pressure", "sensor_type"),
    ("value", "21.5", "value"),
    ("value", True, "value"),
    ("value", float("nan"), "value"),
    ("unit", "lx", "unit: for temperature"),
    ("location", {"lat": 91, "lon": 0}, "location.lat"),
    ("location", {"lat": 0}, "location.lon"),
    ("location", "Lviv", "location"),
    ("measured_at", "2026-12-17 20:59:59", "UTC"),
    ("measured_at", "2026-12-17T22:59:59+02:00", "UTC"),
    ("measured_at", "yesterday", "ISO 8601"),
    ("measured_at", "2026-12-17T22:00:00Z", "future"),
])
def test_invalid_fields(field, value, expected):
    assert expected in errors_of(good(**{field: value}))


def test_missing_fields_are_all_reported():
    errs = errors_of({})
    for f in ("sensor_id", "sensor_type", "value", "unit", "location", "measured_at"):
        assert f in errs


def test_body_must_be_object():
    assert "JSON object" in errors_of([1, 2])
