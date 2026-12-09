"""Schwellwert-Bewertung. Reine Funktion ohne I/O -> einfach zu testen."""

from __future__ import annotations

from monitor.common.models import Level, Thresholds


def evaluate(value: float | None, thresholds: Thresholds) -> Level:
    """Bewertet einen Messwert. 'Ueberschritten' bedeutet strikt groesser als der Grenzwert."""
    if value is None:
        return Level.UNKNOWN
    if value > thresholds.critical:
        return Level.CRITICAL
    if value > thresholds.warning:
        return Level.WARNING
    return Level.OK
