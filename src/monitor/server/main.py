"""Einstiegspunkt des Monitoring-Servers: ``python -m monitor.server --config config/server.ini``."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading

from monitor.alert.notifier import Notifier
from monitor.common.config import ConfigError, load_server_config
from monitor.common.logging_setup import setup_logging
from monitor.server.api import create_server
from monitor.server.processor import Processor
from monitor.server.state import HostRegistry

log = logging.getLogger("monitor.server")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Monitoring-Server")
    parser.add_argument("--config", default="config/server.ini", help="Pfad zur INI-Datei")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)

    try:
        cfg = load_server_config(args.config)
    except ConfigError as exc:
        print(f"Konfigurationsfehler: {exc}", file=sys.stderr)
        return 2
    setup_logging(cfg.log_file, args.log_level)

    processor = Processor(cfg.thresholds, Notifier(cfg.alert), HostRegistry(), cfg.heartbeat_timeout_seconds)
    server = create_server(cfg.bind, cfg.port, cfg.token, processor)

    stop = threading.Event()

    def heartbeat_loop() -> None:
        while not stop.wait(cfg.heartbeat_check_seconds):
            try:
                processor.check_heartbeats()
            except Exception:
                log.exception("heartbeat check failed")

    threading.Thread(target=heartbeat_loop, name="heartbeat", daemon=True).start()

    def request_shutdown(signum, frame):  # noqa: ARG001
        log.info("shutdown requested")
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)

    log.info("server listening on %s:%s (alerts %s)", cfg.bind, cfg.port,
             "enabled" if cfg.alert.enabled else "disabled")
    try:
        server.serve_forever()
    finally:
        stop.set()
        server.server_close()
        log.info("server stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
