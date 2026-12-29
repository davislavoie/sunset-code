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
OLLAMA_TIMEOUT = sky.OLLAMA_TIMEOUT
WIDTH = 448  # the 1h read (a forecast input: bucket_model.json was trained on reads at this size)
# The outcome read (the evening's best shot) is sent bigger: at 448 px thin lit streaks are a few pixels thick
# and the model called vivid cirrus evenings "bluebird" (e.g. btv 2026-12-22).
OUTCOME_WIDTH = 896
# Cross-check of an outcome "bluebird" against cloud data: GOES's observed cloudy share toward the sun
# (goes_fan), else the forecast's clear share of the fan (fan_clear). On the tagged history, 86% of breakup and
# 71% of canvas days have goes_fan >= 0.4, and 18% of clear days. Above the line the model is asked again with
# the cloud figure in the prompt; its second answer stands.
CLOUDY_GOES = 0.4
CLEAR_FAN = 0.1  # fan_clear at or below this when there is no GOES read
HINT = """
Satellite and weather data say about {share:.0%} of the sky toward the sun was cloudy around then. Thin, lit or
coloured streaks, bands and veils are cloud (cirrus or mid_broken), not bluebird. Only answer bluebird if you can
really see no cloud."""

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


def ask(image_bytes, when, ollama_url, event="sunset", width=WIDTH, hint=""):
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img = img.resize((width, round(img.height * width / img.width)))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    body = {"model": sky.MODEL, "stream": False, "think": False, "format": SCHEMA,
            "options": {"temperature": 0, "num_predict": 120},
            "messages": [{"role": "user", "content": PROMPT.format(event=event, when=when) + hint,
                          "images": [base64.b64encode(buf.getvalue()).decode()]},
                         {"role": "assistant", "content": "<think>\n\n</think>\n\n"}]}
    resp = requests.post(f"{ollama_url.rstrip('/')}/api/chat", json=body, timeout=OLLAMA_TIMEOUT)
    resp.raise_for_status()
    return json.loads(resp.json()["message"]["content"])


def cloudy_share(point):
    """Share of the sky toward the sun that the cloud data calls cloudy, if it says there's enough cloud that a
    "bluebird" read should be checked; else None."""
    goes, fan_clear = point.get("goes_fan"), point.get("fan_clear")
    if goes is not None:
        return goes if goes >= CLOUDY_GOES else None
    return 1 - fan_clear if fan_clear is not None and fan_clear <= CLEAR_FAN else None


def read_outcome(image_bytes, point, when, ollama_url, event):
    """The outcome read at OUTCOME_WIDTH, asked again with the cloud figure when it says bluebird against the
    cloud data. -> (answer, extra fields)"""
    a = ask(image_bytes, when, ollama_url, event, OUTCOME_WIDTH)
    extra = {"sky_type_width": OUTCOME_WIDTH}
    share = cloudy_share(point)
    if a.get("sky_type") == "bluebird" and share is not None:
        a = ask(image_bytes, when, ollama_url, event, OUTCOME_WIDTH, HINT.format(share=share))
        extra.update(sky_type_first="bluebird", sky_type_hint=round(float(share), 3))
    return a, extra


def outcome_fields(point, a, extra):
    """The outcome read goes to sky_type_vision*; it only becomes the shot's sky_type when nothing better is there
    (no combined call from skyfuse.py, no hand-checked tag)."""
    f = fields(a["sky_type"], a["cloud_cover"], a["horizon_gap"], sky.MODEL)
    out = {"sky_type_vision": f["sky_type"], "sky_type_vision_cover": f["sky_type_cover"], **extra}
    if point.get("sky_type_model") in (None, sky.MODEL) or (point.get("sky_type_model") or "").startswith("qwen"):
        out.update(f)
    return out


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
        # Vision reads from before OUTCOME_WIDTH are read again; hand-checked tags and missing photos are left.
        if best and best.get("sky_type_model") not in (TAGS_MODEL, "missing") and \
                best.get("sky_type_width") != OUTCOME_WIDTH:
            out.append((best, f" around {event}"))
    return sorted(out, key=lambda x: x[0]["time"], reverse=True)


def fill(client, camera, ollama_url, recent=None, limit=None):
    done = 0
    event = weather.camera_config(camera).get("MODE", "sunset")
    jobs = todo(store.captures(client, camera, recent=recent), event)[:limit]
    for p, when in jobs:
        try:
            img, extra = store.image_bytes(p), {}
            if p.get("label", "").startswith(FORECAST_LABEL):
                a = ask(img, when, ollama_url, event)
                out = fields(a["sky_type"], a["cloud_cover"], a["horizon_gap"], sky.MODEL)
            else:
                a, extra = read_outcome(img, p, when, ollama_url, event)
                out = outcome_fields(p, a, extra)
            client.write_points([store.field_point(p, out)])
            done += 1
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404 and not e.request.url.endswith("/api/chat"):
                client.write_points([store.field_point(p, {"sky_type_model": "missing"})])  # photo gone: don't retry
            else:
                log.warning("%s: sky type failed for %s: %s", camera, p.get("url"), e)
        except requests.Timeout:
            # A stuck Ollama would hold the whole watch loop for one timeout per shot: give up for this pass.
            log.warning("%s: Ollama timed out on %s; skipping the rest of this pass", camera, p.get("url"))
            break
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
        if row and best and best.get("sky_type_model") != "missing":  # a hand-checked tag beats any model read
            t, cover = (row["type"], row["cover"]) if "type" in row else (row["type_c"], row["cover_c"])
            writes.append(store.field_point(best, fields(t, cover, True, TAGS_MODEL)))
    if writes:
        client.write_points(writes, batch_size=500)
    log.info("%s: sky type imported onto %d days' best shots", camera, len(writes))
    return len(writes)
