"""Tonight's (or tomorrow morning's) sky toward the sun, from the live ICON forecast, for the dashboard's Tonight card.

No score is predicted here: the forecast models (predict.py, buckets.py) need a photo from the camera, and the
first one is taken 2 hours before. This only says whether the line toward the sun looks clear, using the same
rule as fan.py (a point is clear with low cloud < 20% and mid cloud < 30%), plus the mean cloud per layer.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from astral import Observer
from astral.sun import azimuth, sun

from . import fan

URL = "https://api.open-meteo.com/v1/forecast"  # the live forecast API (fan.py tries the historical one first)
GRACE = timedelta(minutes=30)  # keep showing tonight until half an hour after sunset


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
    resp = requests.get(URL, timeout=30, params={
        "latitude": ",".join(f"{p[2]:.4f}" for p in pts), "longitude": ",".join(f"{p[3]:.4f}" for p in pts),
        "hourly": ",".join(fan.VARS), "models": "icon_seamless", "timezone": "GMT", "timeformat": "unixtime",
        "start_date": str(t.astimezone(ZoneInfo("UTC")).date()), "end_date": str(t.astimezone(ZoneInfo("UTC")).date()),
    })
    resp.raise_for_status()
    found = resp.json()
    hour = round(t.timestamp() / 3600) * 3600
    r = {}
    for (ln, km, _, _), loc in zip(pts, found if isinstance(found, list) else [found]):
        h = loc["hourly"]
        if hour in h["time"]:
            i = h["time"].index(hour)
            r.update({f"{ln}{km}_{lay}": float(h[var][i]) for var, lay in fan.VARS.items() if h[var][i] is not None})
    s = fan.summaries(r)
    if not s:
        return {"when": label, "time": t.strftime("%-I:%M %p"), "event": mode, "verdict": None}
    return {"when": label, "time": t.strftime("%-I:%M %p"), "event": mode, "verdict": verdict(s["fan_c_clear"]),
            "clear": round(s["fan_c_clear"], 2), "low": round(s["fan_low"]), "mid": round(s["fan_mid"]),
            "high": round(s["fan_high"])}
