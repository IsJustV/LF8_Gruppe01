"""Erfassung der Systemparameter mit psutil. Ein Fehler bei einer Metrik stoppt die anderen nicht."""

from __future__ import annotations

import logging

import psutil

from monitor.common.models import Metric

log = logging.getLogger("monitor.client")


def collect_system_metrics(mountpoints: list[str]) -> list[Metric]:
    metrics: list[Metric] = []
    metrics.append(_safe("cpu_percent", "", lambda: psutil.cpu_percent(interval=1)))
    metrics.append(_safe("ram_percent", "", lambda: psutil.virtual_memory().percent))
    for mount in mountpoints:
        metrics.append(_safe("disk_percent", mount, lambda m=mount: psutil.disk_usage(m).percent))
    return metrics


def _safe(name: str, label: str, read) -> Metric:
    try:
        return Metric(name, float(read()), label)
    except Exception as exc:  # psutil kann je nach OS verschiedene Fehler werfen
        log.warning("cannot read %s %s: %s", name, label, exc)
        return Metric(name, None, label, error=str(exc))
