"""Cloud along three lines toward the sun: the sun's bearing and 35 degrees either side (analysis/buckets/README.md).

ICON (icon_seamless) low / mid / high / total cloud at 15, 40, 80 and 160 km along each line, summed up into a few
fields on every capture of the day (the hour nearest each capture):

  fan_clear              share of the 12 points with low < 20% and mid < 30% (all three lines)
  fan_c_clear            the same on the sun line alone
  fan_spread_tot/_low    how much the three lines disagree (std of the line means): a "broken sky" sign
  fan_low/_mid/_high     mean cloud over the whole fan
  fan_c_far_low          low cloud 80-160 km out on the sun line
  fan_sides_minus_c_tot  sides cloudier (+) or clearer (-) than the sun line

The 106 raw readings overfit; these summaries carried the gain (+0.02 rho at the 1h shot on 326 days).
"""

import logging
import math
import statistics
import time
from datetime import date, timedelta

import requests

from . import store, weather

log = logging.getLogger(__name__)

KM = (15, 40, 80, 160)
SPREAD = 35
LINES = {"c": 0, "l": -SPREAD, "r": SPREAD}
VARS = {"cloud_cover_low": "low", "cloud_cover_mid": "mid", "cloud_cover_high": "high", "cloud_cover": "tot"}
# The historical-forecast API holds every day; when it rate-limits, the plain forecast API still has the last ~3 months.
URLS = ("https://historical-forecast-api.open-meteo.com/v1/forecast", "https://api.open-meteo.com/v1/forecast")
FORECAST_API_DAYS = 85
KEY = "fan_clear"


def destination(lat, lon, bearing, km):
    d, b = km / 6371.0, math.radians(bearing)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), math.degrees(l2)


def points(lat, lon, bearing):
    """[(line, km, lat, lon)] for the three lines."""
    return [(line, km, *destination(lat, lon, bearing + off, km)) for line, off in LINES.items() for km in KM]


def summaries(r):
    """r: {"c15_low": .., "l160_tot": .., ...} (percent) -> the stored fan_* fields, or {} if anything is missing."""
    try:
        line = {(ln, lay): sum(r[f"{ln}{km}_{lay}"] for km in KM) / len(KM) for ln in LINES for lay in VARS.values()}
        clear = {ln: sum(r[f"{ln}{km}_low"] < 20 and r[f"{ln}{km}_mid"] < 30 for km in KM) / len(KM) for ln in LINES}
    except (KeyError, TypeError):
        return {}
    fan = lambda lay: sum(line[(ln, lay)] for ln in LINES) / len(LINES)
    spread = lambda lay: statistics.stdev(line[(ln, lay)] for ln in LINES)
    return {"fan_clear": sum(clear.values()) / len(LINES), "fan_c_clear": clear["c"],
            "fan_spread_tot": spread("tot"), "fan_spread_low": spread("low"),
            "fan_low": fan("low"), "fan_mid": fan("mid"), "fan_high": fan("high"),
            "fan_c_far_low": (r["c80_low"] + r["c160_low"]) / 2,
            "fan_sides_minus_c_tot": (line[("l", "tot")] + line[("r", "tot")]) / 2 - line[("c", "tot")]}


def hourly(lat, lon, bearing, start, end):
    """{unix hour: {"c15_low": .., ...}} from ICON, trying each API in turn."""
    pts = points(lat, lon, bearing)
    params = {"latitude": ",".join(f"{p[2]:.4f}" for p in pts), "longitude": ",".join(f"{p[3]:.4f}" for p in pts),
              "hourly": ",".join(VARS), "models": "icon_seamless", "start_date": str(start), "end_date": str(end),
              "timezone": "GMT", "timeformat": "unixtime"}
    urls = URLS if (date.today() - start).days <= FORECAST_API_DAYS else URLS[:1]
    for i, url in enumerate(urls):
        try:
            resp = requests.get(url, params=params, timeout=120)
            resp.raise_for_status()
            break
        except requests.RequestException:
            if i == len(urls) - 1:
                raise
    found = resp.json()
    hours = {}
    for (ln, km, _, _), loc in zip(pts, found if isinstance(found, list) else [found]):
        h = loc["hourly"]
        for i, t in enumerate(h["time"]):
            for var, lay in VARS.items():
                if h[var][i] is not None:
                    hours.setdefault(t, {})[f"{ln}{km}_{lay}"] = float(h[var][i])
    return hours


def fill(client, camera, since=None, before=None, recent=None, pause=0):
    """Add the fan fields to the camera's captures that don't have them yet: one request per day."""
    from sunset_code.helpers.open_metro_weater_api import sun_bearing

    todo = [p for p in store.captures(client, camera, recent=recent, since=since, before=before) if p.get(KEY) is None]
    if not todo:
        return 0
    config = weather.camera_config(camera)
    lat, lon, mode = float(config["LAT"]), float(config["LON"]), config.get("MODE", "sunset")
    done = 0
    for day, day_points in sorted(store.by_day(todo).items()):
        try:
            # An evening's UTC hours run into the next UTC date.
            for attempt in range(6 if pause else 1):
                try:
                    hours = hourly(lat, lon, sun_bearing(day, lat, lon, mode), day, day + timedelta(days=1))
                    break
                except requests.HTTPError as e:
                    # Paced backfill: Open-Meteo's per-minute/hour limit; wait it out instead of stopping.
                    if not pause or e.response is None or e.response.status_code != 429 or attempt == 5:
                        raise
                    log.info("%s: Open-Meteo limit at %s, waiting 10 min", camera, day)
                    time.sleep(600)
            time.sleep(pause)
        except requests.RequestException as e:
            log.warning("%s: fan clouds for %s failed (%s); added to %d captures so far, re-run for the rest",
                        camera, day, e, done)
            break
        writes = [store.field_point(p, f) for p in day_points
                  if (f := summaries(hours.get(round(store.epoch_seconds(p) / 3600) * 3600, {})))]
        if writes:
            client.write_points(writes, batch_size=1000)
            done += len(writes)
    log.info("%s: fan clouds added to %d of %d captures", camera, done, len(todo))
    return done
