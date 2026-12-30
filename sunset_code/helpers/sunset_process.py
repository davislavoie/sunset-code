# %%
import json
from pathlib import Path

import cv2
import numpy as np

from sunset_code.helpers.horizon import find_horizon

# Every number in the score (hue bands, weights, contrast, soft cap) lives in hsv_score.json, which the
# dashboard reads too (overlay colours, Ranking explained), so a tweak is one edit in one place.
CONFIG = json.loads((Path(__file__).parent / "hsv_score.json").read_text())


def sky_height(img, camera=None):
    """Rows of the photo above the horizon (hsv_score.json "sky": per camera, else the top half)."""
    sky = CONFIG["sky"]
    return int(img.shape[0] * sky.get(camera, sky["default"]))


def rank_sunset(frame, camera=None):
    """Score a photo 0-100 from the colours in its sky (above the camera's horizon, top half by default).

    Returns (score, fields, hist):
      fields: the breakdown stored next to the score in InfluxDB, so the dashboard shows it without
              recomputing: per colour points / coverage / saturation, and the cloud contrast pieces.
      hist:   the sky's hue / saturation / value histograms as shares of the sky (stored separately).
    No images are drawn here (the dashboard draws the overlay in the browser); draw_overlay() in
    tests/sunset_process_testing.py makes the old annotated image for debugging.
    """
    img = cv2.imread(frame)

    if img is None:
        print(f"Error: Could not load image '{frame}'")
        return None

    # Where the sky ends: found from recent photos of the same view (horizon.py), else hsv_score.json "sky".
    # hsv_score.json "horizon_range": where a camera's horizon can be, so a chairlift cable can't count as it.
    horizon = find_horizon(frame)
    if horizon is None:
        horizon_y = sky_height(img, camera)
    else:
        low, high = CONFIG.get("horizon_range", {}).get(camera, [0, 1])
        horizon_y = int(img.shape[0] * min(max(horizon, low), high))
    sky_image = img[:horizon_y, :]

    hsv = cv2.cvtColor(sky_image, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:,:,0], hsv[:,:,1], hsv[:,:,2]
    hist = {name: (cv2.calcHist([c], [0], None, [n], [0, n]).ravel() / c.size).round(5).tolist()
            for name, c, n in (("hue", h, 180), ("saturation", s, 256), ("value", v, 256))}

    total_pixels = img.shape[0] * img.shape[1]

    #RANKING METRICS
    # Ignore near-black pixels: their hue/saturation is noise, which made dark night frames
    # score as vivid red (e.g. a black frame scoring 100). 38 = 15% of full brightness.
    bright = v >= CONFIG["min_brightness"]

    # One mask per hue band (red, orange, pink, yellow). Pink only counts at v >= 128 (half brightness):
    # dim mauve / grey-purple cloud at dusk isn't a pink sunset (analysis/hsv_tuning.md).
    fields = {}
    score = 0.0
    coloured = np.zeros_like(bright)
    for color, band in CONFIG["bands"].items():
        in_band = (h >= band["hue"][0]) & (h <= band["hue"][1]) & (s >= band["sat_min"])
        coloured |= in_band & bright
        mask = in_band & (v >= band["val_min"])
        points = calculate_saturation_weighted_score(mask, s, total_pixels, power=CONFIG["power"]) * band["weight"]
        score += points
        fields[f"{color}_points"] = float(points)
        fields[f"{color}_coverage"] = float(np.count_nonzero(mask) / total_pixels)
        fields[f"{color}_saturation"] = float(s[mask].mean()) if mask.any() else 0.0

    # Cloud colour contrast (analysis/hsv_tuning.md): several hues at once (orange with pink) and lit cloud
    # standing out from the rest of the sky look better than one flat colour. Both fitted to My ranking.
    hue_spread, lit_contrast = 0.0, 0.0
    if coloured.any():
        angle = h[coloured] * (np.pi / 90)  # OpenCV hue 0-179 around the circle, so red and pink are neighbours
        hue_spread = np.sqrt(max(0, -2 * np.log(max(np.hypot(np.cos(angle).mean(), np.sin(angle).mean()), 1e-6))))
        rest = ~coloured & bright
        if rest.any():
            lit_contrast = v[coloured].mean() - v[rest].mean()
    c = CONFIG["contrast"]
    contrast = max(0, c["hue_base"] + c["hue_slope"] * hue_spread) * max(0, c["lit_base"] + c["lit_slope"] * lit_contrast)
    score *= contrast
    fields.update(hue_spread=float(hue_spread), lit_contrast=float(lit_contrast), contrast=float(contrast))

    # Soft cap instead of min(100, score): fitted to the My ranking scores (analysis/my_rank.md, refitted in
    # hsv_tuning.md). Same order, closer to how good the days look, and big days no longer all tie at 100.
    score = round(100 * (1 - np.exp(-score / CONFIG["soft_cap"])), 2)

    fields["horizon"] = float(horizon_y / img.shape[0])  # the dashboard cuts the sky at the same row

    return score, fields, hist


def calculate_saturation_weighted_score(mask, s, total_pixels, power=2.0, bin_size=32):
    """
    Calculate score based on saturation
    """
   
    if np.count_nonzero(mask) == 0:
        return 0.0
    
    avg_saturation = s[mask].mean()
    #print(f"Average Saturation: {avg_saturation}")
    pixel_ratio = np.count_nonzero(mask) / total_pixels
    
    # Apply non-linear weighting: higher saturation values are amplified exponentially
    score = (pixel_ratio * (avg_saturation ** power)) / CONFIG["divisor"]
    return score


    # yellow_mask = (h >= 25) & (h <= 35) & (s >= 15)
    # yellow_count = np.count_nonzero(yellow_mask)
    # if yellow_count == 0:
    #     yellow_score = 0.0
    # else:
    #     yellow_pixel_ratio = yellow_count / total_pixels
    #     yellow_avg_saturation = s[yellow_mask].mean()
    #     yellow_score = yellow_pixel_ratio * yellow_avg_saturation
    # print(f"Yellow Score: {yellow_score}")  



# %%
