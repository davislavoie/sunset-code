"""Tonight's (or tomorrow morning's) sky toward the sun, from the live ICON forecast, for the dashboard's Tonight card.

The photo-based forecasts (predict.py, buckets.py) need the camera's 2-hours-before shot. Before that, this says
whether the line toward the sun looks clear (the same rule as fan.py: low cloud < 20% and mid cloud < 30%), gives
the mean cloud per layer and, for sunsets, a weather-only call: poor / maybe / good chance (MIDDAY below).
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from astral import Observer
from astral.sun import azimuth, sun

from . import fan

URL = "https://api.open-meteo.com/v1/forecast"  # the live forecast API (fan.py tries the historical one first)
GRACE = timedelta(minutes=30)  # keep showing tonight until half an hour after sunset

# Weather-only sunset call: a straight line from the fan summaries and humidity to the day's best-score
# percentile (0-100). Fitted on 722 sunset-camera days (btv, bolton, wcax) by ridge regression on the fan_* and
# relative_humidity_2m stored on the capture nearest sunset; leave-one-month-out rho 0.60 / AUC 0.74 for a
# top-25% day, level with the live 2h forecast on the same days. Cuts at the 35th and 75th percentile of its
# predictions: "good" lands in the top quarter 46% of the time and in the bottom third 2%; "poor" lands in the
# bottom third 68%. Sunsets only (no sunrise days in the fit). analysis_export/MIDDAY_FORECAST_2026-12-26.md.
MIDDAY = {"intercept": 77.1447, "coefs": {"fan_clear": 1.12754, "fan_low": -0.29508, "fan_mid": -0.24079,
                                          "fan_high": -0.02211, "fan_spread_tot": 0.02302, "rh": -0.07009},
          "poor_below": 45.7, "good_from": 66.8}


def midday_call(x):
    """x: fan summaries plus "rh" -> (predicted percentile 0-100, "poor" / "maybe" / "good")."""
    pct = max(0.0, min(100.0, MIDDAY["intercept"] + sum(w * x[k] for k, w in MIDDAY["coefs"].items())))
    return pct, "good" if pct >= MIDDAY["good_from"] else "poor" if pct < MIDDAY["poor_below"] else "maybe"


def verdict(clear):
    """clear: share (0-1) of the sun-line points that are clear -> a plain-words call."""
    if clear >= 0.75:
        return "Clear toward the sun"
    if clear >= 0.25:
        return "Some gaps toward the sun"
    return "Clouded over toward the sun"


def next_event(lat, lon, tz, mode="sunset", now=None):
    """(when label, local datetime) of the next sunset/sunrise, counting one that ended under GRACE ago."""
    now = now or datetime.now(tz)
    observer = Observer(latitude=lat, longitude=lon)
    for days, label in ((0, "Tonight" if mode == "sunset" else "This morning"),
                        (1, "Tomorrow" if mode == "sunset" else "Tomorrow morning")):
        t = sun(observer, date=now.date() + timedelta(days=days), tzinfo=tz)[mode]
        if t + GRACE > now:
            return label, t
    return label, t


def forecast(config, now=None):
    """config: a camera's .env values (LAT, LON, TIMEZONE, MODE) -> the Tonight card's fields."""
    lat, lon = float(config["LAT"]), float(config["LON"])
    mode = config.get("MODE", "sunset")
    tz = ZoneInfo(config.get("TIMEZONE") or "UTC")
    label, t = next_event(lat, lon, tz, mode, now)
    bearing = azimuth(Observer(latitude=lat, longitude=lon), t)
    pts = fan.points(lat, lon, bearing)
    locs = [(lat, lon)] + [(p[2], p[3]) for p in pts]  # the camera itself first, for the humidity
    resp = requests.get(URL, timeout=30, params={
        "latitude": ",".join(f"{a:.4f}" for a, _ in locs), "longitude": ",".join(f"{b:.4f}" for _, b in locs),
        "hourly": ",".join([*fan.VARS, "relative_humidity_2m"]), "models": "icon_seamless", "timezone": "GMT", "timeformat": "unixtime",
        "start_date": str(t.astimezone(ZoneInfo("UTC")).date()), "end_date": str(t.astimezone(ZoneInfo("UTC")).date()),
    })
    resp.raise_for_status()
    found = resp.json()
    found = found if isinstance(found, list) else [found]
    hour = round(t.timestamp() / 3600) * 3600
    here = found[0]["hourly"]
    rh = here["relative_humidity_2m"][here["time"].index(hour)] if hour in here["time"] else None
    r = {}
    for (ln, km, _, _), loc in zip(pts, found[1:]):
        h = loc["hourly"]
        if hour in h["time"]:
            i = h["time"].index(hour)
            r.update({f"{ln}{km}_{lay}": float(h[var][i]) for var, lay in fan.VARS.items() if h[var][i] is not None})
    s = fan.summaries(r)
    if not s:
        return {"when": label, "time": t.strftime("%-I:%M %p"), "event": mode, "verdict": None}
    out = {"when": label, "time": t.strftime("%-I:%M %p"), "event": mode, "verdict": verdict(s["fan_c_clear"]),
           "clear": round(s["fan_c_clear"], 2), "low": round(s["fan_low"]), "mid": round(s["fan_mid"]),
           "high": round(s["fan_high"])}
    if mode == "sunset" and rh is not None:
        pct, out["call"] = midday_call({**s, "rh": rh})
        out["call_pct"] = round(pct)
    return out
