"""What the sky looks like at the 1h-before shot, from every source at once (sunset cameras only).

The Forecast tab's "camera sees ..." used the vision model's 1h read (skytype.py), right on 55% of the v3-checked
days. This combines the same kinds of sources as skyfuse.py, all from the 1h shot itself: GOES (observed cloud by
layer), METAR, the photo's colour (HSV breakdown) and texture (skyfeat.py), the vision model's quality read (sky.py),
season and camera. Leave-one-month-out against the v3 votes' type_a: 65% (79% on unanimous days).
Fitted by analysis/buckets/fuse1h.py --write -> sky1h_model.json.

Fields written on the 1h shot: sky1h_type, sky1h_bucket, sky1h_probs (JSON {bucket: chance}). The shot's own
sky_type stays the vision read: the bucket forecast (buckets.py) was trained on it.
"""
import json
import logging
import math
from pathlib import Path

import requests

from . import skyfeat, skyfuse, store

log = logging.getLogger(__name__)

MODEL_FILE = Path(__file__).with_name("sky1h_model.json")
CAMS = skyfuse.CAMS[:3]  # the sunrise camera's 1h shot is dark
LABEL = "02_1h_pre"


def features(p, texture, camera, day):
    """The 1h shot's features. texture: skyfeat.features of its photo ({} if unavailable)."""
    num = skyfuse.num
    x = {k: num(p.get(k)) for k in skyfuse.GOES + ["obs_cloud", "obs_ceiling_ft", "obs_visibility_mi", "obs_rh"]}
    x.update(skyfuse.metar(p))
    x.update({k: num(p.get(k)) for k in skyfuse.HSV + skyfuse.SKY + ["horizon_lift"]})
    x.update({f"tx_{k}": num(texture.get(k)) for k in skyfeat.NAMES})
    x["season_s"], x["season_c"] = math.sin(2 * math.pi * day.month / 12), math.cos(2 * math.pi * day.month / 12)
    for c in skyfuse.CAMS:
        x[f"cam_{c}"] = float(camera == c)
    return x


def fill(client, camera, recent=None, refill=False, model=None):
    """Write the combined 1h read onto each 1h shot that doesn't have it yet (refill: redo them)."""
    if camera not in CAMS:
        return 0
    model = model or skyfuse.load(MODEL_FILE)
    if not model:
        return 0
    writes = []
    for day, day_points in store.by_day(store.captures(client, camera, recent=recent)).items():
        p = next((q for q in day_points if q.get("label", "").startswith(LABEL)), None)
        if not p or (p.get("sky1h_bucket") and not refill):
            continue
        if p.get("goes_fan") is None and p.get("obs_sky") is None:
            continue  # neither satellite nor airport data yet: try again next pass
        try:
            texture = skyfeat.features(store.image_bytes(p), p.get("horizon"))
        except (requests.RequestException, OSError, ValueError) as e:
            log.warning("%s: no texture for %s: %s", camera, p.get("url"), e)
            texture = {}
        bucket, typ, probs = skyfuse.classify(model, features(p, texture, camera, day))
        writes.append(store.field_point(p, {"sky1h_type": typ, "sky1h_bucket": bucket,
                                            "sky1h_probs": json.dumps({b: round(v, 3) for b, v in probs.items()})}))
    if writes:
        client.write_points(writes)
    log.info("%s: combined 1h sky read on %d shots", camera, len(writes))
    return len(writes)
