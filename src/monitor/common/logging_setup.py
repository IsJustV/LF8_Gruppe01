"""Einheitliche Log-Konfiguration (Konsole + optional rotierende Datei)."""

from __future__ import annotations

import logging
import logging.handlers

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def setup_logging(log_file: str = "", level: str = "INFO") -> None:
    root = logging.getLogger("monitor")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for handler in list(root.handlers):  # doppeltes Anhaengen bei erneutem Aufruf vermeiden
        root.removeHandler(handler)
        handler.close()
    formatter = logging.Formatter(LOG_FORMAT)
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)
    if log_file:
        file_handler = logging.handlers.RotatingFileHandler(
            log_file, maxBytes=1_000_000, backupCount=5, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
