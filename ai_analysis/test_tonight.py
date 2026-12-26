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
