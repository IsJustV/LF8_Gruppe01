import unittest
import urllib.error
from datetime import datetime, timezone
from unittest import mock

from monitor.client import collectors
from monitor.client.agent import build_report
from monitor.client.sender import Sender
from monitor.client.sensors import MqttTemperatureSensor, SensorError, SimulatedSensor
from monitor.common.models import Report

TOPIC = "raum/sensor/temperatur/state"
AVAIL = "raum/status"


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class FakeMqttClient:
    def __init__(self):
        self.subscriptions = []
        self.calls = []

    def username_pw_set(self, user, password):
        self.calls.append(("auth", user, password))

    def reconnect_delay_set(self, **kw):
        pass

    def connect_async(self, host, port, keepalive):
        self.calls.append(("connect", host, port))

    def loop_start(self):
        self.calls.append("loop_start")

    def loop_stop(self):
        self.calls.append("loop_stop")

    def disconnect(self):
        self.calls.append("disconnect")

    def subscribe(self, topic):
        self.subscriptions.append(topic)


class MqttSensorTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.fake = FakeMqttClient()
        self.sensor = MqttTemperatureSensor("broker", 1883, TOPIC, AVAIL, "u", "p", 120,
                                            clock=self.clock, client_factory=lambda: self.fake)

    def test_no_value_yet(self):
        with self.assertRaises(SensorError):
            self.sensor.read()

    def test_plain_number_payload(self):
        self.sensor.handle_message(TOPIC, b"23.5")
        self.assertEqual(self.sensor.read(), 23.5)

    def test_stale_value(self):
        self.sensor.handle_message(TOPIC, b"23.5")
        self.clock.now = 121
        with self.assertRaisesRegex(SensorError, "old"):
            self.sensor.read()

    def test_invalid_payloads_are_ignored(self):
        self.sensor.handle_message(TOPIC, b"21.0")
        with self.assertLogs("monitor.client.sensor", level="WARNING"):
            self.sensor.handle_message(TOPIC, b"abc")
            self.sensor.handle_message(TOPIC, b"nan")
        self.assertEqual(self.sensor.read(), 21.0)  # alter gueltiger Wert bleibt

    def test_availability_offline_and_back(self):
        self.sensor.handle_message(TOPIC, b"23.5")
        self.sensor.handle_message(AVAIL, b"offline")
        with self.assertRaisesRegex(SensorError, "offline"):
            self.sensor.read()
        self.sensor.handle_message(AVAIL, b"online")
        self.assertEqual(self.sensor.read(), 23.5)

    def test_other_topics_ignored(self):
        self.sensor.handle_message("raum/sensor/luftfeuchte/state", b"55")
        with self.assertRaises(SensorError):
            self.sensor.read()

    def test_start_subscribes_on_connect_and_stop(self):
        self.sensor.start()
        self.assertIn(("connect", "broker", 1883), self.fake.calls)
        self.sensor._on_connect(self.fake, None, {}, 0)
        self.assertEqual(self.fake.subscriptions, [TOPIC, AVAIL])
        self.sensor.stop()
        self.assertIn("disconnect", self.fake.calls)


class CollectorTest(unittest.TestCase):
    def test_metrics_and_error_isolation(self):
        def disk(mount):
            if mount == "X:\\":
                raise FileNotFoundError("no such drive")
            return mock.Mock(percent=61.5)

        with mock.patch.object(collectors.psutil, "cpu_percent", return_value=12.0), \
             mock.patch.object(collectors.psutil, "virtual_memory", return_value=mock.Mock(percent=40.0)), \
             mock.patch.object(collectors.psutil, "disk_usage", side_effect=disk), \
             self.assertLogs("monitor.client", level="WARNING"):
            metrics = collectors.collect_system_metrics(["C:\\", "X:\\"])
        by_key = {m.key: m for m in metrics}
        self.assertEqual(by_key[("cpu_percent", "")].value, 12.0)
        self.assertEqual(by_key[("disk_percent", "C:\\")].value, 61.5)
        self.assertIsNone(by_key[("disk_percent", "X:\\")].value)
        self.assertIn("no such drive", by_key[("disk_percent", "X:\\")].error)

    def test_real_psutil_smoke(self):
        metrics = collectors.collect_system_metrics(["/"])
        self.assertTrue(all(m.value is not None and 0 <= m.value <= 100 for m in metrics))


class BuildReportTest(unittest.TestCase):
    def test_includes_temperature_or_error(self):
        now = datetime(2025, 1, 1, tzinfo=timezone.utc)
        with mock.patch.object(collectors.psutil, "cpu_percent", return_value=1.0):
            report = build_report("h", ["/"], SimulatedSensor(base=20, jitter=0), now)
            temp = next(m for m in report.metrics if m.name == "room_temp_c")
            self.assertEqual(temp.value, 20.0)

            broken = MqttTemperatureSensor("b", 1, TOPIC, client_factory=FakeMqttClient)
            with self.assertLogs("monitor.client", level="WARNING"):
                report = build_report("h", ["/"], broken, now)
            temp = next(m for m in report.metrics if m.name == "room_temp_c")
            self.assertIsNone(temp.value)
            self.assertTrue(temp.error)

            self.assertFalse(any(m.name == "room_temp_c" for m in build_report("h", ["/"], None).metrics))


class SenderTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.outcomes = []  # abzuarbeitende Ergebnisse: None = Erfolg, sonst Exception
        self.requests = []

        def opener(request, timeout):
            self.requests.append(request)
            outcome = self.outcomes.pop(0) if self.outcomes else None
            if outcome:
                raise outcome
            return mock.MagicMock()

        self.sender = Sender("http://x/api", "tok", buffer_size=3, max_backoff=60,
                             clock=self.clock, opener=opener)

    def rep(self, i=0):
        return Report("h", datetime(2025, 1, 1, 0, 0, i, tzinfo=timezone.utc), [])

    def test_success_sends_auth_header(self):
        self.assertEqual(self.sender.submit(self.rep()), 0)
        self.assertEqual(self.requests[0].get_header("Authorization"), "Bearer tok")

    def test_buffers_during_outage_and_flushes_in_order(self):
        self.outcomes = [urllib.error.URLError("down")]
        with self.assertLogs("monitor.client.sender", level="WARNING"):
            self.assertEqual(self.sender.submit(self.rep(1)), 1)
        self.assertEqual(self.sender.submit(self.rep(2)), 2)  # Backoff aktiv, kein neuer Versuch
        self.assertEqual(len(self.requests), 1)
        self.clock.now = 6  # Backoff (5 s) vorbei
        with self.assertLogs("monitor.client.sender", level="INFO"):
            self.assertEqual(self.sender.submit(self.rep(3)), 0)
        self.assertEqual(len(self.requests), 4)

    def test_buffer_limit_drops_oldest(self):
        self.outcomes = [urllib.error.URLError("down")]
        with self.assertLogs("monitor.client.sender", level="WARNING") as logs:
            for i in range(5):
                self.sender.submit(self.rep(i))
        self.assertEqual(self.sender.pending, 3)
        self.assertTrue(any("dropped oldest" in line for line in logs.output))

    def test_backoff_grows_and_is_capped(self):
        self.outcomes = [urllib.error.URLError("down")] * 10
        self.sender.submit(self.rep())
        for expected in (10, 20, 40, 60, 60):
            self.clock.now = self.sender._retry_at
            self.sender.flush()
            self.assertEqual(self.sender._retry_at - self.clock.now, expected)

    def test_permanent_error_drops_report(self):
        err = urllib.error.HTTPError("u", 401, "unauthorized", {}, None)
        self.outcomes = [err]
        with self.assertLogs("monitor.client.sender", level="ERROR"):
            self.assertEqual(self.sender.submit(self.rep()), 0)

    def test_server_error_is_transient(self):
        self.outcomes = [urllib.error.HTTPError("u", 503, "busy", {}, None)]
        with self.assertLogs("monitor.client.sender", level="WARNING"):
            self.assertEqual(self.sender.submit(self.rep()), 1)


if __name__ == "__main__":
    unittest.main()
