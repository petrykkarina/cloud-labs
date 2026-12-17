"""Tiny local stand-in for the cloud ingest endpoint (development only).

Checks the x-api-key header and the required fields, answers 202 with an id
or 400/401, and counts what it received, so the emulator can be tested
without any cloud resources:

    INGEST_API_KEY=dev-key python dev_receiver.py          # port 8080
    INGEST_URL=http://127.0.0.1:8080/telemetry INGEST_API_KEY=dev-key python emulator.py
"""

import json
import os
import threading
import time
import uuid
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_KEY = os.environ.get("INGEST_API_KEY", "dev-key")
PORT = int(os.environ.get("PORT", "8080"))
REQUIRED = {"sensor_id", "sensor_type", "value", "unit", "location", "measured_at"}

lock = threading.Lock()
received = Counter()
unique_keys: set[tuple[str, str]] = set()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep-alive, like a real HTTPS endpoint
    def _reply(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802 (http.server naming)
        if self.headers.get("x-api-key") != API_KEY:
            with lock:
                received["401"] += 1
            return self._reply(401, {"error": "invalid or missing x-api-key"})
        try:
            msg = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            missing = REQUIRED - msg.keys()
            if missing:
                raise ValueError(f"missing fields: {sorted(missing)}")
        except (ValueError, AttributeError) as exc:
            with lock:
                received["400"] += 1
            return self._reply(400, {"error": str(exc)})
        with lock:
            received["202"] += 1
            received[msg["sensor_type"]] += 1
            unique_keys.add((msg["sensor_id"], msg["measured_at"]))
        self._reply(202, {"id": str(uuid.uuid4())})

    def log_message(self, *args) -> None:  # silence per-request access log
        pass


def reporter() -> None:
    while True:
        time.sleep(5)
        with lock:
            print(f"received={dict(received)} unique={len(unique_keys)}", flush=True)


if __name__ == "__main__":
    threading.Thread(target=reporter, daemon=True).start()
    print(f"dev receiver on http://127.0.0.1:{PORT}/telemetry", flush=True)
    ThreadingHTTPServer.request_queue_size = 256  # default 5 refuses bursts of connections
    ThreadingHTTPServer((os.environ.get("HOST", "127.0.0.1"), PORT), Handler).serve_forever()
