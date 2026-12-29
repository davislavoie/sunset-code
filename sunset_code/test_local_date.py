"""The capture's date is the camera's local date, not the container's UTC one.
Run: python -m unittest sunset_code.test_local_date"""
import unittest
from datetime import datetime, timezone
from unittest import mock

from sunset_code.helpers import helpers


class FakeNow(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 7, 1, 0, 30, tzinfo=timezone.utc).astimezone(tz)  # 8:30 PM EDT on June 30


class LocalDateTests(unittest.TestCase):
    def test_summer_evening_after_midnight_utc_is_still_today_locally(self):
        with mock.patch.object(helpers, "datetime", FakeNow):
            self.assertEqual(str(helpers.local_today("America/New_York")), "2026-06-30")
            s = helpers.sunset_time(timezone_str="America/New_York")
        sunset = datetime.fromtimestamp(s["07_sunset"], timezone.utc)
        self.assertEqual((sunset.month, sunset.day), (7, 1))  # June 30's sunset is 00:3x UTC on July 1
        self.assertLess(sunset.hour, 2)


if __name__ == "__main__":
    unittest.main()
