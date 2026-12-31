"""Checks for the combined 1h sky read. Run: python -m unittest ai_analysis.test_sky1h"""

import json
import unittest
from unittest import mock

from ai_analysis import sky1h
from ai_analysis.test_skyfuse import day, fake_model


def one_h_day(**one_h):
    pts = day()
    pts[0].update({"goes_fan": 0.8, "obs_sky": "BKN 25000", "sky_type": "bluebird", "sky_type_model": "qwen3-vl:4b", **one_h})
    return pts


class Sky1hTests(unittest.TestCase):
    def run_fill(self, pts, camera="btv_echo_cam", **kw):
        client = mock.Mock()
        with mock.patch.object(sky1h.store, "captures", return_value=pts), \
                mock.patch.object(sky1h.store, "image_bytes", side_effect=OSError("no photo")):
            n = sky1h.fill(client, camera, model=fake_model(), **kw)
        return n, [w for c in client.write_points.call_args_list for w in c.args[0]]

    def test_writes_its_own_fields_on_the_1h_shot_and_leaves_the_vision_read(self):
        n, [w] = self.run_fill(one_h_day())
        self.assertEqual((n, w["tags"]["label"]), (1, "02_1h_pre"))
        self.assertEqual((w["fields"]["sky1h_type"], w["fields"]["sky1h_bucket"]), ("cirrus", "canvas"))
        self.assertAlmostEqual(sum(json.loads(w["fields"]["sky1h_probs"]).values()), 1, places=2)
        self.assertNotIn("sky_type", w["fields"])  # the bucket forecast's input stays the vision read

    def test_waits_for_data_skips_done_shots_and_the_sunrise_camera(self):
        self.assertEqual(self.run_fill(one_h_day(goes_fan=None, obs_sky=None))[0], 0)
        self.assertEqual(self.run_fill(one_h_day(sky1h_bucket="grey"))[0], 0)
        self.assertEqual(self.run_fill(one_h_day(sky1h_bucket="grey"), refill=True)[0], 1)
        self.assertEqual(self.run_fill(one_h_day(), camera="wcax_tower_sunrise")[0], 0)


if __name__ == "__main__":
    unittest.main()
