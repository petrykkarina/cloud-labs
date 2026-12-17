import pytest

from telemetry.processing import process


def msg(sensor_type, value, unit):
    return {"sensor_type": sensor_type, "value": value, "unit": unit}


def test_temperature_converts_and_checks_jump():
    r = process(msg("temperature", 20.0, "C"), previous=19.0)
    assert (r.value, r.unit, r.value_alt, r.unit_alt) == (20.0, "C", 68.0, "F")
    assert r.delta == 1.0 and not r.is_anomaly

    r = process(msg("temperature", 212.0, "F"), previous=None)
    assert r.value == 100.0 and not r.in_range and r.is_anomaly
    assert "out of range" in r.anomaly_reason

    r = process(msg("temperature", 30.0, "C"), previous=21.0)
    assert r.in_range and r.is_anomaly and "jump +9" in r.anomaly_reason


def test_humidity_range_and_jump():
    assert not process(msg("humidity", 55.0, "%"), previous=54.0).is_anomaly
    r = process(msg("humidity", 105.0, "%"), previous=99.0)
    assert not r.in_range and r.is_anomaly and r.value_alt is None
    assert process(msg("humidity", 30.0, "%"), previous=55.0).is_anomaly


def test_light_converts_to_foot_candles():
    r = process(msg("light", 1076.39, "lx"), previous=1000.0)
    assert r.unit_alt == "fc" and r.value_alt == pytest.approx(100.0, abs=0.01)
    assert not r.is_anomaly
    assert process(msg("light", -5.0, "lx"), previous=None).is_anomaly


def test_first_measurement_has_no_delta():
    assert process(msg("light", 400.0, "lx"), previous=None).delta is None


def test_unknown_type_is_rejected():
    with pytest.raises(ValueError):
        process(msg("pressure", 1.0, "hPa"), previous=None)
