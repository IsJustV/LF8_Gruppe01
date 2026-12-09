"""Verarbeitung eines Reports: bewerten, loggen, Alert-Modul aufrufen."""

from __future__ import annotations

import logging
from typing import Protocol

from monitor.alert.notifier import AlertEvent
from monitor.common.models import Level, Report, Thresholds
from monitor.server.evaluator import evaluate
from monitor.server.state import HostRegistry

log = logging.getLogger("monitor.server")

# Zuordnung der Eskalationsstufen auf Python-Logging-Level (WARNING und CRITICAL gibt es dort schon)
_LOG_LEVEL = {
    Level.OK: logging.INFO,
    Level.WARNING: logging.WARNING,
    Level.CRITICAL: logging.CRITICAL,
    Level.UNKNOWN: logging.WARNING,
}


class AlertSink(Protocol):
    def notify_critical(self, event: AlertEvent) -> bool: ...
    def notify_recovered(self, event: AlertEvent) -> bool: ...


class Processor:
    def __init__(
        self,
        thresholds: dict[str, Thresholds],
        notifier: AlertSink,
        registry: HostRegistry,
        heartbeat_timeout: float,
    ) -> None:
        self._thresholds = thresholds
        self._notifier = notifier
        self._registry = registry
        self._heartbeat_timeout = heartbeat_timeout

    def process(self, report: Report) -> list[dict]:
        ts = report.timestamp.strftime("%Y-%m-%dT%H:%M:%SZ")
        if self._registry.touch(report.host):
            log.info("host=%s heartbeat restored", report.host)
            self._notifier.notify_recovered(
                AlertEvent(report.host, "heartbeat", "", "Client sendet wieder Daten")
            )

        results = []
        for metric in report.metrics:
            limits = self._thresholds.get(metric.name)
            label = metric.label or "-"
            if limits is None:
                log.warning("host=%s metric=%s label=%s no thresholds configured, ignored",
                            report.host, metric.name, label)
                results.append({"metric": metric.name, "label": metric.label, "level": "IGNORED"})
                continue

            level = evaluate(metric.value, limits)
            message = (
                f"host={report.host} metric={metric.name} label={label} value={metric.value} "
                f"level={level.name} limits={limits.warning:g}/{limits.critical:g} ts={ts}"
            )
            if metric.error:
                message += f" error={metric.error!r}"
            log.log(_LOG_LEVEL[level], message)

            event = AlertEvent(
                report.host, metric.name, metric.label,
                self._summary(metric.name, metric.value, limits, level),
                detail=f"Messzeitpunkt (Client): {ts}" + (f"\nFehler: {metric.error}" if metric.error else ""),
            )
            if level is Level.CRITICAL:
                self._notifier.notify_critical(event)
            elif level in (Level.OK, Level.WARNING):
                self._notifier.notify_recovered(event)
            # UNKNOWN (z. B. Sensorausfall) hebt einen aktiven Alarm bewusst NICHT auf.
            results.append({"metric": metric.name, "label": metric.label, "level": level.name})
        return results

    def check_heartbeats(self) -> None:
        """Periodisch aufrufen. Meldet Clients, die laenger als der Timeout nichts gesendet haben."""
        for host, age, is_new in self._registry.silent_hosts(self._heartbeat_timeout):
            if is_new:
                log.critical("host=%s metric=heartbeat level=CRITICAL no data for %.0fs", host, age)
            # Immer aufrufen: die Entprellung uebernimmt das Alert-Modul (inkl. Retry bei SMTP-Fehler).
            self._notifier.notify_critical(
                AlertEvent(host, "heartbeat", "", f"Keine Daten seit {age:.0f} s (Client verstummt)")
            )

    @staticmethod
    def _summary(name: str, value: float | None, limits: Thresholds, level: Level) -> str:
        if value is None:
            return f"{name}: kein Messwert"
        if level is Level.CRITICAL:
            return f"{name} = {value:g} (kritisch > {limits.critical:g})"
        return f"{name} = {value:g}"
