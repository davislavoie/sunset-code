"""Checks for the Tonight card's forecast. Run: python -m unittest ai_analysis.test_tonight"""

import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ai_analysis import tonight

NY = ZoneInfo("America/New_York")
BTV = (44.4766, -73.2212)


class TonightTest(unittest.TestCase):
    def test_verdict_bands(self):
        self.assertEqual(tonight.verdict(1), "Clear toward the sun")
        self.assertEqual(tonight.verdict(0.5), "Some gaps toward the sun")
        self.assertEqual(tonight.verdict(0), "Clouded over toward the sun")

    def test_midday_call_clear_is_good_and_overcast_is_poor(self):
        clear = {"fan_clear": 1, "fan_low": 0, "fan_mid": 0, "fan_high": 10, "fan_spread_tot": 2, "rh": 50}
        grey = dict(clear, fan_clear=0, fan_low=90, fan_mid=80, fan_high=60, rh=95)
        self.assertEqual(tonight.midday_call(clear)[1], "good")
        self.assertEqual(tonight.midday_call(grey)[1], "poor")
        self.assertGreater(tonight.midday_call(clear)[0], tonight.midday_call(dict(clear, fan_low=40, fan_clear=0.5))[0])

    def test_tonight_until_half_an_hour_after_sunset_then_tomorrow(self):
        noon = datetime(2026, 12, 26, 12, 0, tzinfo=NY)
        label, t = tonight.next_event(*BTV, NY, now=noon)
        self.assertEqual((label, t.date()), ("Tonight", noon.date()))
        self.assertEqual(tonight.next_event(*BTV, NY, now=t + timedelta(minutes=20))[0], "Tonight")
        label, t2 = tonight.next_event(*BTV, NY, now=t + timedelta(minutes=40))
        self.assertEqual((label, t2.day), ("Tomorrow", 27))

    def test_sunrise_labels(self):
        label, _ = tonight.next_event(*BTV, NY, "sunrise", now=datetime(2026, 12, 26, 3, 0, tzinfo=NY))
        self.assertEqual(label, "This morning")


if __name__ == "__main__":
    unittest.main()
