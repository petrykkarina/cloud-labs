"""IoT sensor emulator.

Simulates several sensors (temperature, humidity, light). Every sensor sends
its measurements as separate HTTP POST requests to the ingest endpoint with
its own interval (20..100 ms, from sensors.toml). The endpoint URL and the API
key come from environment variables.

Every LOG_EVERY_S seconds the emulator logs how many messages were accepted
and how many failed; at the end it prints a final JSON summary.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import signal
import sys
import time
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

MIN_INTERVAL_MS = 20
MAX_INTERVAL_MS = 100
SENSOR_TYPES = {"temperature", "humidity", "light"}

log = logging.getLogger("emulator")


@dataclass
class Sensor:
    id: str
    type: str
    unit: str
    interval_ms: int
    lat: float
    lon: float
    base: float
    step: float
    min: float
    max: float
    value: float = field(init=False)
    last_ts: datetime | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        if self.type not in SENSOR_TYPES:
            raise ValueError(f"{self.id}: unknown type {self.type!r}")
        if not MIN_INTERVAL_MS <= self.interval_ms <= MAX_INTERVAL_MS:
            raise ValueError(
                f"{self.id}: interval_ms={self.interval_ms} is outside "
                f"{MIN_INTERVAL_MS}..{MAX_INTERVAL_MS} ms"
            )
        self.value = self.base

    def next_value(self, anomaly_rate: float) -> float:
        """Random walk inside the physical limits, with rare spikes."""
        self.value += random.uniform(-self.step, self.step)
        # Drift back to the base so a long run does not wander off.
        self.value += (self.base - self.value) * 0.01
        self.value = min(max(self.value, self.min), self.max)
        if random.random() < anomaly_rate:
            # A one-off spike the processing function should flag as anomaly.
            return round(self.value + random.choice([-1, 1]) * self.step * 100, 2)
        return round(self.value, 2)


@dataclass
class Stats:
    accepted: int = 0          # 2xx responses (duplicates included)
    accepted_unique: int = 0   # accepted original measurements (what the DB should hold)
    duplicates_sent: int = 0   # deliberate re-sends of an already sent measurement
    errors: int = 0            # gave up after retries (non-2xx or network error)
    retries: int = 0
    statuses: Counter = field(default_factory=Counter)
    last_error: str = ""

    def snapshot(self) -> dict:
        return {
            "accepted": self.accepted,
            "accepted_unique": self.accepted_unique,
            "duplicates_sent": self.duplicates_sent,
            "errors": self.errors,
            "retries": self.retries,
            "statuses": dict(self.statuses),
        }


@dataclass
class Config:
    url: str
    api_key: str
    duration_s: float
    log_every_s: float
    anomaly_rate: float
    duplicate_rate: float
    max_retries: int
    max_in_flight: int
    timeout_s: float
    sensors: list[Sensor]


def load_config() -> Config:
    url = os.environ.get("INGEST_URL", "").strip()
    api_key = os.environ.get("INGEST_API_KEY", "").strip()
    if not url or not api_key:
        sys.exit("INGEST_URL and INGEST_API_KEY must be set (see README.md)")

    path = Path(os.environ.get("SENSORS_CONFIG", Path(__file__).with_name("sensors.toml")))
    with path.open("rb") as f:
        raw = tomllib.load(f)
    try:
        sensors = [Sensor(**s) for s in raw["sensors"]]
    except (TypeError, ValueError, KeyError) as exc:
        sys.exit(f"bad sensor config {path}: {exc}")
    if len({s.id for s in sensors}) != len(sensors):
        sys.exit("sensor ids must be unique")

    return Config(
        url=url,
        api_key=api_key,
        duration_s=float(os.environ.get("DURATION_S", "0")),  # 0 = until Ctrl+C
        log_every_s=float(os.environ.get("LOG_EVERY_S", "5")),
        anomaly_rate=float(os.environ.get("ANOMALY_RATE", "0.005")),
        duplicate_rate=float(os.environ.get("DUPLICATE_RATE", "0")),
        max_retries=int(os.environ.get("MAX_RETRIES", "2")),
        max_in_flight=int(os.environ.get("MAX_IN_FLIGHT", "20")),
        timeout_s=float(os.environ.get("TIMEOUT_S", "10")),
        sensors=sensors,
    )


def make_message(sensor: Sensor, anomaly_rate: float) -> dict:
    now = datetime.now(timezone.utc)
    now = now.replace(microsecond=now.microsecond // 1000 * 1000)  # whole milliseconds
    # (sensor_id, measured_at) identifies a measurement downstream, so one sensor
    # must never produce two measurements in the same millisecond.
    if sensor.last_ts is not None and now <= sensor.last_ts:
        now = sensor.last_ts + timedelta(milliseconds=1)
    sensor.last_ts = now
    return {
        "sensor_id": sensor.id,
        "sensor_type": sensor.type,
        "value": sensor.next_value(anomaly_rate),
        "unit": sensor.unit,
        "location": {"lat": sensor.lat, "lon": sensor.lon},
        # ISO 8601 in UTC with millisecond precision, e.g. 2026-12-17T21:05:03.123Z
        "measured_at": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
    }


async def post(client: httpx.AsyncClient, cfg: Config, stats: Stats, msg: dict) -> bool:
    """POST one message; retry network errors, 429 and 5xx. True if accepted."""
    for attempt in range(cfg.max_retries + 1):
        if attempt:
            stats.retries += 1
            await asyncio.sleep(0.2 * attempt)
        try:
            resp = await client.post(cfg.url, json=msg, headers={"x-api-key": cfg.api_key})
        except httpx.HTTPError as exc:
            stats.statuses[type(exc).__name__] += 1
            stats.last_error = f"{type(exc).__name__}: {exc}"
            continue
        stats.statuses[resp.status_code] += 1
        if 200 <= resp.status_code < 300:
            stats.accepted += 1
            return True
        stats.last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
        if resp.status_code != 429 and resp.status_code < 500:
            break  # 4xx (bad key, validation error) will not get better on retry
    stats.errors += 1
    return False


async def send(client, cfg, stats, msg: dict, sem: asyncio.Semaphore) -> None:
    try:
        if await post(client, cfg, stats, msg):
            stats.accepted_unique += 1
        if cfg.duplicate_rate and random.random() < cfg.duplicate_rate:
            # Same payload again, as a client retry after a lost response would do.
            # The pipeline must store it only once.
            stats.duplicates_sent += 1
            await post(client, cfg, stats, msg)
    finally:
        sem.release()


async def run_sensor(client, cfg, stats, sensor, stop: asyncio.Event) -> None:
    """Fixed-rate schedule: one message every interval_ms, requests may overlap."""
    interval = sensor.interval_ms / 1000
    sem = asyncio.Semaphore(cfg.max_in_flight)  # back-pressure if the endpoint is slow
    tasks: set[asyncio.Task] = set()
    next_tick = time.monotonic()
    while not stop.is_set():
        await sem.acquire()  # wait here if max_in_flight requests are still running
        # The measurement is taken at its scheduled tick, not when the request starts.
        msg = make_message(sensor, cfg.anomaly_rate)
        task = asyncio.create_task(send(client, cfg, stats, msg, sem))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        next_tick += interval
        delay = next_tick - time.monotonic()
        if delay > 0:
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except TimeoutError:
                pass
        else:
            next_tick = time.monotonic()  # we are late, do not try to catch up in a burst
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


async def report(cfg, stats, stop: asyncio.Event, started: float) -> None:
    prev = 0
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=cfg.log_every_s)
        except TimeoutError:
            pass
        rate = (stats.accepted - prev) / cfg.log_every_s
        prev = stats.accepted
        log.info(
            "elapsed=%.0fs accepted=%d errors=%d retries=%d dup_sent=%d rate=%.1f/s%s",
            time.monotonic() - started, stats.accepted, stats.errors, stats.retries,
            stats.duplicates_sent, rate,
            f" last_error={stats.last_error!r}" if stats.errors else "",
        )


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no line per request
    cfg = load_config()
    stats = Stats()
    stop = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    if cfg.duration_s > 0:
        loop.call_later(cfg.duration_s, stop.set)

    log.info(
        "sending to %s, duration=%s, sensors: %s", cfg.url,
        f"{cfg.duration_s:.0f}s" if cfg.duration_s else "until stopped",
        ", ".join(f"{s.id}({s.type}, {s.interval_ms} ms)" for s in cfg.sensors),
    )
    started = time.monotonic()
    limits = httpx.Limits(max_connections=cfg.max_in_flight * len(cfg.sensors))
    async with httpx.AsyncClient(timeout=cfg.timeout_s, limits=limits) as client:
        await asyncio.gather(
            report(cfg, stats, stop, started),
            *(run_sensor(client, cfg, stats, s, stop) for s in cfg.sensors),
        )
    elapsed = time.monotonic() - started
    summary = {"elapsed_s": round(elapsed, 1), **stats.snapshot()}
    log.info("SUMMARY %s", json.dumps(summary))


if __name__ == "__main__":
    asyncio.run(main())
