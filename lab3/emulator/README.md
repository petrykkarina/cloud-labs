# Sensor emulator

Emulates three sensors of different types. Each one sends every measurement
as a separate `POST` request with a JSON body to the ingest endpoint:

| Sensor id       | Type          | Parameter         | Unit |
|-----------------|---------------|-------------------|------|
| `temp-lviv-01`  | `temperature` | air temperature   | `C`  |
| `hum-lviv-01`   | `humidity`    | relative humidity | `%`  |
| `light-lviv-01` | `light`       | illuminance       | `lx` |

Message example:

```json
{
  "sensor_id": "temp-lviv-01",
  "sensor_type": "temperature",
  "value": 21.37,
  "unit": "C",
  "location": {"lat": 49.8397, "lon": 24.0297},
  "measured_at": "2026-12-17T21:05:03.123Z"
}
```

Values follow a random walk inside the physical limits of the device. A small
share of measurements (`ANOMALY_RATE`) is a deliberate spike, so the
processing function has something to flag as an anomaly.

## Configuration

Sensors live in [`sensors.toml`](sensors.toml): id, type, unit, coordinates
and `interval_ms`, the pause between two measurements of this sensor. The
interval must be in the range **20..100 ms** (100 ms by default); the emulator
refuses to start otherwise.

The address and the key come only from environment variables, so they never
end up in git:

| Variable          | Default        | Meaning                                                  |
|-------------------|----------------|----------------------------------------------------------|
| `INGEST_URL`      | required       | ingest endpoint, e.g. `https://<app>.azurewebsites.net/telemetry` |
| `INGEST_API_KEY`  | required       | value of the `x-api-key` header                           |
| `DURATION_S`      | `0`            | stop after N seconds (`0` = until Ctrl+C)                 |
| `LOG_EVERY_S`     | `5`            | how often counters are written to the log                 |
| `ANOMALY_RATE`    | `0.005`        | share of spiked values                                    |
| `DUPLICATE_RATE`  | `0`            | share of measurements sent twice (tests idempotency)      |
| `MAX_RETRIES`     | `2`            | retries for network errors, 429 and 5xx                   |
| `MAX_IN_FLIGHT`   | `20`           | parallel requests per sensor before it waits              |
| `SENSORS_CONFIG`  | `sensors.toml` | path to another sensor file                               |

## Log

Every `LOG_EVERY_S` seconds:

```
elapsed=10s accepted=1507 errors=0 retries=0 dup_sent=14 rate=152.0/s
```

At the end (timer or Ctrl+C) a summary line:

```
SUMMARY {"elapsed_s": 15.0, "accepted": 2251, "accepted_unique": 2229, "duplicates_sent": 22, "errors": 0, ...}
```

`accepted_unique` is the number of distinct measurements the endpoint
accepted, i.e. how many rows must appear in the database.

## Run locally

```bash
cd lab3/emulator
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt

# without the cloud: local stand-in receiver
INGEST_API_KEY=dev-key .venv/bin/python dev_receiver.py &
INGEST_URL=http://127.0.0.1:8080/telemetry INGEST_API_KEY=dev-key DURATION_S=30 \
  .venv/bin/python emulator.py

# against Azure (values from terraform output in lab3/terraform)
export INGEST_URL=$(terraform -chdir=../terraform output -raw ingest_url)
export INGEST_API_KEY=$(terraform -chdir=../terraform output -raw ingest_api_key)
DURATION_S=420 .venv/bin/python emulator.py
```

## Run in Docker

```bash
docker build -t lab3-emulator .
docker run --rm -e INGEST_URL -e INGEST_API_KEY -e DURATION_S=420 lab3-emulator
```

To reach the local `dev_receiver.py` from the container, start it with
`HOST=0.0.0.0` and use `INGEST_URL=http://host.docker.internal:8080/telemetry`.
