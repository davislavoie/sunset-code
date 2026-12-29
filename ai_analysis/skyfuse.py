"""The evening's sunset type from every data source at once, written onto the day's best lit shot.

The vision model's own read of the best shot (skytype.py) is one opinion, and a poor one on its own: on the
hand-checked history it never called a cirrus or mid-level-cloud evening "canvas" (it says "bluebird" when the
clouds are lit). This combines, per camera-day:
  GOES (observed cloud by layer, top height, optical depth, now and an hour earlier), METAR (KBTV observed
  layers, visibility, haze), the photos' colour (the HSV score breakdown on the best shot and at sunset), the
  photos' texture (skyfeat.py on the 15m-before, sunset and best shots), the vision model's reads of the pre shots
  (sky.py) and its 1h type, band/glass measures, season and camera.
skytype_model.json (fitted by analysis/buckets/train_skytype.py on the v3 reference labels) holds gradient-boosted
trees, evaluated in plain Python like bucket_model.json.

Fields written on the best lit shot: sky_type, sky_bucket (the combined call), sky_type_model = "skyfuse",
sky_type_probs (JSON {bucket: chance}). The vision model's own read stays in sky_type_vision (skytype.py).
"""
import json
import logging
import math
import re
from pathlib import Path

import requests

from . import buckets, skyfeat, skytype, store

log = logging.getLogger(__name__)

MODEL_FILE = Path(__file__).with_name("skytype_model.json")
MODEL_NAME = "skyfuse"
NAN = float("nan")

GOES = [f"goes_{k}" for k in ("fan", "over", "near", "far")] + \
    [f"goes_{l}_{w}" for l in ("low", "mid", "high", "top", "cod") for w in ("over", "near", "far")]
FORECAST = ["fan_clear", "fan_c_clear", "fan_low", "fan_mid", "fan_high", "fan_spread_tot", "fan_spread_low",
            "fan_c_far_low", "fan_sides_minus_c_tot", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high",
            "cloud_cover_total", "relative_humidity_2m", "precipitation", "snowfall", "visibility",
            "path40_cloud_cover_low", "path40_cloud_cover_mid", "path40_cloud_cover_high"]
METAR = ["obs_cloud", "obs_ceiling_ft", "obs_visibility_mi", "obs_rh", "m_low", "m_mid", "m_high", "m_haze", "m_precip"]
HSV = ["score", "hue_spread", "lit_contrast", "contrast"] + \
    [f"{c}_{k}" for c in ("red", "orange", "yellow", "pink") for k in ("coverage", "saturation")]
SKY = ["sky_cloud_cover", "sky_gap", "sky_gap_thickness", "sky_lit", "sky_quality", "sky_overhead", "sky_underside_lit"]
OTHER = ["horizon_lift", "mirror_score"]
CAMS = ["btv_echo_cam", "bolton_summit_cam", "wcax_tower_sunset", "wcax_tower_sunrise"]
COVER = {"FEW": .19, "SCT": .44, "BKN": .75, "OVC": 1, "VV": 1}


def num(v):
    if isinstance(v, bool):
        return float(v)
    return float(v) if isinstance(v, (int, float)) else NAN


def metar(p):
    """Layer cover from the METAR sky string ("BKN 5000 OVC 9000"): max cover below 6,500 ft / 6,500-20,000 / above,
    and haze / precipitation flags from the weather string."""
    sky = p.get("obs_sky")
    if sky is None:
        return dict.fromkeys(("m_low", "m_mid", "m_high", "m_haze", "m_precip"), NAN)
    out = {"m_low": 0.0, "m_mid": 0.0, "m_high": 0.0}
    for cov, base in re.findall(r"(FEW|SCT|BKN|OVC|VV)\s*(\d+)", sky):
        band = "m_low" if int(base) < 6500 else "m_mid" if int(base) <= 20000 else "m_high"
        out[band] = max(out[band], COVER[cov])
    wx = p.get("obs_wx") or ""
    out["m_haze"] = float(bool(re.search(r"HZ|FU|BR|FG", wx)))
    out["m_precip"] = float(bool(re.search(r"RA|SN|DZ|PL|GR|UP", wx)))
    return out


def day_features(camera, day, day_points, texture):
    """(features, best lit shot) for one camera-day, or (None, None) before its sunset window is over.
    texture(point) -> skyfeat.features of that shot's photo ({} if unavailable)."""
    d = skytype.best_window_shot(day_points)
    if not d:
        return None, None
    find = lambda pre: next((p for p in day_points if p.get("label", "").startswith(pre)), {})  # noqa: E731
    one_h, sunset = find("02_1h_pre"), find("07_")
    x = {k: num(d.get(k)) for k in GOES + FORECAST + ["obs_cloud", "obs_ceiling_ft", "obs_visibility_mi", "obs_rh"] + OTHER}
    x.update(metar(d))
    if math.isnan(x["obs_ceiling_ft"]) and d.get("obs_sky") is not None:
        x["obs_ceiling_ft"] = 30000.0  # a report with no ceiling
    for k in HSV:
        x[k] = num(d.get(k))
        x[f"sunset_{k}"] = num(sunset.get(k))
    for k in ("goes_fan", "goes_near", "goes_far"):  # an hour earlier: a deck that cleared or built
        x[f"{k}_1h"] = num(one_h.get(k))
    for pre in ("02_1h_pre", "04_30m_pre", "05_15m_pre"):
        shot = find(pre)
        for k in SKY:
            x[f"{pre[:6]}{k}"] = num(shot.get(k))
    t1 = one_h.get("sky_type") if one_h.get("sky_type_model") not in (skytype.TAGS_MODEL, MODEL_NAME) else None
    for b in skytype.BUCKETS:
        x[f"vis1h_{b}"] = float(skytype.BUCKET.get(t1) == b) if t1 else NAN
    for tag, shot in (("b", find("05_15m_pre")), ("c", sunset), ("d", d)):
        f = texture(shot) if shot else {}
        for k in skyfeat.NAMES:
            x[f"tx_{tag}_{k}"] = num(f.get(k))
    x["window_max_score"] = max((num(p.get("score")) for p in day_points if skytype.lit(p)), default=NAN)
    x["season_s"], x["season_c"] = math.sin(2 * math.pi * day.month / 12), math.cos(2 * math.pi * day.month / 12)
    for c in CAMS:
        x[f"cam_{c}"] = float(camera == c)
    return x, d


def load(path=MODEL_FILE):
    return json.loads(Path(path).read_text()) if Path(path).exists() else None


def classify(model, x):
    """-> (bucket, type, {bucket: probability}). The model's classes are sky types; a bucket's chance is the sum
    of its types', and the type is the likeliest one inside the likeliest bucket."""
    probs = buckets.classify(model["classifier"], [x.get(f, NAN) for f in model["features"]])
    by_bucket = {}
    for t, p in probs.items():
        by_bucket[skytype.BUCKET[t]] = by_bucket.get(skytype.BUCKET[t], 0) + p
    bucket = max(by_bucket, key=by_bucket.get)
    typ = max((t for t in probs if skytype.BUCKET[t] == bucket), key=probs.get)
    return bucket, typ, by_bucket


def fill(client, camera, recent=None, refill=False, model=None):
    """Write the combined sunset type onto each day's best lit shot that doesn't have it yet."""
    model = model or load()
    if not model:
        return 0
    cache = {}

    def texture(p):
        if p["url"] not in cache:
            try:
                cache[p["url"]] = skyfeat.features(store.image_bytes(p), p.get("horizon"))
            except (requests.RequestException, OSError, ValueError) as e:
                log.warning("%s: no texture for %s: %s", camera, p.get("url"), e)
                cache[p["url"]] = {}
        return cache[p["url"]]

    writes = []
    for day, day_points in store.by_day(store.captures(client, camera, recent=recent)).items():
        d = skytype.best_window_shot(day_points)
        if not d or (d.get("sky_type_model") == MODEL_NAME and not refill) or d.get("sky_type_model") == skytype.TAGS_MODEL:
            continue
        if d.get("goes_fan") is None and d.get("obs_sky") is None:
            continue  # neither satellite nor airport data yet: try again next pass
        x, d = day_features(camera, day, day_points, texture)
        bucket, typ, probs = classify(model, x)
        # sky_type_fused keeps the call when a hand-checked tag later replaces sky_type (its track record).
        writes.append(store.field_point(d, {"sky_type": typ, "sky_bucket": bucket, "sky_type_model": MODEL_NAME,
                                            "sky_type_probs": json.dumps({b: round(v, 3) for b, v in probs.items()}),
                                            "sky_type_fused": typ, "sky_bucket_fused": bucket}))
    if writes:
        client.write_points(writes)
    log.info("%s: combined sunset type on %d days", camera, len(writes))
    return len(writes)
