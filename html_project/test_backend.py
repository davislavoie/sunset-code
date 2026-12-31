"""Checks for picking each day's best shot (no database needed). Run: python -m unittest html_project.test_backend"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from html_project import backend


def shot(time, score, label="07_sunset", **fields):
    return {"time": time, "score": score, "label": label, "url": f"http://x/{time}.jpg", **fields}


class BestShot(unittest.TestCase):
    def test_highest_score_wins_and_excluded_shots_cant(self):
        self.assertEqual(backend.best_shot([shot("a", 40.0), shot("b", 60.0)])["time"], "b")
        self.assertEqual(backend.best_shot([shot("a", 40.0), shot("b", 90.0, thumb=-1)])["time"], "a")
        self.assertIsNone(backend.best_shot([shot("b", 90.0, thumb=-1)]))

    def test_glass_bonus_steps_and_wins_within_the_bump_but_not_beyond(self):
        self.assertEqual([backend.glass_bonus({"score": 50, "mirror_score": m}) for m in (None, -1.0, 0.34, 0.35, 0.44, 0.45, 0.9)],
                         [0, 0, 0, 5, 5, 8, 8])

    def test_no_glass_bonus_on_grey_or_rainy_shots(self):
        self.assertEqual(backend.glass_bonus({"score": 0.0, "mirror_score": 0.5}), 0)  # 2025-05-31: grey, 0 HSV
        self.assertEqual(backend.glass_bonus({"score": 50, "mirror_score": 0.5, "precipitation": 7.6}), 0)
        self.assertEqual(backend.glass_bonus({"score": 10, "mirror_score": 0.5, "precipitation": 0.0}), 8)
        self.assertEqual(backend.best_shot([shot("a", 0.0), shot("g", 0.0, mirror_score=0.4)])["time"], "a")
        glass = shot("g", 58.0, mirror_score=0.4)
        self.assertIs(backend.best_shot([shot("a", 62.0), glass]), glass)
        self.assertEqual(backend.best_shot([shot("a", 64.0), glass])["time"], "a")

    def test_thumbs_up_beats_everything(self):
        liked = shot("a", 40.0, thumb=1, view_blocked=True)
        self.assertIs(backend.best_shot([liked, shot("g", 58.0, mirror_score=0.6)]), liked)


class CameraData(unittest.TestCase):
    def test_ranked_day_comes_from_the_captures(self):
        points = [shot("2025-05-17T00:12:00Z", 30.0, "06_5m_pre"),
                  shot("2025-05-17T00:17:00Z", 55.0, "07_sunset", contrast=1.2, red_points=3.0)]
        fake = mock.Mock()
        # The captures for the capture query; nothing for the others (admin zoom settings, ...).
        fake.query.side_effect = lambda q, **kw: mock.Mock(get_points=lambda: iter(points if "day_zoom" not in q else []))
        with mock.patch.object(backend, "client", fake):
            data = backend.fetch_camera_data("cam")
        self.assertEqual([d["Label"] for d in data["all_data"]], ["06_5m_pre", "07_sunset"])
        [ranked] = data["ranked_images"]
        self.assertEqual((ranked["Date"], ranked["Label"], ranked["Score"]), ("2025-05-16", "07_sunset", 55.0))
        self.assertEqual(ranked["Breakdown"], {"red_points": 3.0, "contrast": 1.2})
        self.assertIsNone(data["all_data"][0]["Breakdown"])  # scored before breakdowns were stored


class Thumbs(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        self.tmp = Path(tempfile.mkdtemp())
        photo = self.tmp / "pictures" / "sunset_images" / "cam" / "07_sunset.jpg"
        photo.parent.mkdir(parents=True)
        Image.new("RGB", (1920, 1080), (200, 120, 40)).save(photo)
        (self.tmp / "pictures" / "secret.txt").write_text("no")
        patches = [mock.patch.object(backend, "IMAGE_BASE_URL", "http://nuc:8080"),
                   mock.patch.object(backend, "PICTURES_DIR", self.tmp / "pictures"),
                   mock.patch.object(backend, "THUMB_DIR", self.tmp / "thumbs")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.client = backend.app.test_client()

    def get(self, url, w=480):
        return self.client.get("/api/thumb", query_string={"url": url, "w": w})

    def test_makes_and_caches_a_small_copy(self):
        from io import BytesIO
        from PIL import Image
        r = self.get("http://nuc:8080/sunset_images/cam/07_sunset.jpg")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Image.open(BytesIO(r.data)).size, (480, 270))
        self.assertIn("immutable", r.headers["Cache-Control"])
        self.assertTrue((self.tmp / "thumbs" / "480" / "sunset_images" / "cam" / "07_sunset.jpg").is_file())
        r.close()

    def test_only_our_photos(self):
        self.assertEqual(self.get("http://evil:8080/sunset_images/cam/07_sunset.jpg").status_code, 400)
        self.assertEqual(self.get("http://nuc:8080/../../etc/passwd.jpg").status_code, 400)
        self.assertEqual(self.get("http://nuc:8080/%2e%2e/%2e%2e/x.jpg").status_code, 400)
        self.assertEqual(self.get("http://nuc:8080/secret.txt").status_code, 400)
        self.assertEqual(self.get("http://nuc:8080/sunset_images/cam/07_sunset.jpg", w=4000).status_code, 400)
        self.assertEqual(self.get("http://nuc:8080/sunset_images/cam/missing.jpg").status_code, 404)


class CameraRequests(unittest.TestCase):
    def setUp(self):
        self.client = backend.app.test_client()
        self.db = mock.patch.object(backend, "client").start()
        self.addCleanup(mock.patch.stopall)
        self.db.query.return_value.get_points.return_value = []

    def test_request_is_saved_with_only_known_fields(self):
        r = self.client.post("/api/camera-requests", json={"stream_url": "https://youtu.be/x", "name": "Pier cam",
                                                            "mode": "weird", "is_admin": True})
        self.assertEqual(r.status_code, 200)
        fields = self.db.write_points.call_args[0][0][0]["fields"]
        self.assertEqual((fields["name"], fields["mode"], fields["dismissed"]), ("Pier cam", "sunset", False))
        self.assertNotIn("is_admin", fields)

    def test_needs_a_link_and_caps_pending(self):
        self.assertEqual(self.client.post("/api/camera-requests", json={"stream_url": "javascript:x"}).status_code, 400)
        self.db.query.return_value.get_points.return_value = [{"time": str(i)} for i in range(backend.MAX_PENDING_REQUESTS)]
        self.assertEqual(self.client.post("/api/camera-requests", json={"stream_url": "https://x"}).status_code, 429)

    def test_dismissed_requests_drop_out(self):
        self.db.query.return_value.get_points.return_value = [
            {"time": "a", "stream_url": "https://x", "dismissed": False}, {"time": "b", "stream_url": "https://y", "dismissed": True}]
        with mock.patch.object(backend, "ADMIN_PASSWORD", "pw"):
            r = self.client.get("/api/admin/camera-requests", headers={"Authorization": "Basic eDpwdw=="})  # x:pw
        self.assertEqual([r["id"] for r in r.json], ["a"])


class AdminPassword(unittest.TestCase):
    def setUp(self):
        self.client = backend.app.test_client()
        mock.patch.object(backend, "client").start()
        self.addCleanup(mock.patch.stopall)

    def test_admin_needs_the_password(self):
        import base64
        basic = lambda pw: {"Authorization": "Basic " + base64.b64encode(f"x:{pw}".encode()).decode()}
        with mock.patch.object(backend, "ADMIN_PASSWORD", "secret"):
            self.assertEqual(self.client.get("/api/admin/camera-requests").status_code, 401)
            self.assertEqual(self.client.get("/api/admin/camera-requests", headers=basic("nope")).status_code, 401)
            self.assertEqual(self.client.get("/api/admin/camera-requests", headers=basic("secret")).status_code, 200)
            self.assertEqual(self.client.get("/admin/config").status_code, 401)
            self.assertEqual(self.client.get("/api/camera-locations").status_code, 200)  # public stays open
            self.assertEqual(self.client.get("/api/admin/status").json, {"admin": False})  # no login box
            self.assertEqual(self.client.get("/api/admin/status", headers=basic("secret")).json, {"admin": True})
        with mock.patch.object(backend, "ADMIN_PASSWORD", ""):
            self.assertEqual(self.client.get("/api/admin/camera-requests", headers=basic("")).status_code, 503)



class Hardening(unittest.TestCase):
    """Audit 2026-12-26 items 5 and 7."""

    def test_unknown_camera_is_refused_and_not_cached(self):
        fake = mock.Mock()
        fake.query.return_value = mock.Mock(get_points=lambda: iter([{"value": "cam"}]))
        with mock.patch.object(backend, "client", fake), mock.patch.object(backend, "_known", {"ts": 0, "cameras": set()}), \
                mock.patch.object(backend, "_cache", {}), mock.patch.object(backend, "fetch_camera_data", return_value={}):
            app = backend.app.test_client()
            self.assertEqual(app.get("/api/data?camera=made-up").status_code, 404)
            self.assertEqual(backend._cache, {})
            self.assertEqual(app.get("/api/data?camera=cam").status_code, 200)
            self.assertEqual(list(backend._cache), ["cam"])

    def test_image_proxy_serves_photos_only(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(backend, "IMAGE_BASE_URL", "http://img:8080"), \
                mock.patch.object(backend, "PICTURES_DIR", Path(d)):
            Path(d, "a").mkdir()
            Path(d, "a", "x.jpg").write_bytes(b"jpg")
            Path(d, "a", "notes.txt").write_text("not a photo")
            app = backend.app.test_client()
            get = lambda u: app.get("/api/image-proxy", query_string={"url": u}).status_code
            self.assertEqual(get("http://img:8080/a/x.jpg"), 200)
            for url in ("http://img:8080/", "http://img:8080/a/", "http://img:8080/a/notes.txt"):
                self.assertEqual(get(url), 404, url)


class BadRequests(unittest.TestCase):
    """Malformed requests get a 400, not a 500 (bug hunt 2026-12-31)."""

    def test_json_that_is_not_an_object_and_a_missing_hist_timestamp(self):
        app = backend.app.test_client()
        for body in ("[1, 2]", '"x"', "not json"):
            self.assertEqual(app.post("/api/vote", data=body, content_type="application/json").status_code, 400, body)
            self.assertEqual(app.post("/api/camera-requests", data=body, content_type="application/json").status_code, 400, body)
        self.assertEqual(app.get("/api/hist").status_code, 400)
        self.assertEqual(app.get("/api/hist?camera=cam&ts=yesterday").status_code, 400)


class ConfigCheck(unittest.TestCase):
    """Audit 2026-12-31 item 2: settings that would crash-loop a capture container are refused."""

    def test_bad_camera_settings_are_refused(self):
        ok = {"LAT": "44.48", "LON": -73.2, "ALTITUDE": "100", "MODE": "sunset", "YOUTUBE_URL": "https://x"}
        self.assertIsNone(backend.config_error(ok))
        for bad in ({"LAT": "44,5"}, {"MODE": "dusk"}, {"YOUTUBE_URL": "https://x\nINFLUXDB_HOST=evil"}, {"LON": None}):
            self.assertIsNotNone(backend.config_error({**ok, **bad}), bad)


class ThumbCache(unittest.TestCase):
    """Audit 2026-12-26 items 14 and 15."""

    def test_two_first_requests_for_one_thumbnail_both_succeed(self):
        from concurrent.futures import ThreadPoolExecutor
        from PIL import Image
        with tempfile.TemporaryDirectory() as pics, tempfile.TemporaryDirectory() as thumbs, \
                mock.patch.object(backend, "PICTURES_DIR", Path(pics)), mock.patch.object(backend, "THUMB_DIR", Path(thumbs)):
            Image.new("RGB", (2000, 1200), "orange").save(Path(pics, "x.jpg"))
            src = Path(pics, "x.jpg").resolve()
            outs = [backend.thumb_path(src, 480)] * 8
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(lambda out: backend.make_thumb(src, out, 480), outs))  # raised FileNotFoundError before
            self.assertEqual([p.name for p in Path(thumbs).rglob("*")], ["480", "x.jpg"])

    def test_prune_removes_thumbnails_of_deleted_photos_only(self):
        with tempfile.TemporaryDirectory() as pics, tempfile.TemporaryDirectory() as thumbs, \
                mock.patch.object(backend, "PICTURES_DIR", Path(pics)), mock.patch.object(backend, "THUMB_DIR", Path(thumbs)):
            Path(pics, "a").mkdir()
            Path(pics, "a", "kept.jpg").write_bytes(b"jpg")
            for width in backend.THUMB_WIDTHS:
                Path(thumbs, str(width), "a").mkdir(parents=True)
                Path(thumbs, str(width), "a", "kept.jpg").write_bytes(b"t")
                Path(thumbs, str(width), "a", "gone.jpg").write_bytes(b"t")
            self.assertEqual(backend.prune_thumbs(), 2)
            self.assertEqual(sorted(p.name for p in Path(thumbs).rglob("*.jpg")), ["kept.jpg", "kept.jpg"])

    def test_minutes_with_a_bad_date_is_a_400(self):
        app = backend.app.test_client()
        self.assertEqual(app.get("/api/minutes?camera=cam").status_code, 400)
        self.assertEqual(app.get("/api/minutes?camera=cam&date=yesterday").status_code, 400)


class Votes(unittest.TestCase):
    def test_switching_a_vote_moves_one_count_and_unknown_days_are_refused(self):
        fake = mock.Mock()
        fake.query.return_value.items.return_value = [(("sunset_votes", {"camera": "cam", "date": "2025-05-16"}),
                                                       iter([{"up": 0.0, "down": 1.0}]))]
        app = backend.app.test_client()
        with mock.patch.object(backend, "client", fake), mock.patch.object(
                backend, "fetch_camera_data_cached", return_value={"ranked_images": [{"Date": "2025-05-16"}]}):
            res = app.post("/api/vote", json={"camera": "cam", "date": "2025-05-16", "from": 1, "to": -1})
            self.assertEqual(res.json, {"camera": "cam", "date": "2025-05-16", "up": 0, "down": 1})
            [[point]] = fake.write_points.call_args.args
            self.assertEqual(point["fields"], {"up": -1.0, "down": 1.0})
            self.assertEqual(app.post("/api/vote", json={"camera": "cam", "date": "2025-01-01", "from": 0, "to": 1}).status_code, 404)
            self.assertEqual(app.post("/api/vote", json={"camera": "cam", "date": "2025-05-16", "from": 1, "to": 1}).status_code, 400)
            self.assertEqual(app.post("/api/vote", json={"camera": "cam", "date": "2025-05-16", "from": 0, "to": 5}).status_code, 400)
            self.assertEqual(fake.write_points.call_count, 1)


class TonightTest(unittest.TestCase):
    def test_unknown_camera_is_404_and_a_forecast_is_cached(self):
        client = backend.app.test_client()
        self.assertEqual(client.get("/api/tonight?camera=../etc").status_code, 404)
        cam = sorted(backend.get_config_dir().glob("*.env"))[0].stem
        backend.TONIGHT_CACHE.clear()
        from ai_analysis import tonight
        with mock.patch.object(tonight, "forecast", return_value={"when": "Tonight", "verdict": "Clear toward the sun"}) as f:
            self.assertEqual(client.get(f"/api/tonight?camera={cam}").json["verdict"], "Clear toward the sun")
            client.get(f"/api/tonight?camera={cam}")
            self.assertEqual(f.call_count, 1)


class DaySkyType(unittest.TestCase):
    def test_best_shot_read_then_another_shot_but_never_the_1h_forecast_input(self):
        t = lambda typ, model="qwen3-vl:4b": {"type": typ, "bucket": "x", "model": model}
        best = {"Label": "13_12m_post_best", "SkyType": None}
        shots = [(None, {"Label": "02_1h_pre", "SkyType": t("overcast")}),
                 (None, {"Label": "08_5m_post", "SkyType": t("cirrus")}),
                 (None, {"Label": "09_15m_post", "SkyType": t("breakup", "claude-tags")}), (None, best)]
        self.assertEqual(backend.day_sky_type(shots, best)["type"], "breakup")
        self.assertEqual(backend.day_sky_type(shots[:2] + [(None, best)], best)["type"], "cirrus")
        self.assertIsNone(backend.day_sky_type(shots[:1] + [(None, best)], best))
        best["SkyType"] = t("bluebird")
        self.assertEqual(backend.day_sky_type(shots, best)["type"], "bluebird")

    def test_vision_reads_of_the_dark_30_min_frame_are_skipped(self):
        t = lambda typ, model="qwen3-vl:4b": {"type": typ, "bucket": "x", "model": model}
        dark = {"Label": "10_30m_post", "SkyType": t("bluebird")}
        shots = [(None, {"Label": "09_15m_post", "SkyType": t("overcast")}), (None, dark)]
        self.assertEqual(backend.day_sky_type(shots, dark)["type"], "overcast")
        dark["SkyType"] = t("cirrus", "claude-tags")
        self.assertEqual(backend.day_sky_type(shots, dark)["type"], "cirrus")


class Gzip(unittest.TestCase):
    def test_big_json_is_gzipped_only_when_asked(self):
        import gzip, json
        with backend.app.test_request_context(headers={"Accept-Encoding": "gzip"}):
            r = backend.gzip_json(backend.jsonify(list(range(2000))))
            self.assertEqual(r.headers["Content-Encoding"], "gzip")
            self.assertEqual(json.loads(gzip.decompress(r.get_data())), list(range(2000)))
        with backend.app.test_request_context():
            self.assertNotIn("Content-Encoding", backend.gzip_json(backend.jsonify(list(range(2000)))).headers)


if __name__ == "__main__":
    unittest.main()
