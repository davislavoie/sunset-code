"""Analysis only (not part of the pipeline): GOES cloud fraction by angle sector x distance band around the
sun's bearing, at each day's at-sunset/sunrise capture, next to that day's best score and today's zone fields.
Run inside ai-analysis: python analysis/cloud_angles.py <camera> analysis/cloud_angles_<camera>.csv
Then (needs scikit-learn, not in the containers): python analysis/cloud_angles_trees.py
"""
import csv
import math
import sys
from collections import defaultdict

import numpy as np
import requests

from ai_analysis import goes, store
from ai_analysis.__main__ import influx
from ai_analysis.weather import camera_config
from sunset_code.helpers.open_metro_weater_api import sun_bearing

SECTORS = {"C": (-7.5, 7.5), "L15": (-22.5, -7.5), "R15": (7.5, 22.5), "L30": (-37.5, -22.5), "R30": (22.5, 37.5)}
BANDS = {"near": (5, 40), "mid": (40, 120), "far": (120, 300)}
KEEP = ["goes_over", "goes_near", "goes_far", "goes_fan", "goes_high_far", "goes_low_far", "goes_mid_far",
        "goes_cod_far", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high", "cloud_cover_total"]


def sectors(bcm, lat, lon, lat0, lon0, azimuth):
    dy = (lat - lat0) * 111.2
    dx = (lon - lon0) * 111.2 * math.cos(math.radians(lat0))
    dist = np.hypot(dx, dy)
    off = (np.degrees(np.arctan2(dx, dy)) - azimuth + 180) % 360 - 180  # signed: - left of the sun, + right
    out = {}
    for s, (a, b) in SECTORS.items():
        for band, (n, f) in BANDS.items():
            m = (off >= a) & (off < b) & (dist >= n) & (dist < f)
            v = bcm[m]
            out[f"{s}_{band}"] = round(float(np.nanmean(v)), 3) if np.isfinite(v).any() else ""
    return out


camera, path = sys.argv[1], sys.argv[2]
client = influx()
config = camera_config(camera)
lat0, lon0, mode = float(config["LAT"]), float(config["LON"]), config.get("MODE", "sunset")
days = defaultdict(list)
for p in store.captures(client, camera):
    days[store.local_date(p)].append(p)

session = requests.Session()
cols = ["camera", "date", "best", "event_time"] + [f"{s}_{b}" for s in SECTORS for b in BANDS] + KEEP
with open(path, "w", newline="") as fh:
    w = csv.DictWriter(fh, cols)
    w.writeheader()
    for i, (day, caps) in enumerate(sorted(days.items()), 1):
        event = next((p for p in caps if p.get("label", "").startswith("07_")), None)
        scores = [p.get("score") or 0 for p in caps if not store.exclusion(p)]
        if event is None or not scores:
            continue
        row = {"camera": camera, "date": str(day), "best": round(max(scores), 2), "event_time": event["time"]}
        row.update({k: event.get(k, "") if event.get(k) is not None else "" for k in KEEP})
        try:
            url = goes.scan_url(store.parse_time(event), session)
            if url is None:
                continue
            row.update(sectors(*goes.cloud_window(url, lat0, lon0, session), lat0, lon0, sun_bearing(day, lat0, lon0, mode)))
        except Exception as e:
            print(f"{camera} {day}: skipped ({e})", flush=True)
            continue
        w.writerow(row)
        fh.flush()
        if i % 25 == 0:
            print(f"{camera}: {i} / {len(days)} days", flush=True)
print(f"{camera}: done", flush=True)
