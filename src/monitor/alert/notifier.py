"""Alert-Modul: E-Mail-Benachrichtigung mit Entprellung.

Entprell-Regeln (pro Schluessel = Host + Metrik + Label):
* Erste CRITICAL-Meldung  -> Mail, Schluessel wird "aktiv".
* Weitere CRITICAL-Meldungen bei aktivem Schluessel -> keine Mail,
  ausser seit der letzten Mail ist die Cooldown-Zeit vergangen (Erinnerung).
* Rueckkehr zu OK/WARNING bei aktivem Schluessel -> Recovery-Mail, Schluessel inaktiv.
* Schlaegt der Versand fehl, bleibt der Zustand unveraendert -> naechster Versuch bei der
  naechsten Meldung. Ein SMTP-Ausfall darf den Server aber nie zum Absturz bringen.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.message import EmailMessage

from monitor.common.config import AlertConfig

log = logging.getLogger("monitor.alert")


@dataclass(frozen=True)
class AlertEvent:
    host: str
    metric: str
    label: str
    summary: str  # kurze Beschreibung, z. B. "cpu_percent = 97.2 (kritisch > 95)"
    detail: str = ""

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.host, self.metric, self.label)


SendFunc = Callable[[str, str], None]  # (subject, body)


class Notifier:
    def __init__(
        self,
        config: AlertConfig,
        send: SendFunc | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._send = send or self._send_smtp
        self._clock = clock
        self._active: dict[tuple[str, str, str], float] = {}  # Schluessel -> Zeit der letzten Mail
        self._lock = threading.Lock()

    # ------------------------------------------------------------ oeffentliche API
    def notify_critical(self, event: AlertEvent) -> bool:
        """Sendet eine Mail, falls noetig. Gibt True zurueck, wenn eine Mail versendet wurde."""
        if not self._config.enabled:
            return False
        with self._lock:
            now = self._clock()
            last = self._active.get(event.key)
            if last is not None and now - last < self._config.cooldown_seconds:
                return False  # unveraenderter Zustand, noch im Cooldown
            reminder = last is not None
            subject = f"[CRITICAL] {event.host}: {event.summary}"
            body = self._body("Erinnerung: Zustand weiterhin CRITICAL" if reminder else "CRITICAL", event)
            if not self._try_send(subject, body):
                return False
            self._active[event.key] = now
            return True

    def notify_recovered(self, event: AlertEvent) -> bool:
        """Sendet eine Recovery-Mail, falls zuvor ein Alarm aktiv war."""
        if not self._config.enabled:
            return False
        with self._lock:
            if event.key not in self._active:
                return False
            subject = f"[OK] {event.host}: {event.summary}"
            if not self._try_send(subject, self._body("Wieder im Normalbereich", event)):
                return False
            del self._active[event.key]
            return True

    def active_alerts(self) -> list[tuple[str, str, str]]:
        with self._lock:
            return sorted(self._active)

    # ------------------------------------------------------------ intern
    @staticmethod
    def _body(headline: str, event: AlertEvent) -> str:
        lines = [headline, "", f"Host:    {event.host}", f"Metrik:  {event.metric}"]
        if event.label:
            lines.append(f"Label:   {event.label}")
        lines.append(f"Details: {event.summary}")
        if event.detail:
            lines += ["", event.detail]
        lines += ["", "Gesendet vom netten Monitoring System der Gruppe 1"]
        return "\n".join(lines) + "\n"

    def _try_send(self, subject: str, body: str) -> bool:
        try:
            self._send(subject, body)
        except Exception:
            log.exception("sending alert mail failed: %s", subject)
            return False
        log.info("alert mail sent: %s", subject)
        return True

    def _send_smtp(self, subject: str, body: str) -> None:
        cfg = self._config
        msg = EmailMessage()
        msg["From"] = cfg.sender
        msg["To"] = "Empfängerliste Alarme:;"
        msg["Bcc"] = cfg.recipient
        msg["Subject"] = subject
        msg.set_content(body)
        context = ssl.create_default_context()
        if cfg.security == "ssl":
            smtp = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=cfg.timeout_seconds, context=context)
        else:
            smtp = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=cfg.timeout_seconds)
        with smtp:
            if cfg.security == "starttls":
                smtp.starttls(context=context)
            if cfg.user:
                smtp.login(cfg.user, cfg.password)
            smtp.send_message(msg)
