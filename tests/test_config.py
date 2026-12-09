import os
import tempfile
import unittest

from monitor.common.config import ConfigError, load_client_config, load_server_config

SERVER_INI = """
[server]
port = 9000
[thresholds.cpu_percent]
warning = 80
critical = 95
[alert]
smtp_host = smtp.test
recipient = a@test
cooldown_minutes = 30
"""
CLIENT_INI = """
[client]
interval_seconds = 10
[server]
url = http://srv:8080/api/v1/metrics
[disk]
mountpoints = C:\\, D:\\
[sensor]
type = mqtt
topic = raum/sensor/temp/state
"""


class ConfigTest(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False, encoding="utf-8")
        handle.write(text)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_server_config(self):
        cfg = load_server_config(self.write(SERVER_INI), {"MONITOR_TOKEN": "t"})
        self.assertEqual(cfg.port, 9000)
        self.assertEqual(cfg.token, "t")
        self.assertEqual(cfg.thresholds["cpu_percent"].critical, 95)
        self.assertEqual(cfg.alert.cooldown_seconds, 1800)
        self.assertEqual(cfg.alert.sender, "a@test")  # Default: Empfaenger

    def test_server_requires_token_env(self):
        with self.assertRaises(ConfigError):
            load_server_config(self.write(SERVER_INI), {})

    def test_warning_must_be_below_critical(self):
        bad = SERVER_INI.replace("warning = 80", "warning = 99")
        with self.assertRaises(ConfigError):
            load_server_config(self.write(bad), {"MONITOR_TOKEN": "t"})

    def test_smtp_user_needs_password(self):
        env = {"MONITOR_TOKEN": "t", "MONITOR_SMTP_USER": "u"}
        with self.assertRaises(ConfigError):
            load_server_config(self.write(SERVER_INI), env)

    def test_invalid_number_is_config_error(self):
        with self.assertRaises(ConfigError):
            load_server_config(self.write(SERVER_INI.replace("9000", "abc")), {"MONITOR_TOKEN": "t"})

    def test_missing_file(self):
        with self.assertRaises(ConfigError):
            load_server_config("/does/not/exist.ini", {})

    def test_client_config(self):
        cfg = load_client_config(self.write(CLIENT_INI), {"MONITOR_TOKEN": "t"})
        self.assertEqual(cfg.mountpoints, ["C:\\", "D:\\"])
        self.assertEqual(cfg.sensor.type, "mqtt")
        self.assertEqual(cfg.sensor.topic, "raum/sensor/temp/state")
        self.assertTrue(cfg.host_name)

    def test_unknown_sensor_type(self):
        bad = CLIENT_INI.replace("type = mqtt", "type = usb")
        with self.assertRaises(ConfigError):
            load_client_config(self.write(bad), {"MONITOR_TOKEN": "t"})


if __name__ == "__main__":
    unittest.main()
