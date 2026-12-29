"""A record of the Tonight card's weather-only call (tonight.py), made once a day around midday, and how the
calls have done.

The midday model was fitted on forecasts stored near sunset; this keeps what it really said hours ahead, with
the cloud inputs it used, so its track record is honest and later refits can train on genuine noon forecasts.
Measurement midday_call (tag camera), time = when it was fetched: call, call_pct, clear, low, mid, high,
event_time, verdict.

    python -m ai_analysis track     # midday calls and combined sunset types against how the days turned out
"""
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import predict, store, tonight, weather

log = logging.getLogger(__name__)

MEASUREMENT = "midday_call"
FROM_HOUR = 11              # local time the day's call is made from
MIN_LEAD = timedelta(hours=2)  # and only while sunset is at least this far off (else it isn't a midday call)


def due(client, camera, now):
    """Not yet logged today, and inside the midday window."""
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now.hour < FROM_HOUR:
        return False
    since = day_start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = client.query(f"SELECT count(call_pct) FROM {MEASUREMENT} WHERE camera = $camera AND time >= '{since}'",
                         bind_params={"camera": camera})
    return not list(found.get_points())


def fill(client, camera, now=None):
    """Log today's midday call for a sunset camera, once. Returns 1 if written."""
    config = weather.camera_config(camera)
    if not config or config.get("MODE", "sunset") != "sunset":
        return 0
    tz = ZoneInfo(config.get("TIMEZONE") or "UTC")
    now = now or datetime.now(tz)
    if not due(client, camera, now):
        return 0
    label, t = tonight.next_event(float(config["LAT"]), float(config["LON"]), tz, "sunset", now)
    if label != "Tonight" or t - now < MIN_LEAD:
        return 0
    f = tonight.forecast(config, now)
    if not f.get("call"):
        return 0
    client.write_points([{"measurement": MEASUREMENT, "tags": {"camera": camera}, "time": now.isoformat(),
                          "fields": {"call": f["call"], "call_pct": float(f["call_pct"]), "clear": float(f["clear"]),
                                     "low": float(f["low"]), "mid": float(f["mid"]), "high": float(f["high"]),
                                     "verdict": f["verdict"], "event_time": t.isoformat()}}])
    log.info("%s: midday call %s (%s)", camera, f["call"], f["call_pct"])
    return 1


def report(client, cameras):
    """Print each logged midday call next to the day's outcome percentile, and the combined sunset type next to
    any hand-checked tag the day got later."""
    for camera in cameras:
        calls = list(client.query(f"SELECT * FROM {MEASUREMENT} WHERE camera = $camera",
                                  bind_params={"camera": camera}).get_points())
        points = store.captures(client, camera)
        bests = predict.daily_bests(points, store.zooms(client, camera))
        days = sorted(bests)
        hits, rows = {"good": [], "maybe": [], "poor": []}, []
        for c in calls:
            day = store.local_date(c)
            if day not in bests:
                continue
            history = sorted(v for d, v in bests.items() if d < day)
            if len(history) < predict.MIN_DAYS:
                continue
            pct = 100 * predict.percentile(history, bests[day])
            hits[c["call"]].append(pct)
            rows.append(f"  {day} {c['call']:5s} ({c['call_pct']:.0f})  turned out {pct:.0f}th percentile")
        print(f"{camera}: {len(rows)} midday calls with an outcome")
        print("\n".join(rows[-14:]))
        for call, pcts in hits.items():
            if pcts:
                top = sum(p >= 75 for p in pcts) / len(pcts)
                bottom = sum(p < 35 for p in pcts) / len(pcts)
                print(f"    {call:5s}: {len(pcts)} days, top quarter {top:.0%}, bottom third {bottom:.0%}")
        fused = [p for p in points if p.get("sky_type_fused")]
        checked = [p for p in fused if p.get("sky_type_model") == "claude-tags"]
        same = sum(p["sky_bucket_fused"] == p["sky_bucket"] for p in checked)
        print(f"    combined sunset type: {len(fused)} days called"
              + (f", {same} of {len(checked)} match a later hand-checked tag" if checked else "") + (f" (last day {days[-1]})" if days else ""))
