"""Integrationstest: echter HTTP-Server auf Port 0, echter Sender, simulierter Sensor."""

import json
import threading
import unittest
import urllib.error
import urllib.request

from monitor.alert.notifier import Notifier
from monitor.client.agent import build_report
from monitor.client.sender import Sender
from monitor.client.sensors import SimulatedSensor
from monitor.common.config import AlertConfig
from monitor.common.models import Thresholds
from monitor.server.api import create_server
from monitor.server.processor import Processor
from monitor.server.state import HostRegistry

TOKEN = "secret-token"
THRESHOLDS = {
    "cpu_percent": Thresholds(80, 95),
    "ram_percent": Thresholds(80, 90),
    "disk_percent": Thresholds(80, 90),
    "room_temp_c": Thresholds(28, 35),
}


class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mails = []
        notifier = Notifier(
            AlertConfig(enabled=True, smtp_host="x", recipient="a@test", sender="m@test"),
            send=lambda subject, body: cls.mails.append(subject),
        )
        processor = Processor(THRESHOLDS, notifier, HostRegistry(), heartbeat_timeout=180)
        cls.server = create_server("127.0.0.1", 0, TOKEN, processor)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.mails.clear()

    def post(self, body: bytes, token=TOKEN):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(f"{self.base}/api/v1/metrics", data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_health(self):
        with urllib.request.urlopen(f"{self.base}/health", timeout=5) as response:
            self.assertEqual(json.loads(response.read()), {"status": "ok"})

    def test_auth_and_validation(self):
        self.assertEqual(self.post(b"{}", token="wrong")[0], 401)
        self.assertEqual(self.post(b"{}", token=None)[0], 401)
        self.assertEqual(self.post(b"not json")[0], 400)
        self.assertEqual(self.post(b'{"schema_version": 1}')[0], 400)

    def test_end_to_end_with_client_sender(self):
        sender = Sender(f"{self.base}/api/v1/metrics", TOKEN, timeout=5)
        from unittest import mock

        from monitor.client import collectors

        with mock.patch.object(collectors.psutil, "cpu_percent", return_value=99.0), \
             mock.patch.object(collectors.psutil, "virtual_memory", return_value=mock.Mock(percent=10.0)), \
             mock.patch.object(collectors.psutil, "disk_usage", return_value=mock.Mock(percent=50.0)), \
             self.assertLogs("monitor.server", level="INFO") as logs:
            report = build_report("e2e-host", ["/"], SimulatedSensor(base=40, jitter=0))
            self.assertEqual(sender.submit(report), 0)
            self.assertEqual(sender.submit(report), 0)  # unveraenderter Zustand
        levels = {line.split("metric=")[1].split()[0]: line.split("level=")[1].split()[0] for line in logs.output
                  if "e2e-host" in line and "metric=" in line}
        self.assertEqual(levels["cpu_percent"], "CRITICAL")
        self.assertEqual(levels["room_temp_c"], "CRITICAL")  # 40 > 35
        self.assertEqual(levels["ram_percent"], "OK")
        self.assertEqual(len(self.mails), 2)  # je Metrik genau EINE Mail trotz zwei Uebertragungen
        self.assertTrue(all(m.startswith("[CRITICAL] e2e-host") for m in self.mails))

    def test_client_buffers_while_server_unreachable(self):
        sender = Sender("http://127.0.0.1:9/api/v1/metrics", TOKEN, timeout=1)  # Port 9: nichts lauscht
        from unittest import mock

        from monitor.client import collectors

        with mock.patch.object(collectors.psutil, "cpu_percent", return_value=1.0), \
             self.assertLogs("monitor.client.sender", level="WARNING"):
            self.assertEqual(sender.submit(build_report("h", ["/"], None)), 1)


if __name__ == "__main__":
    unittest.main()
