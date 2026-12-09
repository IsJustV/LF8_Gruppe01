"""Monitoring-Agent: misst periodisch und sendet die Daten an den Server.

Start: ``python -m monitor.client --config config/client.ini``
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
import time
from datetime import datetime

from monitor.client.collectors import collect_system_metrics
from monitor.client.sender import Sender
from monitor.client.sensors import SensorError, TemperatureSensor, build_sensor
from monitor.common.config import ConfigError, load_client_config
from monitor.common.logging_setup import setup_logging
from monitor.common.models import Metric, Report, utc_now

log = logging.getLogger("monitor.client")

TEMPERATURE_METRIC = "room_temp_c"


def build_report(
    host: str,
    mountpoints: list[str],
    sensor: TemperatureSensor | None,
    now: datetime | None = None,
) -> Report:
    metrics = collect_system_metrics(mountpoints)
    if sensor is not None:
        try:
            metrics.append(Metric(TEMPERATURE_METRIC, sensor.read()))
        except SensorError as exc:
            log.warning("temperature sensor: %s", exc)
            metrics.append(Metric(TEMPERATURE_METRIC, None, error=str(exc)))
    return Report(host=host, timestamp=now or utc_now(), metrics=metrics)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Monitoring-Client (Agent)")
    parser.add_argument("--config", default="config/client.ini", help="Pfad zur INI-Datei")
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--once", action="store_true", help="Eine Messung durchfuehren und beenden")
    args = parser.parse_args(argv)

    try:
        cfg = load_client_config(args.config)
    except ConfigError as exc:
        print(f"Konfigurationsfehler: {exc}", file=sys.stderr)
        return 2
    setup_logging(cfg.log_file, args.log_level)

    sensor = build_sensor(cfg.sensor)
    if sensor is not None:
        sensor.start()
    sender = Sender(cfg.server_url, cfg.token, cfg.timeout_seconds, cfg.buffer_size, cfg.max_backoff_seconds)

    stop = threading.Event()
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):  # SIGBREAK existiert nur unter Windows
        sig = getattr(signal, name, None)
        if sig is not None:
            signal.signal(sig, lambda *_: stop.set())

    log.info("agent started: host=%s interval=%ss server=%s", cfg.host_name, cfg.interval_seconds, cfg.server_url)
    try:
        while not stop.is_set():
            started = time.monotonic()
            try:
                report = build_report(cfg.host_name, cfg.mountpoints, sensor)
                pending = sender.submit(report)
                log.info("measurement sent=%s pending=%d", pending == 0, pending)
            except Exception:  # eine fehlerhafte Messung darf den Agenten nicht beenden
                log.exception("measurement cycle failed")
            if args.once:
                break
            stop.wait(max(0.0, cfg.interval_seconds - (time.monotonic() - started)))
    finally:
        if sensor is not None:
            sensor.stop()
        log.info("agent stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
