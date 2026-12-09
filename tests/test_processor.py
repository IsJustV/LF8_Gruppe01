import unittest
from datetime import datetime, timezone

from monitor.alert.notifier import AlertEvent
from monitor.common.models import Metric, Report, Thresholds
from monitor.server.processor import Processor
from monitor.server.state import HostRegistry

THRESHOLDS = {"cpu_percent": Thresholds(80, 95), "disk_percent": Thresholds(80, 90)}


class FakeNotifier:
    def __init__(self):
        self.critical: list[AlertEvent] = []
        self.recovered: list[AlertEvent] = []

    def notify_critical(self, event):
        self.critical.append(event)
        return True

    def notify_recovered(self, event):
        self.recovered.append(event)
        return True


def report(*metrics, host="web01"):
    return Report(host, datetime(2025, 1, 1, tzinfo=timezone.utc), list(metrics))


class ProcessorTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.notifier = FakeNotifier()
        self.registry = HostRegistry(clock=lambda: self.now)
        self.processor = Processor(THRESHOLDS, self.notifier, self.registry, heartbeat_timeout=100)

    def test_levels_and_log_lines(self):
        with self.assertLogs("monitor.server", level="INFO") as logs:
            results = self.processor.process(
                report(Metric("cpu_percent", 50), Metric("disk_percent", 85.0, "C:\\"))
            )
        self.assertEqual([r["level"] for r in results], ["OK", "WARNING"])
        self.assertEqual(logs.records[0].levelname, "INFO")
        self.assertEqual(logs.records[1].levelname, "WARNING")
        self.assertIn("host=web01 metric=disk_percent label=C:\\ value=85.0 level=WARNING", logs.output[1])
        self.assertEqual(self.notifier.critical, [])

    def test_critical_calls_alert_module_and_is_logged_as_critical(self):
        with self.assertLogs("monitor.server", level="INFO") as logs:
            self.processor.process(report(Metric("cpu_percent", 99)))
        self.assertEqual(logs.records[0].levelname, "CRITICAL")
        self.assertEqual(len(self.notifier.critical), 1)
        self.assertEqual(self.notifier.critical[0].metric, "cpu_percent")

    def test_back_to_ok_triggers_recovery(self):
        self.processor.process(report(Metric("cpu_percent", 99)))
        self.processor.process(report(Metric("cpu_percent", 10)))
        self.assertEqual(len(self.notifier.recovered), 1)

    def test_unknown_value_does_not_clear_alarm(self):
        with self.assertLogs("monitor.server", level="INFO"):
            self.processor.process(report(Metric("cpu_percent", None, error="boom")))
        self.assertEqual(self.notifier.recovered, [])
        self.assertEqual(self.notifier.critical, [])

    def test_unconfigured_metric_is_ignored(self):
        with self.assertLogs("monitor.server", level="WARNING"):
            results = self.processor.process(report(Metric("fan_rpm", 1000)))
        self.assertEqual(results[0]["level"], "IGNORED")

    def test_heartbeat_silent_and_restored(self):
        with self.assertLogs("monitor.server", level="INFO"):
            self.processor.process(report(Metric("cpu_percent", 1)))
        self.now = 50
        self.processor.check_heartbeats()
        self.assertEqual(self.notifier.critical, [])
        self.now = 150
        with self.assertLogs("monitor.server", level="CRITICAL"):
            self.processor.check_heartbeats()
        self.assertEqual(self.notifier.critical[0].metric, "heartbeat")
        self.processor.check_heartbeats()  # kein zweiter Logeintrag, Notifier wird erneut gefragt
        self.assertEqual(len(self.notifier.critical), 2)
        with self.assertLogs("monitor.server", level="INFO"):
            self.processor.process(report(Metric("cpu_percent", 1)))
        self.assertIn("heartbeat", [e.metric for e in self.notifier.recovered])


if __name__ == "__main__":
    unittest.main()
