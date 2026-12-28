"""Texture and colour statistics of the sky part of a photo, for the sunset-type classifier (skyfuse.py).

The HSV score measures sunset colour only; these say what the sky's surface looks like: how much is blue sky,
how much flat grey, how textured it is (cloud edges), whether the texture runs in horizontal streaks (cirrus,
bands), and whether the top of the sky is darker than the horizon (a deck with a gap under it). Pure numpy/PIL.
The sky is the part above the stored horizon line (`horizon`, a share of the height, from sunset_process).
"""
import io

import numpy as np
from PIL import Image

WIDTH = 320
NAMES = ["v_mean", "v_std", "s_mean", "blue", "grey", "warm", "dark", "texture", "edges", "streak", "top_minus_bottom",
         "block_std", "bright_spread"]


def features(image_bytes, horizon=None):
    """{name: value} for the sky region of the photo, or {} if there's no usable sky."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img = img.resize((WIDTH, round(img.height * WIDTH / img.width)))
    h = img.height
    cut = int(h * (horizon if horizon and 0.15 < horizon < 0.95 else 0.5))
    if cut < 20:
        return {}
    rgb = np.asarray(img, dtype=np.float32)[:cut] / 255
    hsv = np.asarray(img.convert("HSV"), dtype=np.float32)[:cut] / 255
    hue, sat, val = hsv[..., 0] * 360, hsv[..., 1], hsv[..., 2]
    lum = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    lit = val > 0.12
    n = max(1, lit.sum())
    blue = lit & (hue > 180) & (hue < 260) & (sat > 0.15)
    grey = lit & (sat < 0.12)
    warm = lit & ((hue < 50) | (hue > 300)) & (sat > 0.3)
    gy, gx = np.abs(np.diff(lum, axis=0))[:, :-1], np.abs(np.diff(lum, axis=1))[:-1, :]
    grad = np.hypot(gx, gy)
    mean_l = max(1e-3, float(lum.mean()))
    lap = np.abs(4 * lum[1:-1, 1:-1] - lum[:-2, 1:-1] - lum[2:, 1:-1] - lum[1:-1, :-2] - lum[1:-1, 2:])
    third = max(1, cut // 3)
    b = 8
    hb, wb = cut // b, WIDTH // b
    blocks = lum[:hb * b, :wb * b].reshape(hb, b, wb, b).mean(axis=(1, 3)) if hb and wb else lum
    return {
        "v_mean": float(val.mean()), "v_std": float(val.std()), "s_mean": float(sat[lit].mean()) if lit.any() else 0.0,
        "blue": float(blue.sum() / n), "grey": float(grey.sum() / n), "warm": float(warm.sum() / n),
        "dark": float(1 - lit.mean()),
        "texture": float(lap.mean() / mean_l), "edges": float((grad > 0.04).mean()),
        # Horizontal streaks and bands change brightness going up the image more than across it.
        "streak": float(gy.mean() / max(1e-4, gx.mean())),
        "top_minus_bottom": float(lum[:third].mean() - lum[-third:].mean()),
        "block_std": float(blocks.std() / mean_l),
        "bright_spread": float(np.percentile(lum, 95) - np.percentile(lum, 5)),
    }
