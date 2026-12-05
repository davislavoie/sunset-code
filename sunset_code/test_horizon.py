"""Checks for horizon.py. Run: python -m unittest sunset_code.test_horizon"""

import os
import tempfile
import unittest

import cv2
import numpy as np

from sunset_code.helpers.horizon import find_horizon


def photo(path, land_seed, sky_seed, land_top=324):
    """ 960x540 photo: the same textured land below land_top for a view, a different cloudy sky every time. """
    rng = np.random.default_rng(sky_seed)
    img = np.full((540, 960, 3), 180, np.uint8)
    for _ in range(12):  # clouds in a different place in every photo
        x, y = int(rng.integers(0, 900)), int(rng.integers(60, 280))
        cv2.ellipse(img, (x, y), (int(rng.integers(30, 90)), int(rng.integers(10, 30))), 0, 0, 360, (120, 120, 140), -1)
    land = np.random.default_rng(land_seed).integers(0, 255, (540 - land_top, 960, 1), np.uint8).repeat(3, axis=2)
    img[land_top:] = cv2.resize(land, (960, 540 - land_top), interpolation=cv2.INTER_NEAREST)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, img)


class Horizon(unittest.TestCase):
    def test_finds_the_still_scenery_and_keeps_views_apart(self):
        cam = tempfile.mkdtemp()
        for day in (1, 2, 3):
            folder = os.path.join(cam, "2026", "01-January", f"01-0{day}-2026")
            photo(os.path.join(folder, f"05_15m_pre_01-0{day}-2026.jpg"), land_seed=1, sky_seed=day)
            photo(os.path.join(folder, f"06_5m_pre_01-0{day}-2026.jpg"), land_seed=1, sky_seed=10 + day)
        # The camera turned to another view for one shot on day 3: only 1 photo of that view.
        other = os.path.join(cam, "2026", "01-January", "01-03-2026", "07_sunset_01-03-2026.jpg")
        photo(other, land_seed=2, sky_seed=99, land_top=405)

        horizon = find_horizon(os.path.join(cam, "2026", "01-January", "01-03-2026", "06_5m_pre_01-03-2026.jpg"))
        self.assertAlmostEqual(horizon, 0.6, delta=0.02)
        self.assertIsNone(find_horizon(other))  # too few photos of its view: falls back to hsv_score.json

    def test_photos_from_one_evening_dont_make_a_horizon(self):
        # A new view with only one evening of photos: minutes apart, the clouds hardly move, so they look as
        # still as the land (2025-05-29: the line landed on a cloud band). One day isn't enough to tell.
        cam = tempfile.mkdtemp()
        folder = os.path.join(cam, "2026", "01-January", "01-01-2026")
        for label in ("06_5m_pre", "07_sunset", "08_5m_post"):
            photo(os.path.join(folder, f"{label}_01-01-2026.jpg"), land_seed=1, sky_seed=7)  # same clouds
        self.assertIsNone(find_horizon(os.path.join(folder, "08_5m_post_01-01-2026.jpg")))

        # Over two hours of the same evening the clouds move, so one evening is enough.
        for i, label in enumerate(("01_2h_pre", "02_1h_pre", "04_30m_pre")):
            photo(os.path.join(folder, f"{label}_01-01-2026.jpg"), land_seed=1, sky_seed=20 + i)
        self.assertAlmostEqual(find_horizon(os.path.join(folder, "08_5m_post_01-01-2026.jpg")), 0.6, delta=0.02)

    def test_pre_dawn_shots_on_a_sunrise_camera_dont_make_a_horizon(self):
        # Two mornings with daylight shots at and after sunrise (land from 60% down)...
        cam = tempfile.mkdtemp()
        for day in (1, 2):
            folder = os.path.join(cam, "2026", "01-January", f"01-0{day}-2026")
            for i, label in enumerate(("07_sunrise", "08_5m_post", "09_15m_post")):
                photo(os.path.join(folder, f"{label}_01-0{day}-2026.jpg"), land_seed=1, sky_seed=10 * day + i)
        # ...then a morning that so far only has dark pre-dawn shots: black, with the same town lights lower
        # down. Before 07_sunrise was taken these were counted as daylight, and the lights became the horizon.
        folder = os.path.join(cam, "2026", "01-January", "01-03-2026")
        os.makedirs(folder)
        lights = np.random.default_rng(5).integers(0, 960 * 140, 400)
        for label in ("01_2h_pre", "02_1h_pre", "03_45m_pre"):
            img = np.full((540, 960, 3), 40, np.uint8)
            for p in lights:
                cv2.circle(img, (int(p % 960), 400 + int(p // 960)), 3, (200, 230, 255), -1)
            cv2.imwrite(os.path.join(folder, f"{label}_01-03-2026.jpg"), img)

        horizon = find_horizon(os.path.join(folder, "03_45m_pre_01-03-2026.jpg"))
        self.assertTrue(horizon is None or abs(horizon - 0.6) < 0.02, horizon)


if __name__ == "__main__":
    unittest.main()
