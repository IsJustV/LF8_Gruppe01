"""Temperatursensor-Abstraktion.

Alle Sensoren liefern ueber ``read()`` einen Wert in Grad Celsius oder werfen ``SensorError``.
Der Rest des Clients kennt nur diese Schnittstelle (Austauschbarkeit, einfache Tests).
"""

from __future__ import annotations

import logging
import math
import random
import threading
import time
from collections.abc import Callable
from typing import Protocol

from monitor.common.config import SensorConfig

log = logging.getLogger("monitor.client.sensor")


class SensorError(Exception):
    """Der Sensor liefert aktuell keinen gueltigen Wert."""


class TemperatureSensor(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def read(self) -> float: ...


class SimulatedSensor:
    """Zufaellige Werte um einen Basiswert, fuer Demos und Tests ohne Hardware."""

    def __init__(self, base: float = 22.0, jitter: float = 0.5) -> None:
        self._base = base
        self._jitter = jitter

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def read(self) -> float:
        return round(self._base + random.uniform(-self._jitter, self._jitter), 2)


class MqttTemperatureSensor:
    """Abonniert das Temperatur-Topic (ESPHome: Payload = Zahl als Text, z. B. ``23.5``).

    Der zuletzt empfangene Wert wird mit Empfangszeit gespeichert. ``read()`` meldet einen Fehler,
    wenn noch nie ein Wert kam, der Wert zu alt ist oder der Sensor ueber das
    Availability-Topic ``offline`` gemeldet hat.
    """

    def __init__(
        self,
        host: str,
        port: int,
        topic: str,
        availability_topic: str = "",
        username: str = "",
        password: str = "",
        max_age_seconds: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
        client_factory: Callable[[], object] | None = None,
    ) -> None:
        self._host, self._port = host, port
        self._topic, self._availability_topic = topic, availability_topic
        self._username, self._password = username, password
        self._max_age = max_age_seconds
        self._clock = clock
        self._client_factory = client_factory or self._paho_client
        self._client = None
        self._value: float | None = None
        self._received_at = 0.0
        self._online = True
        self._lock = threading.Lock()

    # -- Lebenszyklus
    def start(self) -> None:
        client = self._client_factory()
        if self._username:
            client.username_pw_set(self._username, self._password)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=1, max_delay=60)
        # connect_async + loop_start: Start gelingt auch ohne Broker, paho verbindet automatisch neu.
        client.connect_async(self._host, self._port, keepalive=60)
        client.loop_start()
        self._client = client

    def stop(self) -> None:
        if self._client is not None:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None

    @staticmethod
    def _paho_client():
        import paho.mqtt.client as mqtt  # lokaler Import: Tests laufen auch ohne paho

        return mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)

    # -- paho-Callbacks
    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        failed = reason_code.is_failure if hasattr(reason_code, "is_failure") else reason_code != 0
        if failed:
            log.warning("MQTT connect refused: %s", reason_code)
            return
        log.info("MQTT connected to %s:%s", self._host, self._port)
        client.subscribe(self._topic)  # bei jedem (Re-)Connect erneut abonnieren
        if self._availability_topic:
            client.subscribe(self._availability_topic)

    def _on_disconnect(self, client, userdata, *args):
        log.warning("MQTT connection lost, paho reconnects automatically")

    def _on_message(self, client, userdata, msg):
        self.handle_message(msg.topic, msg.payload)

    # -- Nachrichtenverarbeitung (testbar ohne paho)
    def handle_message(self, topic: str, payload: bytes) -> None:
        text = payload.decode("utf-8", errors="replace").strip()
        if self._availability_topic and topic == self._availability_topic:
            with self._lock:
                self._online = text.lower() != "offline"
            log.info("sensor availability: %s", text)
            return
        if topic != self._topic:
            return
        try:
            value = float(text)
        except ValueError:
            log.warning("ignoring non-numeric payload on %s: %r", topic, text[:50])
            return
        if not math.isfinite(value):
            log.warning("ignoring non-finite payload on %s: %r", topic, text[:50])
            return
        with self._lock:
            self._value, self._received_at = value, self._clock()

    def read(self) -> float:
        with self._lock:
            value, received_at, online = self._value, self._received_at, self._online
        if not online:
            raise SensorError("sensor reported offline")
        if value is None:
            raise SensorError("no value received yet")
        age = self._clock() - received_at
        if age > self._max_age:
            raise SensorError(f"last value is {age:.0f}s old (max {self._max_age:.0f}s)")
        return value


def build_sensor(cfg: SensorConfig) -> TemperatureSensor | None:
    if cfg.type == "mqtt":
        return MqttTemperatureSensor(
            cfg.broker_host, cfg.broker_port, cfg.topic, cfg.availability_topic,
            cfg.username, cfg.password, cfg.max_age_seconds,
        )
    if cfg.type == "simulated":
        return SimulatedSensor()
    return None
