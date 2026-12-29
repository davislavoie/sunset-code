"""Checks for the 3-line fan, the sky type and the bucket forecast. Run: python -m unittest ai_analysis.test_buckets"""

import json
import math
import unittest
from unittest import mock

from ai_analysis import buckets, fan, predict, skytype


def fan_reading(low=0, mid=0, high=0, tot=0, **override):
    r = {f"{ln}{km}_{lay}": v for ln in fan.LINES for km in fan.KM
         for lay, v in (("low", low), ("mid", mid), ("high", high), ("tot", tot))}
    r.update(override)
    return r


class FanTests(unittest.TestCase):
    def test_points(self):
        pts = fan.points(44.0, -73.0, 270)
        self.assertEqual(len(pts), 12)
        c160 = next(p for p in pts if p[:2] == ("c", 160))
        self.assertAlmostEqual(c160[2], 44.0, delta=0.15)  # due west: about the same latitude
        self.assertLess(c160[3], -74.9)
        l80 = next(p for p in pts if p[:2] == ("l", 80))
        self.assertLess(l80[2], 44.0)  # 35 deg left of west is south of it

    def test_summaries(self):
        self.assertEqual(fan.summaries({}), {})
        s = fan.summaries(fan_reading())
        self.assertEqual((s["fan_clear"], s["fan_c_clear"], s["fan_spread_tot"]), (1.0, 1.0, 0.0))
        cloudy_c = fan_reading(**{f"c{km}_{lay}": 100 for km in fan.KM for lay in ("low", "tot")})
        s = fan.summaries(cloudy_c)
        self.assertAlmostEqual(s["fan_clear"], 2 / 3)
        self.assertEqual(s["fan_c_clear"], 0.0)
        self.assertEqual(s["fan_c_far_low"], 100)
        self.assertAlmostEqual(s["fan_sides_minus_c_tot"], -100)
        self.assertAlmostEqual(s["fan_spread_tot"], math.sqrt(10000 / 3 * 2 / 2) * 1, delta=1e-6)  # std of 100,0,0


# A two-class model: x0 <= 5 -> class A, else B; regressors give 20 for A, 80 for B.
TOY = {"trained_through": "2026-01-01", "variants": [
    {"name": "buckets+sky", "requires": ["a_cover"], "horizons": {"02_1h_pre": {
        "features": ["relative_humidity_2m", "a_cover"],
        "classifier": {"classes": ["grey", "clear"], "baseline": [0.0, 0.0],
                       "trees": [[[[0, 50.0, 1, 1, 2, 0], [-1, 0, 0, 0, 0, -3.0], [-1, 0, 0, 0, 0, 3.0]]],
                                 [[[0, 50.0, 1, 1, 2, 0], [-1, 0, 0, 0, 0, 3.0], [-1, 0, 0, 0, 0, -3.0]]]]},
        "regressors": {"grey": {"mean": 10.0}, "clear": {"mean": 90.0}}}}},
    {"name": "buckets", "requires": [], "horizons": {h: {
        "features": ["relative_humidity_2m"],
        "classifier": {"classes": ["grey", "clear"], "baseline": [0.0, 0.0],
                       "trees": [[[[0, 50.0, 0, 1, 2, 0], [-1, 0, 0, 0, 0, -3.0], [-1, 0, 0, 0, 0, 3.0]]],
                                 [[[0, 50.0, 0, 1, 2, 0], [-1, 0, 0, 0, 0, 3.0], [-1, 0, 0, 0, 0, -3.0]]]]},
        "regressors": {"grey": {"mean": 20.0}, "clear": {"baseline": 70.0, "trees": [[[-1, 0, 0, 0, 0, 10.0]]]}}}
        for h in ("01_2h_pre", "02_1h_pre")}}]}


class BucketTests(unittest.TestCase):
    def point(self, label, rh, **extra):
        return {"time": "2026-09-01T22:00:00Z", "camera": "btv_echo_cam", "label": label,
                "relative_humidity_2m": rh, **extra}

    def test_features(self):
        x = buckets.features(self.point("02_1h_pre", 40, obs_cover="bad"), "btv_echo_cam", 55.0)
        self.assertEqual((x["relative_humidity_2m"], x["score_pct"], x["cam_btv_echo_cam"]), (40.0, 55.0, 1.0))
        self.assertTrue(math.isnan(x["obs_cover"]) and math.isnan(x["a_clear"]) and math.isnan(x["fan_clear"]))
        one_h = self.point("02_1h_pre", 40, sky_bucket="canvas", sky_type_cover=60, sky_type_gap=True,
                           sky_type_model="qwen")
        x = buckets.features(one_h, "btv_echo_cam", 55.0, one_h)
        self.assertEqual((x["a_canvas"], x["a_clear"], x["a_cover"], x["a_gap"]), (1.0, 0.0, 60.0, 1.0))

    def test_tree_and_forecast(self):
        tree = [[0, 1.5, 1, 1, 2, 0], [-1, 0, 0, 0, 0, 1.0], [-1, 0, 0, 0, 0, 2.0]]
        self.assertEqual([buckets.tree_value(tree, [v]) for v in (1.0, 2.0, float("nan"))], [1.0, 2.0, 1.0])
        spec = TOY["variants"][1]["horizons"]["01_2h_pre"]
        pct, probs = buckets.forecast(spec, {"relative_humidity_2m": 30})  # dry -> clear
        self.assertGreater(probs["clear"], 0.99)
        self.assertAlmostEqual(pct, 0.8, delta=0.01)
        pct, probs = buckets.forecast(spec, {"relative_humidity_2m": 95})
        self.assertAlmostEqual(pct, 0.2, delta=0.01)
        self.assertAlmostEqual(sum(probs.values()), 1.0)

    def test_pick_needs_sky_read(self):
        no_sky = buckets.features(self.point("02_1h_pre", 30), "btv_echo_cam", 50)
        self.assertEqual(buckets.pick(TOY, "02_1h_pre", no_sky)[0], "buckets")
        one_h = self.point("02_1h_pre", 30, sky_bucket="clear", sky_type_cover=0, sky_type_model="qwen")
        with_sky = buckets.features(one_h, "btv_echo_cam", 50, one_h)
        self.assertEqual(buckets.pick(TOY, "02_1h_pre", with_sky)[0], "buckets+sky")
        self.assertIsNone(buckets.pick(TOY, "03_45m_pre", with_sky))

    def test_predict_uses_bucket_model_after_training_days_only(self):
        one_h = self.point("02_1h_pre", 30, sky_bucket="clear", sky_type_cover=0, sky_type_model="qwen")
        two_h = self.point("01_2h_pre", 30)
        from datetime import date
        self.assertIsNone(predict.bucket_forecast(TOY, "02_1h_pre", one_h, "btv_echo_cam", 0.5, one_h, date(2025, 12, 1)))
        pct, used, extra = predict.bucket_forecast(TOY, "02_1h_pre", one_h, "btv_echo_cam", 0.5, one_h, date(2026, 9, 1))
        self.assertEqual(used, "buckets+sky")
        self.assertEqual(extra["bucket_forecast"], "clear")
        self.assertAlmostEqual(sum(json.loads(extra["bucket_probs"]).values()), 1.0, places=2)
        # At 2h the 1h sky read is in the future: never used.
        _, used, _ = predict.bucket_forecast(TOY, "01_2h_pre", two_h, "btv_echo_cam", 0.5, one_h, date(2026, 9, 1))
        self.assertEqual(used, "buckets")


class SkyTypeTests(unittest.TestCase):
    def test_fields(self):
        f = skytype.fields("cirrus", 140, True, "m")
        self.assertEqual((f["sky_bucket"], f["sky_type_cover"], f["sky_type_gap"]), ("canvas", 100.0, True))
        self.assertEqual(skytype.fields("nonsense", 10, False, "m")["sky_type"], "unusable")

    def test_todo(self):
        day = [{"time": f"2026-09-01T22:{m:02d}:00Z", "label": lab, "score": s, "camera": "btv_echo_cam"}
               for m, lab, s in ((0, "02_1h_pre", 5), (10, "06_5m_pre", 40), (20, "08_5m_post", 30))]
        with mock.patch.object(skytype.store, "exclusion", return_value=False):
            self.assertEqual([p["label"] for p, _ in skytype.todo(day)], ["02_1h_pre"])  # window not over yet
            self.assertEqual(skytype.todo(day, "sunrise"), [])
            day.append({"time": "2026-09-01T22:40:00Z", "label": "10_30m_post", "score": 1, "camera": "btv_echo_cam"})
            self.assertEqual(sorted(p["label"] for p, _ in skytype.todo(day)), ["02_1h_pre", "06_5m_pre"])

    def test_outcome_read_skips_the_dark_30_min_frame_even_when_it_scores_best(self):
        day = [{"time": f"2026-12-20T21:{m:02d}:00Z", "label": lab, "score": s}
               for m, lab, s in ((0, "06_5m_pre", 0.1), (10, "09_15m_post", 0.0), (25, "10_30m_post", 0.2))]
        with mock.patch.object(skytype.store, "exclusion", return_value=False):
            self.assertEqual(skytype.best_window_shot(day)["label"], "06_5m_pre")

    def test_cloudy_share_uses_goes_then_the_forecast_fan(self):
        self.assertEqual(skytype.cloudy_share({"goes_fan": 0.64, "fan_clear": 1}), 0.64)
        self.assertIsNone(skytype.cloudy_share({"goes_fan": 0.1, "fan_clear": 0}))  # satellite says clear
        self.assertEqual(skytype.cloudy_share({"fan_clear": 0}), 1)
        self.assertIsNone(skytype.cloudy_share({"fan_clear": 0.5}))
        self.assertIsNone(skytype.cloudy_share({}))

    def test_outcome_bluebird_against_cloud_data_is_asked_again_with_a_hint(self):
        answers = [{"sky_type": "bluebird"}, {"sky_type": "cirrus"}]
        with mock.patch.object(skytype, "ask", side_effect=answers) as ask:
            a, extra = skytype.read_outcome(b"", {"goes_fan": 0.64}, " around sunset", "u", "sunset")
        self.assertEqual(a["sky_type"], "cirrus")
        self.assertEqual(extra, {"sky_type_width": 896, "sky_type_first": "bluebird", "sky_type_hint": 0.64})
        self.assertEqual(ask.call_args_list[0].args[4:], (896,))
        self.assertIn("64%", ask.call_args_list[1].args[5])
        with mock.patch.object(skytype, "ask", return_value={"sky_type": "bluebird"}) as ask:
            a, extra = skytype.read_outcome(b"", {"goes_fan": 0.05}, "", "u", "sunset")
        self.assertEqual((ask.call_count, extra), (1, {"sky_type_width": 896}))

    def test_an_ollama_timeout_ends_the_pass(self):
        jobs = [({"url": f"u{i}", "label": "02_1h_pre", "camera": "btv_echo_cam", "time": "2026-09-01T22:00:00Z"}, "")
                for i in range(3)]
        with mock.patch.object(skytype, "todo", return_value=jobs), \
                mock.patch.object(skytype.store, "captures", return_value=[]), \
                mock.patch.object(skytype.store, "image_bytes", return_value=b""), \
                mock.patch.object(skytype.weather, "camera_config", return_value={}), \
                mock.patch.object(skytype, "ask", side_effect=skytype.requests.Timeout) as ask:
            self.assertEqual(skytype.fill(mock.Mock(), "btv_echo_cam", "u"), 0)
        self.assertEqual(ask.call_count, 1)

    def test_old_outcome_reads_are_read_again_but_not_hand_tags(self):
        day = [{"time": f"2026-09-01T22:{m:02d}:00Z", "label": lab, "score": s, "camera": "btv_echo_cam",
                "sky_type_model": "qwen3-vl:4b"}
               for m, lab, s in ((0, "02_1h_pre", 5), (10, "06_5m_pre", 40), (40, "10_30m_post", 1))]
        with mock.patch.object(skytype.store, "exclusion", return_value=False):
            self.assertEqual([p["label"] for p, _ in skytype.todo(day)], ["06_5m_pre"])
            day[1]["sky_type_width"] = 896
            self.assertEqual(skytype.todo(day), [])
            day[1].update(sky_type_model="claude-tags", sky_type_width=None)
            self.assertEqual(skytype.todo(day), [])

    def test_outcome_read_takes_a_lit_minute_best_frame_but_not_a_dark_one(self):
        day = [{"time": f"2026-12-20T21:{m:02d}:00Z", "label": lab, "score": s}
               for m, lab, s in ((0, "06_5m_pre", 10), (5, "13_12m_post_best", 20), (25, "10_30m_post", 0))]
        with mock.patch.object(skytype.store, "exclusion", return_value=False):
            self.assertEqual(skytype.best_window_shot(day)["label"], "13_12m_post_best")
            day[1]["label"] = "13_22m_post_best"
            self.assertEqual(skytype.best_window_shot(day)["label"], "06_5m_pre")


if __name__ == "__main__":
    unittest.main()
