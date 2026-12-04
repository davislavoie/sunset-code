"""Checks for minute_frames.py. Run: python -m unittest sunset_code.test_minute_frames"""

import os
import tempfile
import unittest

from sunset_code.helpers.helpers import sunset_time
from sunset_code.helpers.minute_frames import minute_times, check_best


class MinuteFrames(unittest.TestCase):
    def test_one_grab_a_minute_except_the_normal_captures(self):
        intervals = sunset_time()
        minutes = minute_times(intervals, intervals["07_sunset"])
        self.assertEqual(len(minutes), 40)  # -15 to +30 is 46 minutes, 6 already have a normal capture
        self.assertEqual(minutes["m-14"], intervals["07_sunset"] - 14 * 60)
        self.assertNotIn("m-15", minutes)

    def test_best_only_moves_on_a_higher_score(self):
        folder = tempfile.mkdtemp()
        check = os.path.join(folder, "13_minute_check_12-03-2026.jpg")
        open(check, "w").write("minute picture")
        best = {"score": -1}

        check_best(best, "m+3", 300, 3, 40.0, {}, {}, check)
        self.assertEqual(best["label"], "m+3")
        self.assertTrue(os.path.exists(best["file"]))  # copied out as 13_best_frame

        check_best(best, "m+4", 360, 4, 30.0, {}, {}, check)  # lower: no change
        self.assertEqual(best["label"], "m+3")

        check_best(best, "08_5m_post", 300, 5, 50.0, {}, {}, "normal.jpg")  # a normal capture can win
        self.assertEqual((best["label"], best["score"]), ("08_5m_post", 50.0))


if __name__ == "__main__":
    unittest.main()
