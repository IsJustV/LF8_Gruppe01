import unittest
from unittest import mock

from monitor.alert.notifier import AlertEvent, Notifier
from monitor.common.config import AlertConfig

CFG = AlertConfig(enabled=True, smtp_host="smtp.test", sender="m@test", recipient="a@test",
                  cooldown_seconds=100)
EVENT = AlertEvent("web01", "cpu_percent", "", "cpu_percent = 99 (kritisch > 95)")


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class NotifierTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.clock = FakeClock()
        self.notifier = Notifier(CFG, send=lambda s, b: self.sent.append((s, b)), clock=self.clock)

    def test_only_one_mail_for_unchanged_state(self):
        self.assertTrue(self.notifier.notify_critical(EVENT))
        for _ in range(5):
            self.assertFalse(self.notifier.notify_critical(EVENT))
        self.assertEqual(len(self.sent), 1)
        self.assertIn("[CRITICAL] web01", self.sent[0][0])

    def test_reminder_after_cooldown(self):
        self.notifier.notify_critical(EVENT)
        self.clock.now = 101
        self.assertTrue(self.notifier.notify_critical(EVENT))
        self.assertEqual(len(self.sent), 2)

    def test_recovery_only_after_alert(self):
        self.assertFalse(self.notifier.notify_recovered(EVENT))
        self.notifier.notify_critical(EVENT)
        self.assertTrue(self.notifier.notify_recovered(EVENT))
        self.assertFalse(self.notifier.notify_recovered(EVENT))
        self.assertTrue(self.sent[-1][0].startswith("[OK]"))
        self.assertTrue(self.notifier.notify_critical(EVENT))  # nach Recovery wieder neu

    def test_different_metrics_are_independent(self):
        other = AlertEvent("web01", "ram_percent", "", "ram")
        self.assertTrue(self.notifier.notify_critical(EVENT))
        self.assertTrue(self.notifier.notify_critical(other))

    def test_failed_send_is_retried_and_does_not_raise(self):
        calls = []

        def flaky(subject, body):
            calls.append(subject)
            if len(calls) == 1:
                raise OSError("smtp down")

        notifier = Notifier(CFG, send=flaky, clock=self.clock)
        with self.assertLogs("monitor.alert", level="ERROR"):
            self.assertFalse(notifier.notify_critical(EVENT))
        self.assertTrue(notifier.notify_critical(EVENT))  # naechster Versuch klappt
        self.assertEqual(len(calls), 2)

    def test_disabled(self):
        notifier = Notifier(AlertConfig(enabled=False), send=lambda s, b: self.fail("must not send"))
        self.assertFalse(notifier.notify_critical(EVENT))

    def test_smtp_starttls_flow(self):
        cfg = AlertConfig(enabled=True, smtp_host="h", smtp_port=587, user="u", password="p",
                          sender="m@test", recipient="a@test")
        with mock.patch("monitor.alert.notifier.smtplib.SMTP") as smtp_cls:
            smtp = smtp_cls.return_value
            smtp.__enter__.return_value = smtp  # wie echtes smtplib.SMTP: __enter__ gibt self zurueck
            self.assertTrue(Notifier(cfg).notify_critical(EVENT))
        smtp.starttls.assert_called_once()
        smtp.login.assert_called_once_with("u", "p")
        message = smtp.send_message.call_args[0][0]
        self.assertEqual(message["To"], "a@test")


if __name__ == "__main__":
    unittest.main()
