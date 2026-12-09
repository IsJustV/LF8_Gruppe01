import unittest
from datetime import datetime, timezone

from monitor.common.models import Level, Metric, Report, Thresholds
from monitor.server.evaluator import evaluate

LIMITS = Thresholds(warning=80, critical=95)


class EvaluatorTest(unittest.TestCase):
    def test_boundaries_are_exclusive(self):
        self.assertEqual(evaluate(80, LIMITS), Level.OK)  # genau Grenze = noch nicht ueberschritten
        self.assertEqual(evaluate(80.1, LIMITS), Level.WARNING)
        self.assertEqual(evaluate(95, LIMITS), Level.WARNING)
        self.assertEqual(evaluate(95.1, LIMITS), Level.CRITICAL)

    def test_none_is_unknown(self):
        self.assertEqual(evaluate(None, LIMITS), Level.UNKNOWN)

    def test_low_value_ok(self):
        self.assertEqual(evaluate(0, LIMITS), Level.OK)


class ModelTest(unittest.TestCase):
    def valid(self):
        return {
            "schema_version": 1,
            "host": "web01",
            "timestamp": "2025-01-15T10:30:00Z",
            "metrics": [
                {"name": "cpu_percent", "value": 42.5},
                {"name": "disk_percent", "value": 88, "label": "C:\\"},
                {"name": "room_temp_c", "value": None, "error": "stale"},
            ],
        }

    def test_roundtrip(self):
        report = Report.from_dict(self.valid())
        self.assertEqual(report.timestamp, datetime(2025, 1, 15, 10, 30, tzinfo=timezone.utc))
        self.assertEqual(report.metrics[1].key, ("disk_percent", "C:\\"))
        self.assertEqual(Report.from_dict(report.to_dict()), report)

    def test_rejects_invalid_input(self):
        cases = {
            "not an object": [],
            "wrong version": {**self.valid(), "schema_version": 2},
            "empty host": {**self.valid(), "host": " "},
            "no metrics": {**self.valid(), "metrics": []},
            "naive timestamp": {**self.valid(), "timestamp": "2025-01-15T10:30:00"},
            "bad timestamp": {**self.valid(), "timestamp": "gestern"},
            "string value": {**self.valid(), "metrics": [{"name": "x", "value": "5"}]},
            "bool value": {**self.valid(), "metrics": [{"name": "x", "value": True}]},
            "nan value": {**self.valid(), "metrics": [{"name": "x", "value": float("nan")}]},
            "missing name": {**self.valid(), "metrics": [{"value": 1}]},
        }
        for title, data in cases.items():
            with self.subTest(title), self.assertRaises(ValueError):
                Report.from_dict(data)

    def test_metric_to_dict_omits_empty_fields(self):
        self.assertEqual(Metric("a", 1.0).to_dict(), {"name": "a", "value": 1.0})


if __name__ == "__main__":
    unittest.main()
