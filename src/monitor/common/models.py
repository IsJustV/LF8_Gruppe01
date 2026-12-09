"""Gemeinsames Datenmodell von Client und Server (Nachrichtenformat v1)."""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

SCHEMA_VERSION = 1
MAX_METRICS_PER_REPORT = 100


class Level(enum.IntEnum):
    """Bewertungsstufe einer Messung."""

    UNKNOWN = -1  # kein Messwert (z. B. Sensorfehler)
    OK = 0
    WARNING = 1
    CRITICAL = 2


@dataclass(frozen=True)
class Thresholds:
    """Warn- und Kritisch-Grenzwert. Ueberschreitung = Wert ist *groesser* als die Grenze."""

    warning: float
    critical: float


@dataclass(frozen=True)
class Metric:
    name: str
    value: float | None
    label: str = ""
    error: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.name, self.label)

    def to_dict(self) -> dict:
        data: dict = {"name": self.name, "value": self.value}
        if self.label:
            data["label"] = self.label
        if self.error:
            data["error"] = self.error
        return data

    @classmethod
    def from_dict(cls, data: object) -> Metric:
        if not isinstance(data, dict):
            raise ValueError("metric must be an object")
        name = data.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("metric.name must be a non-empty string")
        value = data.get("value")
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"metric.value of '{name}' must be a number or null")
            if not math.isfinite(value):
                raise ValueError(f"metric.value of '{name}' must be finite")
            value = float(value)
        label = data.get("label", "")
        error = data.get("error")
        if not isinstance(label, str):
            raise ValueError(f"metric.label of '{name}' must be a string")
        if error is not None and not isinstance(error, str):
            raise ValueError(f"metric.error of '{name}' must be a string")
        return cls(name=name, value=value, label=label, error=error)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_timestamp(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_timestamp(text: object) -> datetime:
    if not isinstance(text, str):
        raise ValueError("timestamp must be a string")
    try:
        ts = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid timestamp: {text!r}") from exc
    if ts.tzinfo is None:
        raise ValueError("timestamp must contain a timezone (use UTC 'Z')")
    return ts


@dataclass(frozen=True)
class Report:
    """Eine Uebertragung eines Clients: mehrere Messwerte zu einem Zeitpunkt."""

    host: str
    timestamp: datetime
    metrics: list[Metric] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "host": self.host,
            "timestamp": format_timestamp(self.timestamp),
            "metrics": [m.to_dict() for m in self.metrics],
        }

    @classmethod
    def from_dict(cls, data: object) -> Report:
        if not isinstance(data, dict):
            raise ValueError("report must be a JSON object")
        version = data.get("schema_version")
        if version != SCHEMA_VERSION:
            raise ValueError(f"unsupported schema_version: {version!r}")
        host = data.get("host")
        if not isinstance(host, str) or not host.strip() or len(host) > 255:
            raise ValueError("host must be a non-empty string (max. 255 chars)")
        raw_metrics = data.get("metrics")
        if not isinstance(raw_metrics, list) or not raw_metrics:
            raise ValueError("metrics must be a non-empty list")
        if len(raw_metrics) > MAX_METRICS_PER_REPORT:
            raise ValueError("too many metrics in one report")
        return cls(
            host=host.strip(),
            timestamp=parse_timestamp(data.get("timestamp")),
            metrics=[Metric.from_dict(m) for m in raw_metrics],
        )
