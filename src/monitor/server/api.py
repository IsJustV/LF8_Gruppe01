"""HTTP-Schnittstelle des Servers (nur Standardbibliothek).

POST /api/v1/metrics   Messdaten eines Clients (JSON, Bearer-Token)
GET  /health           Lebenszeichen des Servers
"""

from __future__ import annotations

import hmac
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from monitor.common.models import Report
from monitor.server.processor import Processor

log = logging.getLogger("monitor.server.api")

MAX_BODY_BYTES = 64 * 1024
METRICS_PATH = "/api/v1/metrics"


class MonitoringHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, token: str, processor: Processor) -> None:
        super().__init__(address, _Handler)
        self.token = token
        self.processor = processor


class _Handler(BaseHTTPRequestHandler):
    server: MonitoringHTTPServer
    server_version = "ServerMonitor/0.1"

    # -- Hilfsfunktionen
    def _reply(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        scheme, _, supplied = header.partition(" ")
        if scheme.lower() != "bearer":
            return False
        return hmac.compare_digest(supplied.strip().encode(), self.server.token.encode())

    def log_message(self, format, *args):  # noqa: A002 - Signatur der Basisklasse
        log.debug("%s - %s", self.address_string(), format % args)

    # -- Routen
    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            self._reply(200, {"status": "ok"})
        else:
            self._reply(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        if self.path != METRICS_PATH:
            self._reply(404, {"error": "not found"})
            return
        if not self._authorized():
            log.warning("unauthorized request from %s", self.address_string())
            self._reply(401, {"error": "unauthorized"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._reply(411, {"error": "Content-Length required"})
            return
        if length <= 0 or length > MAX_BODY_BYTES:
            self._reply(413, {"error": f"body must be 1..{MAX_BODY_BYTES} bytes"})
            return
        try:
            report = Report.from_dict(json.loads(self.rfile.read(length)))
        except (ValueError, UnicodeDecodeError) as exc:  # json.JSONDecodeError ist ein ValueError
            log.warning("rejected invalid report from %s: %s", self.address_string(), exc)
            self._reply(400, {"error": str(exc)})
            return
        try:
            results = self.server.processor.process(report)
        except Exception:
            log.exception("processing failed for host %s", report.host)
            self._reply(500, {"error": "internal error"})
            return
        self._reply(200, {"status": "ok", "results": results})


def create_server(bind: str, port: int, token: str, processor: Processor) -> MonitoringHTTPServer:
    return MonitoringHTTPServer((bind, port), token, processor)
