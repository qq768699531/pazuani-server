import unittest
from datetime import datetime, timedelta, timezone

from game import server_clock


class ServerClockTests(unittest.TestCase):
    def test_calendar_format_converts_timezone_and_rejects_naive_values(self):
        instant = datetime(2026, 12, 15, 11, 30, tzinfo=timezone(timedelta(hours=8)))
        self.assertEqual(server_clock.format_utc(instant, "%Y-%m-%d %H:%M:%S"), "2026-12-15 03:30:00")
        with self.assertRaises(ValueError):
            server_clock.format_utc(instant.replace(tzinfo=None), "%Y-%m-%d")
