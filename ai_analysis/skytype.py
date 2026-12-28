"""Sky type ("bucket") of a shot, read by the local vision model with analysis/buckets/TAGGING.md's categories.

Two uses:
  * the 1h-before shot: what the sky looks like now, an input to the bucket forecast (predict.py / buckets.py);
    on the tagged history it lifted the bucket hit rate at 1h from 58% to 67%.
  * the evening's best shot, once the sunset window is over: which bucket the sunset turned out to be, so the
    dashboard can rank it against its own kind (a 55 is normal for a clear evening, a dud for a canvas one).

Fields on the shot: sky_type (one of TYPES), sky_bucket (BUCKET of it), sky_type_cover (0-100),
sky_type_gap (horizon toward the sun clear/bright), sky_type_model.
`python -m ai_analysis skytype --import analysis/buckets/sky_tags.csv` writes the hand-checked tags of the
history (model "claude-tags") onto each day's best shot.
"""

import base64
import csv
import io
import json
import logging

import requests
from PIL import Image

from . import predict, sky, store, weather

log = logging.getLogger(__name__)

TYPES = ["bluebird", "cirrus", "mid_broken", "cumulus", "towering", "breakup", "overcast", "haze", "precip", "unusable"]
BUCKET = {"bluebird": "clear", "cirrus": "canvas", "mid_broken": "canvas", "cumulus": "puffy", "towering": "puffy",
          "breakup": "breakup", "overcast": "grey", "precip": "grey", "haze": "haze", "unusable": "unusable"}
BUCKETS = ["clear", "canvas", "puffy", "breakup", "grey", "haze"]
FORECAST_LABEL = "02_1h_pre"
TAGS_MODEL = "claude-tags"
WIDTH = 448

PROMPT = """This webcam photo looks toward the {event}{when}. Look at the sky only (ignore trees, buildings, poles,
dirt or drops on the lens). Pick the one sky type that fits best:
bluebird = clear or nearly clear sky, colour only as a smooth glow along the horizon;
cirrus = thin wispy high cloud: streaks, hooks, veils, a thin milky sheet with sun or blue showing through;
mid_broken = patchy mid-level cloud: rows, ripples, puffy patches or a broken deck with holes;
cumulus = separate low puffy fair-weather clouds with flat bases, mostly clear between;
towering = tall storm clouds, cumulonimbus, anvils;
breakup = a thick or dark deck over most of the sky but a clear or bright gap near the horizon;
overcast = flat featureless grey over nearly all the sky, no gap at the horizon;
haze = the air itself is milky, smoky or foggy, sun dim or hidden, no clear cloud shapes;
precip = rain, snow or virga visible, or water on the lens;
unusable = black, frozen, or the sky isn't in view.
A smudged lens or glare is not haze. A textured deck with gaps or lit edges is not overcast.
Answer in JSON: sky_type, cloud_cover (0-100), horizon_gap (true if the sky just above the horizon toward the sun is
clear or bright, so the sun can shine through)."""
SCHEMA = {"type": "object",
          "properties": {"sky_type": {"type": "string", "enum": TYPES}, "cloud_cover": {"type": "number"},
                         "horizon_gap": {"type": "boolean"}},
          "required": ["sky_type", "cloud_cover", "horizon_gap"]}


def ask(image_bytes, when, ollama_url, event="sunset"):
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img = img.resize((WIDTH, round(img.height * WIDTH / img.width)))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    body = {"model": sky.MODEL, "stream": False, "think": False, "format": SCHEMA,
            "options": {"temperature": 0, "num_predict": 120},
            "messages": [{"role": "user", "content": PROMPT.format(event=event, when=when),
                          "images": [base64.b64encode(buf.getvalue()).decode()]},
                         {"role": "assistant", "content": "<think>\n\n</think>\n\n"}]}
    resp = requests.post(f"{ollama_url.rstrip('/')}/api/chat", json=body, timeout=900)
    resp.raise_for_status()
    return json.loads(resp.json()["message"]["content"])


def fields(sky_type, cover, gap, model):
    sky_type = sky_type if sky_type in TYPES else "unusable"
    return {"sky_type": sky_type, "sky_bucket": BUCKET[sky_type], "sky_type_cover": max(0.0, min(100.0, float(cover))),
            "sky_type_gap": bool(gap), "sky_type_model": model}


LIT_WINDOW = tuple(w for w in predict.WINDOW if not w.startswith("10_30m_post"))


def lit(point):
    """In the sunset window and at most 15 min after (a minute best frame from 16-30m post is near dark too)."""
    label = point.get("label", "")
    if label.startswith("13_") and label.split("_")[2] == "post":
        return int(label.split("_")[1].rstrip("m")) <= 15
    return label.startswith(LIT_WINDOW)


def best_window_shot(day_points):
    """The day's best sunset-window shot (as the forecast scores it), once the window is over; else None."""
    if not any(p.get("label", "").startswith("10_30m_post") for p in day_points):
        return None
    # Not the 30-min-after frame: on dull evenings it wins with a near-zero score, and in the near dark the
    # vision model calls the sky "bluebird" (most grey days of Dec 2026 were read that way).
    shots = [p for p in day_points if lit(p) and not store.exclusion(p)]
    return max(shots, key=lambda p: p.get("score") or 0, default=None)


def todo(points, event="sunset"):
    """[(point, when)] still to read: each day's 1h shot (sunset cameras: before sunrise it's dark) and its best
    window shot."""
    out = []
    for day, day_points in store.by_day(points).items():
        one_h = next((p for p in day_points if p.get("label", "").startswith(FORECAST_LABEL)), None)
        if event == "sunset" and one_h and not one_h.get("sky_type_model"):
            out.append((one_h, ", about 1 hour before sunset"))
        best = best_window_shot(day_points)
        if best and not best.get("sky_type_model"):
            out.append((best, f" around {event}"))
    return sorted(out, key=lambda x: x[0]["time"], reverse=True)


def fill(client, camera, ollama_url, recent=None, limit=None):
    done = 0
    event = weather.camera_config(camera).get("MODE", "sunset")
    jobs = todo(store.captures(client, camera, recent=recent), event)[:limit]
    for p, when in jobs:
        try:
            a = ask(store.image_bytes(p), when, ollama_url, event)
            client.write_points([store.field_point(p, fields(a["sky_type"], a["cloud_cover"], a["horizon_gap"], sky.MODEL))])
            done += 1
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404 and not e.request.url.endswith("/api/chat"):
                client.write_points([store.field_point(p, {"sky_type_model": "missing"})])  # photo gone: don't retry
            else:
                log.warning("%s: sky type failed for %s: %s", camera, p.get("url"), e)
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            log.warning("%s: sky type failed for %s: %s", camera, p.get("url"), e)
    if jobs:
        log.info("%s: sky type read on %d of %d shots (%s)", camera, done, len(jobs), sky.MODEL)
    return done


def import_tags(client, camera, path):
    """Write analysis/buckets/sky_tags.csv's sunset type onto each tagged day's best window shot."""
    tags = {row["day"]: row for row in csv.DictReader(open(path)) if row["camera"] == camera}
    writes = []
    for day, day_points in store.by_day(store.captures(client, camera)).items():
        row, best = tags.get(str(day)), best_window_shot(day_points)
        if row and best and best.get("sky_type_model") in (None, TAGS_MODEL):
            writes.append(store.field_point(best, fields(row["type_c"], row["cover_c"], True, TAGS_MODEL)))
    if writes:
        client.write_points(writes, batch_size=500)
    log.info("%s: sky type imported onto %d days' best shots", camera, len(writes))
    return len(writes)
