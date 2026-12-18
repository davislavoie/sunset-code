"""Bucket-first sunset forecast for the 2h and 1h shots (analysis/buckets/README.md).

1. A classifier gives the chance of each sunset bucket: clear, canvas (cirrus / mid-level broken), puffy, breakup,
   grey, haze.
2. A score model per bucket gives the expected percentile if it's that kind of evening.
3. The forecast is the probability-weighted expected percentile.

Against My ranking it tracked far better than the single straight line (1h rho 0.23 -> 0.36 leave-one-month-out),
and somewhat better on the HSV score (2h 0.59 -> 0.62).

The models are gradient-boosted trees fitted by analysis/buckets/train_live.py with scikit-learn and exported to
bucket_model.json, so this evaluates them in plain Python (no scikit-learn on the NUC). features() is the one place
inputs are built, used by both the training script and predict.py, so training matches what's live.
"""

import json
import math
from pathlib import Path

from . import store

MODEL_FILE = Path(__file__).with_name("bucket_model.json")
NAN = float("nan")

WX = ["cloud_cover_low", "cloud_cover_mid", "cloud_cover_high", "cloud_cover_total", "relative_humidity_2m",
      "dew_point_2m", "temperature_2m", "visibility", "precipitation_probability", "precipitation"]
PATH = [f"path{km}_{m}cloud_cover_{lay}" for km in (13, 40, 80) for m in ("", "icon_") for lay in ("low", "mid", "high")]
GOES = [f"goes_{k}" for k in ("fan", "over", "near", "far", "low_over", "low_near", "low_far", "mid_over", "mid_near",
                              "mid_far", "high_over", "high_near", "high_far", "top_near", "top_far", "cod_far")]
OBS = ["obs_cover", "obs_ceiling_ft", "obs_visibility_mi", "obs_rh"]
SHOT = ["contrast", "hue_spread", "lit_contrast"]
FAN = ["fan_clear", "fan_c_clear", "fan_spread_tot", "fan_spread_low", "fan_low", "fan_mid", "fan_high",
       "fan_c_far_low", "fan_sides_minus_c_tot"]
CAMS = ["bolton_summit_cam", "btv_echo_cam", "wcax_tower_sunrise", "wcax_tower_sunset"]
BUCKETS = ["clear", "canvas", "puffy", "breakup", "grey", "haze"]
SKY = [f"a_{b}" for b in BUCKETS] + ["a_cover", "a_gap"]


def num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return NAN
    return v if math.isfinite(v) else NAN


def features(point, camera, shot_pct, one_h=None):
    """Every input for this 2h/1h shot. shot_pct: the shot's HSV score as a percentile (0-100) of the camera's
    earlier daily bests. one_h: the day's 1h shot, whose sky type (skytype.py, vision model) is an input when
    read. Missing values are NaN; the trees send those down the side learned for them."""
    day = store.local_date(point)
    doy = day.timetuple().tm_yday
    x = {k: num(point.get(k)) for k in WX + PATH + GOES + OBS + SHOT + FAN}
    x.update(season_s=math.sin(2 * math.pi * doy / 365), season_c=math.cos(2 * math.pi * doy / 365),
             score_pct=num(shot_pct), **{f"cam_{c}": float(c == camera) for c in CAMS})
    sky_read = one_h is not None and one_h.get("sky_bucket") and one_h.get("sky_type_model") not in (None, "missing")
    for b in BUCKETS:
        x[f"a_{b}"] = float(one_h.get("sky_bucket") == b) if sky_read else NAN
    x["a_cover"] = num(one_h.get("sky_type_cover")) if sky_read else NAN
    x["a_gap"] = float(bool(one_h.get("sky_type_gap"))) if sky_read else NAN
    return x


# ---- exported gradient-boosted trees ----
# A tree is a list of nodes [feature index, threshold, missing goes left (0/1), left, right, value]; a leaf has
# feature index -1 and carries the value. Learning rate is already in the leaf values (as in scikit-learn).

def tree_value(tree, row):
    i = 0
    while tree[i][0] >= 0:
        f, thr, miss_left, left, right, _ = tree[i]
        v = row[f]
        i = (left if miss_left else right) if v != v else (left if v <= thr else right)
    return tree[i][5]


def regress(model, row):
    if "mean" in model:
        return model["mean"]
    return model["baseline"] + sum(tree_value(t, row) for t in model["trees"])


def classify(model, row):
    """Softmax over the classes' summed tree outputs -> {class: probability}."""
    raw = [b + sum(tree_value(t, row) for t in trees) for b, trees in zip(model["baseline"], model["trees"])]
    top = max(raw)
    e = [math.exp(r - top) for r in raw]
    return {c: v / sum(e) for c, v in zip(model["classes"], e)}


def load(path=MODEL_FILE):
    return json.loads(Path(path).read_text()) if Path(path).exists() else None


def forecast(spec, x):
    """spec: one horizon's entry in bucket_model.json. -> (percentile 0..1, {bucket: probability})."""
    row = [x.get(f, NAN) for f in spec["features"]]
    probs = classify(spec["classifier"], row)
    pct = sum(p * regress(spec["regressors"][b], row) for b, p in probs.items())
    return min(1.0, max(0.0, pct / 100)), probs


def pick(model, horizon, x):
    """The first variant in the file with every required input for this shot (the sky read is the one that can be
    missing), or None."""
    for variant in (model or {}).get("variants", []):
        spec = variant["horizons"].get(horizon)
        if spec and all(x.get(f) == x.get(f) for f in variant.get("requires", [])):
            return variant["name"], spec
    return None
