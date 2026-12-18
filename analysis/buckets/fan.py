"""Three cloud lines toward the sun: the sun's bearing, and 35 deg either side.

Fetches ICON (icon_seamless) hourly low/mid/high/total cloud from Open-Meteo's historical-forecast API on a
fixed fan of points around each camera (every 10 deg, 15/40/80/160 km out), then for each camera-day
interpolates to the three lines at the sun's bearing and +-35 deg, read 1 h before sunset (sunrise).

    python analysis/buckets/fan.py        # writes analysis_export/buckets/fan.csv
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import data  # noqa: E402

KM = [15, 40, 80, 160]
SPREAD = 35
VARS = ["cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high"]
LAYERS = {"cloud_cover": "tot", "cloud_cover_low": "low", "cloud_cover_mid": "mid", "cloud_cover_high": "high"}
# Centre point and fan bearings (sunset az in Vermont runs ~237-303, sunrise ~57-123, plus +-35 and margin).
CENTERS = {
    "btv_sunset": ("btv_echo_cam", range(190, 351, 10)),
    "bolton_sunset": ("bolton_summit_cam", range(190, 351, 10)),
    "btv_sunrise": ("btv_echo_cam", range(10, 171, 10)),
}
CAM_CENTER = {"btv_echo_cam": "btv_sunset", "wcax_tower_sunset": "btv_sunset",
              "bolton_summit_cam": "bolton_sunset", "wcax_tower_sunrise": "btv_sunrise"}
CACHE = data.EXPORT / "openmeteo"
# The historical-forecast API holds the full history; the plain forecast API only the last ~3 months
# (FAN_SINCE=2026-09-16 FAN_API=https://api.open-meteo.com/v1/forecast when the former is rate-limiting).
API = os.environ.get("FAN_API", "https://historical-forecast-api.open-meteo.com/v1/forecast")
SINCE = os.environ.get("FAN_SINCE")


def get(params, path):
    if path.exists():
        return json.loads(path.read_text())
    for _ in range(30):
        r = requests.get(API, params=params, timeout=300)
        if r.status_code == 429:
            print("  429, waiting 60 s", flush=True)
            time.sleep(60)
            continue
        r.raise_for_status()
        path.write_text(r.text)
        return r.json()
    raise RuntimeError("rate limited")


def grid(center, start, end):
    """{(bearing, km): hourly DataFrame}; bearing None = overhead."""
    cam, bearings = CENTERS[center]
    lat0, lon0, _ = data.LOCATION[cam]
    pts = [(None, 0, lat0, lon0)] + [(b, km, *data.destination(lat0, lon0, b, km)) for b in bearings for km in KM]
    CACHE.mkdir(parents=True, exist_ok=True)
    out = {}
    for i in range(0, len(pts), 12):
        chunk = pts[i:i + 12]
        res = get({"latitude": ",".join(f"{p[2]:.4f}" for p in chunk),
                   "longitude": ",".join(f"{p[3]:.4f}" for p in chunk),
                   "hourly": ",".join(VARS), "models": "icon_seamless", "start_date": str(start),
                   "end_date": str(end), "timezone": "GMT", "timeformat": "unixtime"},
                  CACHE / f"fan_{center}_{start}_{end}_{i:03d}.json")
        res = res if isinstance(res, list) else [res]
        for (b, km, _, _), loc in zip(chunk, res):
            h = pd.DataFrame(loc["hourly"])
            out[(b, km)] = h.set_index(pd.to_datetime(h.pop("time"), unit="s", utc=True))
        print(f"  {center}: {min(i + 12, len(pts))}/{len(pts)} points", flush=True)
    return out


def at_bearing(g, bearings, bearing, km, t):
    """Linear interpolation between the two fan bearings either side, nearest hour."""
    lo = max(b for b in bearings if b <= bearing)
    hi = min(b for b in bearings if b >= bearing)
    w = 0 if hi == lo else (bearing - lo) / (hi - lo)

    def read(b):
        f = g[(b, km)]
        return f.iloc[f.index.get_indexer([t], method="nearest")[0]]
    return (1 - w) * read(lo) + w * read(hi)


def features(days, lead_h=1.0):
    start, end = min(days.day), max(days.day)
    grids = {c: grid(c, start, end) for c in CENTERS}
    rows = []
    for cam, day in days[["camera", "day"]].itertuples(index=False):
        center = CAM_CENTER[cam]
        g, bearings = grids[center], list(CENTERS[center][1])
        when, az = data.sun_time_and_bearing(day, cam)
        t = pd.Timestamp(when) - pd.Timedelta(hours=lead_h)
        over = g[(None, 0)]
        over = over.iloc[over.index.get_indexer([t], method="nearest")[0]]
        row = {"camera": cam, "day": day, "sun_az": az, **{f"over_{LAYERS[v]}": over[v] for v in VARS}}
        # For sunset the left of the sun line (looking out) is south; name lines by side: S/C/N.
        for line, off in (("C", 0), ("L", -SPREAD), ("R", SPREAD)):
            for km in KM:
                p = at_bearing(g, bearings, az + off, km, t)
                for v in VARS:
                    row[f"{line}{km}_{LAYERS[v]}"] = p[v]
        rows.append(row)
    f = pd.DataFrame(rows)
    return add_summaries(f)


def add_summaries(f):
    for lay in ("low", "mid", "high", "tot"):
        for line in "CLR":
            f[f"{line}_{lay}"] = f[[f"{line}{km}_{lay}" for km in KM]].mean(axis=1)
            f[f"{line}far_{lay}"] = f[[f"{line}{km}_{lay}" for km in (80, 160)]].mean(axis=1)
            f[f"{line}near_{lay}"] = f[[f"{line}{km}_{lay}" for km in (15, 40)]].mean(axis=1)
        f[f"fan_{lay}"] = f[[f"{line}_{lay}" for line in "CLR"]].mean(axis=1)
        f[f"sides_minus_C_{lay}"] = (f[f"L_{lay}"] + f[f"R_{lay}"]) / 2 - f[f"C_{lay}"]
        f[f"fan_spread_{lay}"] = f[[f"{line}_{lay}" for line in "CLR"]].std(axis=1)
    for line in "CLR":
        cols = [(f"{line}{km}_low", f"{line}{km}_mid") for km in KM]
        f[f"{line}_clear"] = np.mean([(f[a] < 20) & (f[b] < 30) for a, b in cols], axis=0)
    f["fan_clear"] = f[["C_clear", "L_clear", "R_clear"]].mean(axis=1)
    f["C_clear_far"] = ((f["C80_low"] < 20) & (f["C160_low"] < 20)).astype(float)
    # "Canvas": high/mid cloud overhead or near while the far path is open for light to get under.
    f["canvas"] = np.clip((f[["over_high", "over_mid", "Cnear_high", "Cnear_mid"]].max(axis=1)) / 100, 0, 1) * \
        (1 - np.clip(f[["Cfar_low", "Cfar_mid"]].max(axis=1) / 100, 0, 1))
    return f


if __name__ == "__main__":
    d = data.days()
    if SINCE:
        d = d[pd.to_datetime(d.day) >= SINCE]
    f = features(d)
    out = data.EXPORT / "buckets" / "fan.csv"
    f.to_csv(out, index=False)
    print(len(f), "rows ->", out)
