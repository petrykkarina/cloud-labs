"""Business logic of the processor: one dispatcher, one branch per sensor_type.

Pure functions without I/O, so they are unit-tested without Azure or a
database. The previous value of the same sensor is looked up by the caller
(function_app.py) and passed in.

What every branch does:
  temperature: Fahrenheit -> Celsius if needed, Celsius -> Fahrenheit as the
               secondary unit, range check, jump from the previous value
  humidity:    range check 0..100 %, jump from the previous value
  light:       lux -> foot-candles, range check, jump from the previous value
A measurement is an anomaly if it is outside the physical range of the device
or jumped more than allowed since the previous measurement of this sensor.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

LUX_PER_FOOT_CANDLE = 10.763910417


@dataclass(frozen=True)
class Rule:
    unit: str          # canonical unit stored in the database
    min: float         # physical range of the device
    max: float
    max_jump: float    # max plausible change between two consecutive measurements


RULES: dict[str, Rule] = {
    "temperature": Rule(unit="C", min=-40.0, max=85.0, max_jump=5.0),
    "humidity": Rule(unit="%", min=0.0, max=100.0, max_jump=10.0),
    "light": Rule(unit="lx", min=0.0, max=100_000.0, max_jump=1_000.0),
}


@dataclass
class Result:
    value: float                 # in the canonical unit
    unit: str
    value_alt: float | None      # same value in a secondary unit
    unit_alt: str | None
    delta: float | None          # value - previous value (None for the first one)
    in_range: bool
    is_anomaly: bool
    anomaly_reason: str | None

    def as_dict(self) -> dict:
        return asdict(self)


def _check(value: float, rule: Rule, previous: float | None) -> tuple[float | None, bool, list[str]]:
    reasons = []
    in_range = rule.min <= value <= rule.max
    if not in_range:
        reasons.append(f"out of range {rule.min:g}..{rule.max:g} {rule.unit}")
    delta = None if previous is None else round(value - previous, 3)
    if delta is not None and abs(delta) > rule.max_jump:
        reasons.append(f"jump {delta:+g} {rule.unit} > {rule.max_jump:g}")
    return delta, in_range, reasons


def _result(value, rule, value_alt, unit_alt, previous) -> Result:
    delta, in_range, reasons = _check(value, rule, previous)
    return Result(
        value=round(value, 3),
        unit=rule.unit,
        value_alt=None if value_alt is None else round(value_alt, 3),
        unit_alt=unit_alt,
        delta=delta,
        in_range=in_range,
        is_anomaly=bool(reasons),
        anomaly_reason="; ".join(reasons) or None,
    )


def process_temperature(msg: dict, previous: float | None) -> Result:
    value = msg["value"]
    if msg["unit"] == "F":
        value = (value - 32) * 5 / 9
    return _result(value, RULES["temperature"], value * 9 / 5 + 32, "F", previous)


def process_humidity(msg: dict, previous: float | None) -> Result:
    return _result(msg["value"], RULES["humidity"], None, None, previous)


def process_light(msg: dict, previous: float | None) -> Result:
    value = msg["value"]
    return _result(value, RULES["light"], value / LUX_PER_FOOT_CANDLE, "fc", previous)


HANDLERS = {
    "temperature": process_temperature,
    "humidity": process_humidity,
    "light": process_light,
}


def process(msg: dict, previous: float | None) -> Result:
    """Dispatcher: route the validated message to the branch of its sensor_type."""
    try:
        handler = HANDLERS[msg["sensor_type"]]
    except KeyError:
        raise ValueError(f"no handler for sensor_type {msg.get('sensor_type')!r}") from None
    return handler(msg, previous)
