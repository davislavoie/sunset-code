"""Checks for the combined sunset type. Run: python -m unittest ai_analysis.test_skyfuse"""

import json
import math
import unittest
from datetime import date
from unittest import mock

from ai_analysis import skyfuse

LEAF = lambda v: [[-1, 0, 0, 0, 0, v]]  # noqa: E731


def fake_model():
    """goes_fan <= 0.3 -> bluebird, else cirrus (one split per class); overcast never wins."""
    split = lambda lo, hi: [[0, 0.3, 1, 1, 2, 0], [-1, 0, 0, 0, 0, lo], [-1, 0, 0, 0, 0, hi]]  # noqa: E731
    return {"features": ["goes_fan"], "classifier": {"classes": ["bluebird", "cirrus", "overcast"], "baseline": [0, 0, -5],
                                                     "trees": [[split(3, -3)], [split(-3, 3)], [LEAF(0)]]}}


def day(goes_fan=0.6, obs_sky="BKN 25000", model=None):
    shots = [("02_1h_pre", 5, "21:00"), ("05_15m_pre", 10, "21:45"), ("07_sunset", 60, "22:00"), ("10_30m_post", 1, "22:30")]
    pts = [{"time": f"2026-09-01T{t}:00Z", "label": lab, "score": s, "camera": "btv_echo_cam", "url": f"u/{lab}"}
           for lab, s, t in shots]
    pts[2].update(goes_fan=goes_fan, obs_sky=obs_sky, sky_type_model=model)
    return pts


class SkyFuseTests(unittest.TestCase):
    def test_metar_layers_and_flags(self):
        m = skyfuse.metar({"obs_sky": "FEW 4000 BKN 14000 OVC 25000", "obs_wx": "-SN BR"})
        self.assertEqual((m["m_low"], m["m_mid"], m["m_high"], m["m_haze"], m["m_precip"]), (.19, .75, 1, 1.0, 1.0))
        self.assertEqual(skyfuse.metar({"obs_sky": "CLR"})["m_high"], 0)
        self.assertTrue(math.isnan(skyfuse.metar({})["m_low"]))

    def test_classify_sums_types_into_buckets(self):
        bucket, typ, probs = skyfuse.classify(fake_model(), {"goes_fan": 0.8})
        self.assertEqual((bucket, typ), ("canvas", "cirrus"))
        self.assertAlmostEqual(sum(probs.values()), 1)
        self.assertEqual(skyfuse.classify(fake_model(), {"goes_fan": 0.1})[:2], ("clear", "bluebird"))
        self.assertEqual(skyfuse.classify(fake_model(), {})[0], "clear")  # this tree sends a missing value left

    def test_day_features_use_the_best_lit_shot(self):
        x, d = skyfuse.day_features("btv_echo_cam", date(2026, 9, 1), day(), lambda p: {"blue": 0.5})
        self.assertEqual(d["label"], "07_sunset")
        self.assertEqual((x["goes_fan"], x["m_high"], x["tx_d_blue"], x["cam_btv_echo_cam"]), (0.6, 0.75, 0.5, 1.0))
        self.assertEqual(skyfuse.day_features("btv_echo_cam", date(2026, 9, 1), day()[:3], dict), (None, None))

    def run_fill(self, pts, **kw):
        client = mock.Mock()
        with mock.patch.object(skyfuse.store, "captures", return_value=pts), \
                mock.patch.object(skyfuse.store, "image_bytes", side_effect=OSError("no photo")):
            n = skyfuse.fill(client, "btv_echo_cam", model=fake_model(), **kw)
        return n, [w for c in client.write_points.call_args_list for w in c.args[0]]

    def test_fill_writes_the_call_on_the_best_shot(self):
        n, written = self.run_fill(day())
        self.assertEqual(n, 1)
        f = written[0]["fields"]
        self.assertEqual((written[0]["tags"]["label"], f["sky_type"], f["sky_bucket"], f["sky_type_model"]),
                         ("07_sunset", "cirrus", "canvas", "skyfuse"))
        self.assertGreater(json.loads(f["sky_type_probs"])["canvas"], 0.9)

    def test_fill_waits_for_data_keeps_tags_and_done_days(self):
        self.assertEqual(self.run_fill(day(goes_fan=None, obs_sky=None))[0], 0)
        self.assertEqual(self.run_fill(day(model="claude-tags"))[0], 0)
        self.assertEqual(self.run_fill(day(model="skyfuse"))[0], 0)
        self.assertEqual(self.run_fill(day(model="skyfuse"), refill=True)[0], 1)


if __name__ == "__main__":
    unittest.main()
