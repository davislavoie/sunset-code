"""Checks for the midday call log. Run: python -m unittest ai_analysis.test_midday"""

import unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from ai_analysis import midday

NY = ZoneInfo("America/New_York")
BTV = {"LAT": "44.4766", "LON": "-73.2212", "TIMEZONE": "America/New_York", "MODE": "sunset"}
CALL = {"when": "Tonight", "call": "good", "call_pct": 70, "clear": 0.8, "low": 5, "mid": 10, "high": 20,
        "verdict": "Clear toward the sun"}


def client(logged=False):
    c = mock.Mock()
    c.query.return_value.get_points.return_value = [{"count": 1}] if logged else []
    return c


class MiddayTests(unittest.TestCase):
    def run_fill(self, now, config=BTV, logged=False):
        c = client(logged)
        with mock.patch.object(midday.weather, "camera_config", return_value=config), \
                mock.patch.object(midday.tonight, "forecast", return_value=CALL) as f:
            n = midday.fill(c, "btv_echo_cam", now)
        return n, c, f

    def test_logs_once_in_the_midday_window(self):
        n, c, f = self.run_fill(datetime(2026, 12, 28, 12, 30, tzinfo=NY))
        self.assertEqual(n, 1)
        w = c.write_points.call_args.args[0][0]
        self.assertEqual((w["measurement"], w["tags"]["camera"], w["fields"]["call"]), ("midday_call", "btv_echo_cam", "good"))
        self.assertEqual(self.run_fill(datetime(2026, 12, 28, 12, 30, tzinfo=NY), logged=True)[0], 0)

    def test_not_before_eleven_or_close_to_sunset_or_for_sunrise(self):
        self.assertEqual(self.run_fill(datetime(2026, 12, 28, 9, 0, tzinfo=NY))[0], 0)
        self.assertEqual(self.run_fill(datetime(2026, 12, 28, 15, 0, tzinfo=NY))[0], 0)  # sunset ~4:20 PM
        self.assertEqual(self.run_fill(datetime(2026, 12, 28, 12, 0, tzinfo=NY), dict(BTV, MODE="sunrise"))[0], 0)


if __name__ == "__main__":
    unittest.main()
