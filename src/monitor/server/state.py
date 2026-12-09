"""Verwaltung der zuletzt gesehenen Clients (fuer die Heartbeat-Pruefung)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class HostRegistry:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._last_seen: dict[str, float] = {}
        self._silent: set[str] = set()
        self._lock = threading.Lock()

    def touch(self, host: str) -> bool:
        """Vermerkt eine Meldung. True, wenn der Host zuvor als verstummt galt."""
        with self._lock:
            was_silent = host in self._silent
            self._silent.discard(host)
            self._last_seen[host] = self._clock()
            return was_silent

    def silent_hosts(self, timeout: float) -> list[tuple[str, float, bool]]:
        """Alle verstummten Hosts als (host, Sekunden seit letzter Meldung, neu_verstummt)."""
        with self._lock:
            now = self._clock()
            result = []
            for host, seen in sorted(self._last_seen.items()):
                age = now - seen
                if age > timeout:
                    result.append((host, age, host not in self._silent))
                    self._silent.add(host)
            return result
