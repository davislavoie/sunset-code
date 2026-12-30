"""Hourly weather for each capture, from Open-Meteo (free, no key), merged onto the
capture's point under the field names helpers.influxdb_push had commented out.

One request per camera covers its whole history: the historical-forecast API keeps
the forecasts as they were issued, up to today, so training data matches what a
live prediction would see. Each capture gets the hour nearest its own UTC time.
"""

import logging
import os
from datetime import timedelta
from pathlib import Path

import requests

from . import store

log = logging.getLogger(__name__)

URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
FIELDS = ["temperature_2m", "relative_humidity_2m", "dew_point_2m", "precipitation_probability",
          "precipitation", "rain", "showers", "snowfall", "cloud_cover_low", "cloud_cover_mid",
          "cloud_cover_high", "cloud_cover", "visibility", "wind_speed_10m", "wind_gusts_10m", "wind_direction_10m"]
# Stored as cloud_cover_total, the name the commented-out pipeline code used.
STORED = {"cloud_cover": "cloud_cover_total"}


def parse_env(path):
    """A .env file as a dict (blank lines and # comments skipped). The dashboard uses it too."""
    pairs = (line.split("=", 1) for line in Path(path).read_text().splitlines()
             if "=" in line and not line.lstrip().startswith("#"))
    return {key.strip(): value.strip() for key, value in pairs}


def camera_config(camera):
    """config/<camera>.env (the files the dashboard's Config page manages) as a dict."""
    return parse_env(Path(os.environ.get("CONFIG_DIR", "config")) / f"{camera}.env")


def camera_location(camera):
    values = camera_config(camera)
    return float(values["LAT"]), float(values["LON"])


def hourly(lat, lon, start, end):
    """{unix hour: {field: value}} for start..end (dates, inclusive), in UTC."""
    resp = requests.get(URL, timeout=120, params={
        "latitude": lat, "longitude": lon, "hourly": ",".join(FIELDS),
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "timezone": "GMT", "timeformat": "unixtime",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
    })
    resp.raise_for_status()
    data = resp.json()["hourly"]
    return {t: {STORED.get(f, f): data[f][i] for f in FIELDS} for i, t in enumerate(data["time"])}


def weather_for(point, hours):
    """The fields for the hour nearest the capture, minus missing values (InfluxDB can't store null)."""
    hour = round(store.epoch_seconds(point) / 3600) * 3600
    return {k: float(v) for k, v in hours.get(hour, {}).items() if v is not None}


def fill(client, camera, since=None, before=None, refill=False, recent=None):
    """Add weather overhead and toward the sunset to captures missing either.
    recent: only look at captures this new (InfluxQL duration, e.g. "3d"): the watch loop's setting."""
    return (fill_overhead(client, camera, since, before, refill, recent) + fill_path(client, camera, since, before, refill, recent=recent)
            + fill_path(client, camera, since, before, refill, icon=True, recent=recent))


# ICON (DWD) predicts the sunset better from the path cloud than best_match, which is HRRR over
# Vermont (analysis/models.md): stored alongside as path{km}_icon_cloud_cover_{low,mid,high}.
ICON = "icon_seamless"


def icon_path_hourly(latitude, longitude, bearing, start_date, end_date):
    """Like the pipeline's path_hourly (same points), from the ICON model."""
    from sunset_code.helpers.open_metro_weater_api import PATH_LAYERS, path_points

    points = path_points(latitude, longitude, bearing)
    resp = requests.get(URL, timeout=120, params={
        "latitude": ",".join(f"{lat:.4f}" for _, lat, _ in points),
        "longitude": ",".join(f"{lon:.4f}" for _, _, lon in points),
        "hourly": ",".join(PATH_LAYERS), "models": ICON, "start_date": start_date, "end_date": end_date,
        "timezone": "GMT", "timeformat": "unixtime",
    })
    resp.raise_for_status()
    found = resp.json()
    hours = {}
    for (km, _, _), location in zip(points, found if isinstance(found, list) else [found]):
        h = location["hourly"]
        for i, t in enumerate(h["time"]):
            for layer in PATH_LAYERS:
                if h[layer][i] is not None:
                    hours.setdefault(t, {})[f"path{km}_icon_{layer}"] = float(h[layer][i])
    return hours


def fill_path(client, camera, since=None, before=None, refill=False, icon=False, recent=None):
    """Clouds along the sunset (sunrise) direction, with the pipeline's own functions so history
    matches what captures get live (icon=True: the same points from the ICON model). One request
    per run of days sharing a sun bearing, covering just those days: Open-Meteo counts a long date
    range as many calls. If it rate-limits us, what's fetched so far is saved and a re-run picks up the rest."""
    from sunset_code.helpers.open_metro_weater_api import path_hourly, sun_bearing

    fetch, key = (icon_path_hourly, "path80_icon_cloud_cover_low") if icon else (path_hourly, "path80_cloud_cover_low")
    todo = [p for p in store.captures(client, camera, recent=recent, since=since, before=before)
            if refill or p.get(key) is None]
    if not todo:
        return 0
    config = camera_config(camera)
    lat, lon, mode = float(config["LAT"]), float(config["LON"]), config.get("MODE", "sunset")
    runs = []  # [bearing, [days]]: consecutive days (in date order) with the same bearing
    for day in sorted({store.local_date(p) for p in todo}):
        bearing = sun_bearing(day, lat, lon, mode)
        if runs and runs[-1][0] == bearing:
            runs[-1][1].append(day)
        else:
            runs.append([bearing, [day]])
    done = 0
    for bearing, days in runs:
        try:
            hours = fetch(lat, lon, bearing, str(days[0] - timedelta(days=1)), str(days[-1] + timedelta(days=1)))
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 429:
                log.warning("%s: Open-Meteo rate limit reached after %d captures; re-run later to fill the rest",
                            camera, done)
                break
            raise
        writes = [store.field_point(p, f) for p in todo if store.local_date(p) in set(days)
                  and (f := hours.get(round(store.epoch_seconds(p) / 3600) * 3600))]
        if writes:
            client.write_points(writes, batch_size=1000)
            done += len(writes)
    log.info("%s: %sclouds toward the %s added to %d of %d captures (%d requests)", camera, "ICON " if icon else "",
             mode, done, len(todo), len(runs))
    return done


def fill_overhead(client, camera, since=None, before=None, refill=False, recent=None):
    """Add weather to the camera's captures that don't have it yet. Returns how many got it."""
    todo = [p for p in store.captures(client, camera, recent=recent, since=since, before=before)
            if refill or p.get("cloud_cover_total") is None]
    if not todo:
        return 0
    days = [store.local_date(p) for p in todo]
    # A day either side: an evening's UTC hours fall on the next UTC date.
    hours = hourly(*camera_location(camera), min(days) - timedelta(days=1), max(days) + timedelta(days=1))
    writes = [store.field_point(p, f) for p in todo if (f := weather_for(p, hours))]
    if writes:
        client.write_points(writes, batch_size=1000)
    log.info("%s: weather added to %d of %d captures", camera, len(writes), len(todo))
    return len(writes)
