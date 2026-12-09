"""Uebertragung an den Monitoring-Server: Puffer + Wiederholung mit Exponential Backoff.

Fehlerklassen:
* voruebergehend (Netz weg, Timeout, HTTP 5xx/408/429): Report bleibt im Puffer, spaeterer Versuch
* dauerhaft (HTTP 4xx, z. B. 401/400): Report wird verworfen, sonst blockiert er die Warteschlange
"""

from __future__ import annotations

import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable

from monitor.common.models import Report

log = logging.getLogger("monitor.client.sender")

BACKOFF_BASE_SECONDS = 5.0


class _Transient(Exception):
    pass


class _Permanent(Exception):
    pass


class Sender:
    def __init__(
        self,
        url: str,
        token: str,
        timeout: float = 5.0,
        buffer_size: int = 500,
        max_backoff: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
        opener: Callable = urllib.request.urlopen,
    ) -> None:
        self._url, self._token, self._timeout = url, token, timeout
        self._buffer: deque[Report] = deque()
        self._buffer_size = buffer_size
        self._max_backoff = max_backoff
        self._clock = clock
        self._opener = opener
        self._failures = 0
        self._retry_at = 0.0

    @property
    def pending(self) -> int:
        return len(self._buffer)

    def submit(self, report: Report) -> int:
        """Reiht den Report ein und versucht, den Puffer zu leeren. Gibt die Anzahl offener Reports zurueck."""
        if len(self._buffer) >= self._buffer_size:
            self._buffer.popleft()
            log.warning("buffer full (%d), dropped oldest report", self._buffer_size)
        self._buffer.append(report)
        self.flush()
        return self.pending

    def flush(self) -> None:
        while self._buffer:
            if self._clock() < self._retry_at:
                return  # Backoff laeuft noch
            try:
                self._post(self._buffer[0])
            except _Permanent as exc:
                log.error("server rejected report permanently, dropping it: %s", exc)
                self._buffer.popleft()
            except _Transient as exc:
                self._register_failure(exc)
                return
            else:
                self._buffer.popleft()
                if self._failures:
                    log.info("connection to server restored (%d buffered reports left)", len(self._buffer))
                self._failures = 0
                self._retry_at = 0.0

    def _register_failure(self, exc: Exception) -> None:
        self._failures += 1
        delay = min(self._max_backoff, BACKOFF_BASE_SECONDS * 2 ** (self._failures - 1))
        self._retry_at = self._clock() + delay
        level = logging.WARNING if self._failures == 1 else logging.DEBUG  # kein Log-Spam
        log.log(level, "server not reachable (%s); %d report(s) buffered, retry in %.0fs",
                exc, len(self._buffer), delay)

    def _post(self, report: Report) -> None:
        request = urllib.request.Request(
            self._url,
            data=json.dumps(report.to_dict()).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._token}"},
            method="POST",
        )
        try:
            with self._opener(request, timeout=self._timeout):
                return
        except urllib.error.HTTPError as exc:  # muss vor URLError stehen (Unterklasse)
            if 400 <= exc.code < 500 and exc.code not in (408, 429):
                raise _Permanent(f"HTTP {exc.code}") from exc
            raise _Transient(f"HTTP {exc.code}") from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            raise _Transient(str(exc)) from exc
