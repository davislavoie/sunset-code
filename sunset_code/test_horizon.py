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


if __name__ == "__main__":
    unittest.main()
