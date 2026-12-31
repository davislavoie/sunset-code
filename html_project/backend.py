from flask import Flask, jsonify, request, send_file, send_from_directory, Response
from influxdb import InfluxDBClient
from datetime import datetime, timedelta
from urllib.parse import quote, unquote, urlsplit
from pathlib import Path
import json
import os
import pytz
import time
import requests
import glob
import hmac
import html
import re
import sys
import tempfile
import threading
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the repo root, for ai_analysis
from ai_analysis.weather import parse_env as parse_env_file  # noqa: E402

app = Flask(__name__, static_folder=None)


@app.after_request
def gzip_json(response):
    """Gzip JSON for browsers that accept it: /api/data is ~13 MB raw, which is slow on a phone."""
    if (response.mimetype == "application/json" and not response.direct_passthrough
            and "gzip" in request.headers.get("Accept-Encoding", "") and response.status_code < 300
            and "Content-Encoding" not in response.headers):
        data = response.get_data()
        if len(data) > 1024:
            import gzip
            response.set_data(gzip.compress(data, compresslevel=5))
            response.headers["Content-Encoding"] = "gzip"
            response.headers["Content-Length"] = str(len(response.get_data()))
            response.vary.add("Accept-Encoding")
    return response

# Admin pages (/admin/...) and everything that writes (/api/admin/...) need the admin password (HTTP Basic,
# any username). It comes from ADMIN_PASSWORD in .env on the NUC; unset = admin locked rather than open.
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


@app.before_request
def require_admin():
    if not request.path.startswith(("/admin", "/api/admin")) or request.path == "/api/admin/status":
        return None
    if not ADMIN_PASSWORD:
        return jsonify({"error": "Admin is locked: set ADMIN_PASSWORD"}), 503
    auth = request.authorization
    if auth and hmac.compare_digest((auth.password or "").encode(), ADMIN_PASSWORD.encode()):
        return None
    return Response("Admin password required", 401, {"WWW-Authenticate": 'Basic realm="Sunsets admin"'})


# Config directory - check /app/config first (Docker mount), fallback to relative path
def get_config_dir():
    docker_path = Path("/app/config")
    if docker_path.exists():
        return docker_path
    return Path(__file__).parent.parent / "config"

# Docker compose file - mounted at /app/docker-compose.yml in Docker
def get_compose_file():
    docker_path = Path("/app/docker-compose.yml")
    if docker_path.exists():
        return docker_path
    return Path(__file__).parent.parent / "docker-compose.existing-infra.yml"


INFLUXDB_HOST = os.environ.get("INFLUXDB_HOST", "100.107.153.41")
INFLUXDB_PORT = int(os.environ.get("INFLUXDB_PORT", 8086))

client = InfluxDBClient(host=INFLUXDB_HOST, port=INFLUXDB_PORT, database="sunset_images")
local_tz = pytz.timezone("America/New_York")

IMAGE_BASE_URL = os.environ.get("IMAGE_BASE_URL", "")

CACHE_TTL = 300  # seconds
_cache = {}


def fetch_camera_data(camera_tag):
    """Fetch and process all data for a camera."""
    results = client.query("SELECT * FROM sunset_images WHERE camera = $camera", bind_params={"camera": camera_tag})

    sunset_data = []
    all_data = []
    days = {}  # date -> [(point, data_item)] for picking each day's best shot
    zooms = {**ZOOMED_DAYS.get(camera_tag, {}), **day_zooms(camera_tag)}  # admin settings win over the defaults

    for point in results.get_points():
        dt_utc = datetime.strptime(point["time"], "%Y-%m-%dT%H:%M:%SZ")
        dt_local = dt_utc.replace(tzinfo=pytz.utc).astimezone(local_tz)
        date_str = dt_local.strftime("%Y-%m-%d")
        time_str = dt_local.strftime("%I:%M %p")

        hsv_score = 0 if point["score"] is None else point["score"]
        zoom = zooms.get(date_str, 0)
        data_item = {
            "Date": date_str,
            "Time": time_str,
            "Label": point["label"],
            "Image": point["url"],
            # A capture that can't be a day's best shot (thumbs down, a thumbed-down view) counts as 0.
            "Score": 0 if exclusion(point) else shown_score(hsv_score, point, zoom),
            "HSV Score": hsv_score,
            "Breakdown": breakdown_fields(point),
            "Glass": glass_fields(point),
            "Zoom": zoom,
            "ts": point["time"],
            "Thumb": point.get("thumb") or 0,
            "BadView": bool(point.get("bad_view")),
            "Excluded": exclusion(point),
            "Weather": weather_fields(point),
            "Forecast": forecast_fields(point),
            "Sky": sky_fields(point),
            "SkyType": sky_type_fields(point),
            "Sky1h": sky1h_fields(point),
            "Horizon": point.get("horizon"),  # where rank_sunset cut the sky (share of the height)
        }

        all_data.append(data_item)
        days.setdefault(date_str, []).append((point, data_item))

        if point.get("label", "").startswith("07_"):
            sunset_data.append(data_item)

    ranked_images = []
    for date_str, shots in days.items():
        best = best_shot([p for p, _ in shots])
        if best is None:
            continue  # nothing that day can be the best shot (all thumbed down)
        point, item = next(s for s in shots if s[0] is best)
        ranked_images.append({
            # The pipeline's annotated 11_ranked PNG is gone; the dashboard draws the overlay itself.
            "Ranked Image": point["url"],
            "Raw Image": point["url"],
            "HSV Image": None,
            "Score": shown_score(item["HSV Score"], point, item["Zoom"]),
            "HSV Score": item["HSV Score"],
            "Breakdown": item["Breakdown"],
            "Glass": item["Glass"],
            "Zoom": item["Zoom"],
            "Date": date_str,
            "Time": item["Time"],
            "dt_local": datetime.strptime(point["time"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=pytz.utc).astimezone(local_tz).isoformat(),
            "Label": point["label"],
            "ts": point["time"],
            "Excluded": item["Excluded"],
            "Weather": item["Weather"],
            "Horizon": item["Horizon"],
            "SkyType": day_sky_type(shots, item),
        })

    return {"sunset_data": sunset_data, "all_data": all_data, "ranked_images": ranked_images}


def day_sky_type(shots, best_item):
    """Which kind of sunset the day was: the sky type read on its best shot, else on another of its shots
    (the best shot is often re-picked after the read, e.g. a minute frame wins later). The 1h shot's read
    is a forecast input, not the outcome, so it never counts. Hand-checked tags win over the vision model."""
    def usable(i):
        # The vision model's reads of the near-dark 30-min frame say "bluebird" on grey evenings: skip them.
        t = i["SkyType"]
        return t and not i["Label"].startswith("02_1h") and (t.get("model") == "claude-tags" or not i["Label"].startswith("10_30m"))

    if usable(best_item):
        return best_item["SkyType"]
    read = [i["SkyType"] for _, i in shots if usable(i)]
    read.sort(key=lambda t: t.get("model") == "claude-tags", reverse=True)
    return read[0] if read else None


def best_shot(captures):
    """A day's best shot: the highest HSV score plus glass bonus among captures that can win; a thumbs up
    beats everything. None if no capture can win."""
    candidates = [p for p in captures if not exclusion(p)]
    liked = [p for p in candidates if (p.get("thumb") or 0) > 0]
    return max(liked or candidates, key=lambda p: (p.get("score") or 0) + glass_bonus(p), default=None)


BREAKDOWN_FIELDS = [f"{c}_{k}" for c in ("red", "orange", "yellow", "pink") for k in ("points", "coverage", "saturation")] + [
    "hue_spread", "lit_contrast", "contrast"]


def breakdown_fields(point):
    """The score's pieces stored by sunset_process.rank_sunset, or None for captures scored before they were
    stored (run `python -m ai_analysis rescore`)."""
    return {k: point[k] for k in BREAKDOWN_FIELDS if point.get(k) is not None} if point.get("contrast") is not None else None


def exclusion(point):
    """Why a capture can't be a day's best shot, or None. Keep in sync with ai_analysis/store.py.
    The HSV score decides everything else; a thumbs up overrides all of it."""
    thumb = point.get("thumb") or 0
    if thumb > 0:
        return None
    if thumb < 0:
        return "thumbs down"
    if point.get("view_blocked"):
        return "same view as a thumbed-down shot"
    return None


# Glass lake (ai_analysis/reflect.py): mirror-calm lake shots get a small bump. Keep in sync with ai_analysis/store.py.
GLASS_BONUS = ((0.45, 8), (0.35, 5))  # (mirror_score at least, points)


GLASS_MIN_HSV = 10  # a calm lake mirroring a grey sky isn't a sunset; flat grey sky + lake also fools the detector


def glass_bonus(point):
    mirror = point.get("mirror_score")
    if (point.get("score") or 0) < GLASS_MIN_HSV or (point.get("precipitation") or 0) > 0:  # raining: not glass
        return 0
    return next((pts for at, pts in GLASS_BONUS if mirror is not None and mirror >= at), 0)


# Days the camera was zoomed in on the sun: the sky filled the frame (~3-4x zoom, ~10x the area), so the
# HSV score maxed out at 100 (102-192 uncapped, like the best wide-view days). Shown score gets this offset.
ZOOMED_DAYS = {
    "btv_echo_cam": dict.fromkeys(["2026-01-30", "2026-01-31", "2026-02-01", "2026-02-26"], -40),
    # 09-23, 09-24 and 10-06 are only slightly zoomed (~1.2-1.3x), so they get a smaller offset.
    "wcax_tower_sunset": {"2026-09-14": -40, "2026-09-23": -15, "2026-09-24": -15, "2026-10-06": -15},
}


ZOOM_OFFSETS = (0, -15, -40)  # not zoomed, slightly zoomed (~1.2-1.3x), zoomed in on the sun (~3-4x)


def day_zooms(camera):
    """Zoom offsets set by an admin on the Day view (day_zoom measurement), {date: offset}."""
    rows = client.query("SELECT zoom FROM day_zoom WHERE camera = $camera", bind_params={"camera": camera}).get_points()
    return {r["time"][:10]: int(r["zoom"]) for r in rows}


def shown_score(hsv, point, zoom=0):
    """Displayed score: HSV plus the glass-lake bump and any zoom offset, kept within 0-100."""
    return max(0, min(100, hsv + glass_bonus(point) + zoom))


def glass_fields(point):
    """{"mirror": score, "bonus": points} for a glass-lake shot, else None."""
    bonus = glass_bonus(point)
    return {"mirror": point["mirror_score"], "bonus": bonus} if bonus else None


WEATHER_FIELDS = ["temperature_2m", "relative_humidity_2m", "dew_point_2m", "precipitation_probability",
                  "precipitation", "rain", "showers", "snowfall", "cloud_cover_low", "cloud_cover_mid",
                  "cloud_cover_high", "cloud_cover_total", "visibility", "wind_speed_10m", "wind_gusts_10m", "wind_direction_10m",
                  "obs_station", "obs_time", "obs_visibility_mi", "obs_temp_f", "obs_rh", "obs_wind_mph", "obs_gust_mph",
                  "obs_sky", "obs_wx"] + [  # observed at the airport (ai_analysis/metar.py)
    f"path{km}_{model}cloud_cover_{layer}" for model in ("", "icon_") for km in (13, 40, 80)
    for layer in ("low", "mid", "high")] + [  # toward the sun, 8/25/50 mi (best_match, and the ICON model)
    "goes_over", "goes_near", "goes_far", "goes_fan"] + [  # observed by GOES-East: cloudy share overhead / toward the sun
    f"goes_{k}_{z}" for z in ("over", "near", "far") for k in ("top", "high", "mid", "low")] + [  # and its cloud-top height (km)
    "goes_cod_over", "goes_cod_near", "goes_cod_far", "goes_cod_age"]  # cloud thickness (optical depth) at the last daylight scan; its age, minutes


def weather_fields(point):
    """Open-Meteo weather saved with the capture (°F, %, mm, m), or None if it has none yet."""
    weather = {k: point[k] for k in WEATHER_FIELDS if point.get(k) is not None}
    return weather or None


def forecast_fields(point):
    """Sunset forecast ai_analysis/predict.py writes on each pre shot, or None."""
    if point.get("predicted_pct") is None:
        return None
    out = {"pct": point["predicted_pct"], "score": point.get("predicted_score"), "call": point.get("predicted_call"),
           "with": point.get("predicted_with")}
    if point.get("bucket_forecast"):  # bucket-first forecast (ai_analysis/buckets.py) on the 2h / 1h shots
        try:
            probs = json.loads(point.get("bucket_probs") or "{}")
        except ValueError:
            probs = {}
        out.update(bucket=point["bucket_forecast"], probs=probs)
    return out


def sky_type_fields(point):
    """The sky type of a shot (ai_analysis/skytype.py): on the 1h shot what the sky looks like then, on the
    day's best shot which kind of sunset it was. None if not read."""
    if not point.get("sky_bucket"):
        return None
    out = {"type": point.get("sky_type"), "bucket": point["sky_bucket"], "model": point.get("sky_type_model")}
    # The combined call (ai_analysis/skyfuse.py): how sure it is, and what the vision model alone said.
    try:
        out["chance"] = json.loads(point["sky_type_probs"]).get(point["sky_bucket"]) if point.get("sky_type_probs") else None
    except ValueError:
        out["chance"] = None
    out["vision"] = point.get("sky_type_vision")
    return out


def sky1h_fields(point):
    """The combined read of the 1h shot's sky (ai_analysis/sky1h.py), or None."""
    if not point.get("sky1h_bucket"):
        return None
    try:
        chance = json.loads(point.get("sky1h_probs") or "{}").get(point["sky1h_bucket"])
    except ValueError:
        chance = None
    return {"type": point.get("sky1h_type"), "bucket": point["sky1h_bucket"], "chance": chance}


def sky_fields(point):
    """The vision model's read of a 1h-15m pre shot (ai_analysis/sky.py), or None if not read."""
    if point.get("sky_quality") is None:
        return None
    return {"quality": point["sky_quality"], "gap": point.get("sky_gap"), "lit": point.get("sky_lit"),
            "reason": point.get("sky_reason")}


_known = {"ts": 0, "cameras": set()}


def known_cameras():
    """The camera tags in InfluxDB, re-read every CACHE_TTL: only these get a _cache entry (any other string
    would add one that never goes away, and cost two queries)."""
    if time.time() - _known["ts"] > CACHE_TTL:
        q = client.query("SHOW TAG VALUES FROM sunset_images WITH KEY = camera")
        _known.update(ts=time.time(), cameras={p["value"] for p in q.get_points()})
    return _known["cameras"]


def fetch_camera_data_cached(camera_tag):
    """One camera's dashboard data (cached CACHE_TTL); KeyError for a camera that isn't in InfluxDB."""
    if camera_tag not in known_cameras():
        raise KeyError(camera_tag)
    now = time.time()
    entry = _cache.get(camera_tag)
    if entry and now - entry["ts"] < CACHE_TTL:
        return entry["data"]
    data = fetch_camera_data(camera_tag)
    _cache[camera_tag] = {"ts": now, "data": data}
    return data


@app.route("/api/admin/status")
def admin_status():
    """Whether this browser is logged in as admin, without asking: lets public pages hide admin-only buttons.
    (Under /api/admin/ so the browser sends the saved password once it has logged in anywhere there.)"""
    auth = request.authorization
    ok = bool(ADMIN_PASSWORD and auth and hmac.compare_digest((auth.password or "").encode(), ADMIN_PASSWORD.encode()))
    return jsonify({"admin": ok})


@app.route("/api/admin/ping")
def admin_ping():
    """Asks for the admin password (the gate answers 401 first); admin pages call it when they open."""
    return jsonify({"admin": True})


@app.route("/api/cameras")
def cameras():
    camera_query = client.query("SHOW TAG VALUES FROM sunset_images WITH KEY = camera")
    camera_tags = [point["value"] for point in camera_query.get_points()]
    if not camera_tags:
        camera_tags = ["btv_echo_cam"]
    return jsonify(camera_tags)


@app.route("/api/data")
def data():
    camera = request.args.get("camera")
    if not camera:
        return jsonify({"error": "camera query param required"}), 400
    try:
        return jsonify(fetch_camera_data_cached(camera))
    except KeyError:
        return jsonify({"error": "unknown camera"}), 404


# Photos on disk (the image server's folder, mounted read-only) and the small copies made from them.
PICTURES_DIR = Path(os.environ.get("PICTURES_DIR", "/pictures"))
THUMB_DIR = Path(os.environ.get("THUMB_DIR", "/cache/thumbs"))
THUMB_WIDTHS = (480, 960)  # tiles and filmstrips; the Ranked images photo and its overlay
CACHE_FOREVER = "public, max-age=31536000, immutable"  # a capture's photo never changes once taken


def picture_path(url):
    """The file behind one of our image-server urls, or None if the url isn't ours or leaves the folder."""
    allowed, target = urlsplit(IMAGE_BASE_URL), urlsplit(url or "")
    if not IMAGE_BASE_URL or (target.scheme, target.netloc) != (allowed.scheme, allowed.netloc):
        return None
    root = PICTURES_DIR.resolve()
    path = (root / unquote(target.path).lstrip("/")).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
        return None
    return path


def make_thumb(src, out, width):
    """A width-px JPEG of src at out (written to a temp file first, so a half-written one is never served)."""
    from PIL import Image
    with Image.open(src) as im:
        im.draft("RGB", (width, width))  # JPEG decodes straight at 1/2, 1/4 or 1/8 size: much faster
        im = im.convert("RGB")
        im.thumbnail((width, width * 4))
        out.parent.mkdir(parents=True, exist_ok=True)
        # A temp name of its own: two first requests for the same thumbnail must not share one.
        with tempfile.NamedTemporaryFile(dir=out.parent, prefix=out.name + ".", suffix=".tmp", delete=False) as f:
            tmp = Path(f.name)
            im.save(f, "JPEG", quality=80, optimize=True, progressive=True)
    os.replace(tmp, out)


def thumb_path(src, width):
    return THUMB_DIR / str(width) / src.relative_to(PICTURES_DIR.resolve())


@app.route("/api/thumb")
def thumb():
    """A small copy of a photo for tiles and filmstrips, made on first request and kept on disk."""
    width = request.args.get("w", type=int)
    src = picture_path(request.args.get("url"))
    if width not in THUMB_WIDTHS or src is None:
        return jsonify({"error": f"url must point at IMAGE_BASE_URL and w be one of {THUMB_WIDTHS}"}), 400
    if not src.is_file():
        return jsonify({"error": "no such photo"}), 404
    out = thumb_path(src, width)
    if not out.is_file():
        make_thumb(src, out, width)
    resp = send_file(out, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = CACHE_FOREVER
    return resp


def warm_thumbs():
    """Make every thumbnail ahead of time, so first visits are fast too:
    docker compose ... exec dashboard python -c "import backend; backend.warm_thumbs()" """
    made = 0
    for src in sorted(PICTURES_DIR.rglob("*.jpg")):
        for width in THUMB_WIDTHS:
            out = thumb_path(src.resolve(), width)
            if not out.is_file():
                make_thumb(src, out, width)
                made += 1
    print(f"made {made} thumbnails")


def prune_thumbs():
    """Delete thumbnails whose photo is gone (deleted by hand or by `ai_analysis cleanup --delete`)."""
    root, removed = PICTURES_DIR.resolve(), 0
    for width in THUMB_WIDTHS:
        base = THUMB_DIR / str(width)
        for out in base.rglob("*"):
            stale_tmp = out.suffix == ".tmp" and time.time() - out.stat().st_mtime > 3600
            if out.is_file() and (stale_tmp or not (root / out.relative_to(base)).is_file()):
                out.unlink(missing_ok=True)
                removed += 1
    return removed


def prune_thumbs_daily():
    while True:
        try:
            if PICTURES_DIR.is_dir() and any(PICTURES_DIR.iterdir()):  # never on an unmounted photo drive
                print(f"pruned {prune_thumbs()} thumbnails", flush=True)
        except OSError as e:
            print(f"thumbnail prune failed: {e}", flush=True)
        time.sleep(24 * 3600)


@app.route("/api/image-proxy")
def image_proxy():
    """Fetch a gallery image server-side so the browser can read its pixels
    (getImageData) without hitting cross-origin canvas tainting)."""
    url = request.args.get("url")
    if not url:
        return jsonify({"error": "url query param required"}), 400
    # Only proxy our own image server, otherwise this is an open proxy (SSRF).
    allowed = urlsplit(IMAGE_BASE_URL)
    target = urlsplit(url)
    if not IMAGE_BASE_URL or (target.scheme, target.netloc) != (allowed.scheme, allowed.netloc):
        return jsonify({"error": "url must point at IMAGE_BASE_URL"}), 400
    # Photos only: a folder or any other file would hand out the Pictures tree on the dashboard's origin.
    src = picture_path(url)
    if src is None:
        return jsonify({"error": "not a photo"}), 404
    mimetype = "image/png" if src.suffix.lower() == ".png" else "image/jpeg"
    if src.is_file():  # straight off the disk when it's mounted
        resp = send_file(src, mimetype=mimetype)
        resp.headers["Cache-Control"] = CACHE_FOREVER
        return resp
    resp = requests.get(url, timeout=10, allow_redirects=False)  # fresh-machine stack: photos not mounted here
    if resp.status_code != 200:
        return jsonify({"error": "no such photo"}), 404
    return Response(resp.content, mimetype=mimetype)


FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"
SUNSET_PAGE = re.compile(r"sunset/([A-Za-z0-9_-]+)/(\d{4}-\d{2}-\d{2})")


def sunset_preview_tags(camera, date):
    """Open Graph tags so a shared /sunset/<camera>/<date> link unfurls with the photo.
    Crawlers don't run JavaScript, so these have to be in the HTML Flask sends."""
    try:
        ranked = fetch_camera_data_cached(camera)["ranked_images"]
    except Exception:
        return None
    entry = next((r for r in ranked if r["Date"] == date), None)
    if not entry:
        return None
    day = datetime.strptime(date, "%Y-%m-%d")
    title = f"{camera} sunset · {day:%B} {day.day}, {day.year} · {entry['Score']:.0f}%"
    tags = {
        "og:title": title,
        "og:description": f"Scored {entry['Score']:.1f}/100 by color analysis of the sky.",
        # Through the dashboard: the image server itself is only reachable on Tailscale.
        "og:image": f"{request.host_url}api/image-proxy?url={quote(entry['Raw Image'] or entry['Ranked Image'], safe='')}",
        "og:type": "website",
    }
    meta = "".join(f'<meta property="{k}" content="{html.escape(str(v))}" />\n' for k, v in tags.items())
    return f'<title>{html.escape(title)}</title>\n{meta}<meta name="twitter:card" content="summary_large_image" />'


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def frontend(path):
    """Serves the React app (frontend/, built to frontend/dist). Unknown paths fall
    back to index.html so client-side routes like /calendar work; /api/ stays 404."""
    if path.startswith("api/"):
        return jsonify({"error": "not found"}), 404
    if path and (FRONTEND_DIST / path).is_file():
        return send_from_directory(FRONTEND_DIST, path)
    match = SUNSET_PAGE.fullmatch(path)
    tags = match and sunset_preview_tags(*match.groups())
    if tags:
        page = (FRONTEND_DIST / "index.html").read_text(encoding="utf-8")
        return Response(page.replace("<title>Sunset Dashboard</title>", tags, 1), mimetype="text/html")
    return send_from_directory(FRONTEND_DIST, "index.html")


@app.route("/api/admin/zoom", methods=["POST"])
def set_zoom():
    """Set a day's zoom offset (0, -15 or -40) for one camera; it replaces any ZOOMED_DAYS default."""
    body = request.json or {}
    camera, date, zoom = body.get("camera"), body.get("date"), body.get("zoom")
    if zoom not in ZOOM_OFFSETS or not isinstance(camera, str):
        return jsonify({"error": f"camera and zoom (one of {ZOOM_OFFSETS}) required"}), 400
    try:
        datetime.strptime(date or "", "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "date must look like 2026-10-27"}), 400
    client.write_points([{"measurement": "day_zoom", "tags": {"camera": camera}, "time": f"{date}T00:00:00Z",
                          "fields": {"zoom": float(zoom)}}])
    _cache.pop(camera, None)
    return jsonify({"ok": True})


@app.route("/api/admin/thumb", methods=["POST"])
def set_thumb():
    """Thumbs up (1), down (-1) or clear (0) one capture. bad_view with a thumbs down also
    rules out every near-identical shot from that camera (ai_analysis applies it within ~10 min,
    and re-picks affected days' best shots)."""
    body = request.json or {}
    camera, label, ts, thumb = (body.get(k) for k in ("camera", "label", "ts", "thumb"))
    if thumb not in (-1, 0, 1) or not all(isinstance(v, str) for v in (camera, label, ts)):
        return jsonify({"error": "camera, label, ts and thumb (-1, 0 or 1) required"}), 400
    try:
        datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")  # also makes ts safe to put in the query
    except ValueError:
        return jsonify({"error": "ts must look like 2025-05-16T22:17:26Z"}), 400
    found = client.query(f"SELECT url FROM sunset_images WHERE camera = $camera AND label = $label AND time = '{ts}'",
                         bind_params={"camera": camera, "label": label})
    if not list(found.get_points()):
        return jsonify({"error": "no such capture"}), 404
    client.write_points([{
        "measurement": "sunset_images",
        "tags": {"label": label, "camera": camera},
        "time": ts,
        "fields": {"thumb": int(thumb), "bad_view": thumb == -1 and bool(body.get("bad_view"))},
    }])
    _cache.pop(camera, None)
    return jsonify({"ok": True})


@app.route("/api/my-ranks")
def my_ranks():
    """Davis's own sunset ranking for a camera: one chosen frame and a 0-100 score per day.
    The source of truth for what counts as a good sunset (analysis trains against it)."""
    camera = request.args.get("camera")
    if not camera:
        return jsonify({"error": "camera query param required"}), 400
    rows = client.query("SELECT * FROM my_rank WHERE camera = $camera", bind_params={"camera": camera}).get_points()
    return jsonify([{"date": r["date"], "ts": r["ts"], "label": r["label"], "url": r["url"], "score": r["score"]}
                    for r in rows if r.get("score") is not None and r["score"] >= 0])


@app.route("/api/admin/my-rank", methods=["POST"])
def set_my_rank():
    """Set (or with score -1, clear) the chosen frame and score for one camera-day.
    One point per camera-day at that day's midnight UTC, so a new pick overwrites the old."""
    body = request.json or {}
    camera, date, ts, label, url, score = (body.get(k) for k in ("camera", "date", "ts", "label", "url", "score"))
    if not all(isinstance(v, str) for v in (camera, date, ts, label, url)) or not isinstance(score, (int, float)) \
            or not -1 <= score <= 100:
        return jsonify({"error": "camera, date, ts, label, url and score (0-100, or -1 to clear) required"}), 400
    try:
        datetime.strptime(date, "%Y-%m-%d")
        datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return jsonify({"error": "date must be YYYY-MM-DD and ts like 2025-05-16T22:17:26Z"}), 400
    client.write_points([{
        "measurement": "my_rank",
        "tags": {"camera": camera, "date": date},
        "time": f"{date}T00:00:00Z",
        "fields": {"ts": ts, "label": label, "url": url, "score": float(score)},
    }])
    return jsonify({"ok": True})


# Anonymous up/down votes from the Ranking page ("should rank higher / lower"): feedback for tuning the HSV
# score later, never read into scores. One point per vote change (+1/-1 on up and down), summed per camera-day,
# so votes landing at the same moment never overwrite each other. The browser remembers its own vote.
# ponytail: no per-IP limit, so a script could stuff votes; add one if the counts ever look gamed.
def vote_totals(camera=None, date=None):
    where = " AND ".join(f"{k} = ${k}" for k, v in (("camera", camera), ("date", date)) if v)
    result = client.query(f"SELECT SUM(up) AS up, SUM(down) AS down FROM sunset_votes{' WHERE ' + where if where else ''}"
                          " GROUP BY camera, date", bind_params={k: v for k, v in (("camera", camera), ("date", date)) if v})
    return [{**tags, "up": round(p["up"] or 0), "down": round(p["down"] or 0)}
            for (_, tags), points in result.items() for p in points]


@app.route("/api/votes")
def votes():
    """Every camera-day's vote counts, or one camera's with ?camera=: [{camera, date, up, down}]."""
    return jsonify(vote_totals(request.args.get("camera")))


@app.route("/api/vote", methods=["POST"])
def vote():
    """Change this browser's vote on a ranked day from `from` to `to` (1 up, -1 down, 0 none); returns the day's totals."""
    body = request.json or {}
    camera, date, frm, to = (body.get(k) for k in ("camera", "date", "from", "to"))
    if frm not in (-1, 0, 1) or to not in (-1, 0, 1) or frm == to or not isinstance(camera, str) or not isinstance(date, str):
        return jsonify({"error": "camera, date, and from/to (-1, 0 or 1, different) required"}), 400
    try:
        ranked = fetch_camera_data_cached(camera)["ranked_images"]
    except KeyError:
        ranked = []
    if not any(r["Date"] == date for r in ranked):
        return jsonify({"error": "no such ranked day"}), 404  # keeps junk camera/date tags out of the database
    client.write_points([{"measurement": "sunset_votes", "tags": {"camera": camera, "date": date},
                          "time": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                          "fields": {"up": float((to == 1) - (frm == 1)), "down": float((to == -1) - (frm == -1))}}])
    totals = vote_totals(camera, date)
    return jsonify(totals[0] if totals else {"camera": camera, "date": date, "up": 0, "down": 0})


@app.route("/api/admin/camera-configs")
def camera_configs():
    """Return all camera configurations from config/*.env files."""
    configs = []
    if get_config_dir().exists():
        for env_file in get_config_dir().glob("*.env"):
            try:
                config = parse_env_file(env_file)
                config["_filename"] = env_file.name
                configs.append(config)
            except Exception as e:
                configs.append({"_filename": env_file.name, "_error": str(e)})
    return jsonify(configs)


# Tonight card (phones' Latest tab): the live cloud forecast toward the next sunset/sunrise, cached per camera.
TONIGHT_CACHE = {}
TONIGHT_TTL = 1800  # Open-Meteo's ICON updates every few hours; half an hour keeps requests rare


@app.route("/api/tonight")
def tonight():
    camera = request.args.get("camera", "")
    path = get_config_dir() / f"{camera}.env"
    if not re.fullmatch(r"[\w-]+", camera) or not path.exists():
        return jsonify({"error": "unknown camera"}), 404
    cached = TONIGHT_CACHE.get(camera)
    if cached and time.time() - cached[0] < TONIGHT_TTL:
        return jsonify(cached[1])
    from ai_analysis import tonight as tonight_forecast
    try:
        result = tonight_forecast.forecast(parse_env_file(path))
    except (requests.RequestException, KeyError, ValueError) as e:
        return jsonify({"error": f"forecast unavailable: {e.__class__.__name__}"}), 502
    TONIGHT_CACHE[camera] = (time.time(), result)
    return jsonify(result)


@app.route("/api/camera-locations")
def camera_locations():
    """Public subset of the camera configs for the Cameras page and map (the streams are public webcams)."""
    public_fields = ["CAMERA_TAG", "YOUTUBE_URL", "LAT", "LON", "ALTITUDE", "TIMEZONE", "MODE"]
    locations = []
    for env_file in get_config_dir().glob("*.env"):
        try:
            config = parse_env_file(env_file)
        except OSError:
            continue
        locations.append({k: config[k] for k in public_fields if k in config})
    return jsonify(locations)


# Camera requests from the public Cameras page; the admin Config page lists them and can turn one into a camera.
# One point per request (its time is when it was sent); dismissing writes dismissed=true on the same point.
REQUEST_FIELDS = {"name": 80, "stream_url": 500, "lat": 20, "lon": 20, "mode": 10, "notes": 1000, "contact": 200}
MAX_PENDING_REQUESTS = 50  # a public form: don't let it fill the database


def pending_requests():
    rows = client.query("SELECT * FROM camera_requests").get_points()
    return [{"id": r["time"], **{k: r.get(k) or "" for k in REQUEST_FIELDS}} for r in rows if not r.get("dismissed")]


@app.route("/api/camera-requests", methods=["POST"])
def request_camera():
    """Anyone can ask for a camera to be added; nothing changes until an admin adds it on the Config page."""
    body = request.json or {}
    fields = {k: str(body.get(k) or "").strip()[:limit] for k, limit in REQUEST_FIELDS.items()}
    if not fields["stream_url"].startswith(("http://", "https://")):
        return jsonify({"error": "A stream or webcam link (http/https) is required"}), 400
    if fields["mode"] not in ("sunset", "sunrise"):
        fields["mode"] = "sunset"
    if len(pending_requests()) >= MAX_PENDING_REQUESTS:
        return jsonify({"error": "Too many requests waiting for review; try again later"}), 429
    client.write_points([{"measurement": "camera_requests", "time": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                          "tags": {}, "fields": {**fields, "dismissed": False}}])
    return jsonify({"ok": True})


@app.route("/api/admin/camera-requests")
def camera_requests():
    return jsonify(pending_requests())


@app.route("/api/admin/camera-requests/dismiss", methods=["POST"])
def dismiss_camera_request():
    rid = (request.json or {}).get("id")
    match = [r for r in client.query("SELECT * FROM camera_requests").get_points() if r["time"] == rid]
    if not match:
        return jsonify({"error": "No such request"}), 404
    r = match[0]
    client.write_points([{"measurement": "camera_requests", "time": rid, "tags": {},
                          "fields": {**{k: r.get(k) or "" for k in REQUEST_FIELDS}, "dismissed": True}}])
    return jsonify({"ok": True})


@app.route("/api/admin/camera-configs", methods=["POST"])
def add_camera_config():
    """Create a new camera configuration file."""
    data = request.json
    required_fields = ["CAMERA_TAG", "YOUTUBE_URL", "LAT", "LON", "ALTITUDE", "TIMEZONE", "MODE"]

    for field in required_fields:
        if field not in data:
            return jsonify({"error": f"Missing required field: {field}"}), 400

    camera_tag = data["CAMERA_TAG"]
    if not re.match(r"^[a-zA-Z0-9_-]+$", camera_tag):
        return jsonify({"error": "CAMERA_TAG must be alphanumeric with underscores/hyphens only"}), 400

    filename = f"{camera_tag}.env"
    filepath = get_config_dir() / filename

    if filepath.exists():
        return jsonify({"error": f"Config file {filename} already exists"}), 409

    try:
        get_config_dir().mkdir(parents=True, exist_ok=True)
        with open(filepath, "w") as f:
            for field in required_fields:
                f.write(f"{field}={data[field]}\n")
        return jsonify({"success": True, "filename": filename})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/camera-configs/<camera_tag>", methods=["PUT"])
def update_camera_config(camera_tag):
    """Update an existing camera configuration file."""
    data = request.json
    editable_fields = ["YOUTUBE_URL", "LAT", "LON", "ALTITUDE", "TIMEZONE", "MODE"]

    filename = f"{camera_tag}.env"
    filepath = get_config_dir() / filename

    if not filepath.exists():
        return jsonify({"error": f"Config file {filename} not found"}), 404

    try:
        # Read existing config
        existing = parse_env_file(filepath)

        # Update only provided fields
        for field in editable_fields:
            if field in data:
                existing[field] = data[field]

        # Ensure CAMERA_TAG stays the same
        existing["CAMERA_TAG"] = camera_tag

        # Write back
        with open(filepath, "w") as f:
            for key, value in existing.items():
                if not key.startswith("_"):
                    f.write(f"{key}={value}\n")

        return jsonify({"success": True, "filename": filename})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/camera-configs/<camera_tag>", methods=["DELETE"])
def delete_camera_config(camera_tag):
    """Delete a camera configuration file."""
    filename = f"{camera_tag}.env"
    filepath = get_config_dir() / filename

    if not filepath.exists():
        return jsonify({"error": f"Config file {filename} not found"}), 404

    try:
        filepath.unlink()
        return jsonify({"success": True, "deleted": filename})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/add-compose-service", methods=["POST"])
def add_compose_service():
    """Add a new capture service to the docker-compose file."""
    data = request.json
    camera_tag = data.get("camera_tag")

    if not camera_tag:
        return jsonify({"error": "camera_tag required"}), 400

    compose_file = get_compose_file()
    if not compose_file.exists():
        return jsonify({"error": "docker-compose file not found"}), 404

    if not re.fullmatch(r"[\w-]+", camera_tag):
        return jsonify({"error": "camera_tag may only hold letters, digits, _ and -"}), 400

    try:
        text = compose_file.read_text()
        compose = yaml.safe_load(text)

        service_name = f"capture-{camera_tag}"
        if service_name in compose.get("services", {}):
            return jsonify({"error": f"Service {service_name} already exists"}), 409

        # Inserted as text at the end of services: (a yaml.dump of the whole file would drop every comment).
        block = f"""  {service_name}:
    build: .   # the one shared image (Dockerfile); its default command is the capture loop
    restart: unless-stopped
    env_file:
      - config/{camera_tag}.env
    environment:
      INFLUXDB_HOST: influxdb
      INFLUXDB_PORT: "8086"
      PICTURES_DIR: /pictures
      IMAGE_BASE_URL: ${{IMAGE_BASE_URL:-http://localhost:8080}}
    volumes:
      - type: bind
        source: ${{PICTURES_HOST_DIR:-${{HOME}}/Pictures}}
        target: /pictures
        bind: {{create_host_path: false}}

"""
        lines = text.splitlines(keepends=True)
        start = next(i for i, line in enumerate(lines) if line.rstrip() == "services:")
        after = next((i for i in range(start + 1, len(lines)) if lines[i][:1].isalpha()), len(lines))
        if after == len(lines) and lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        text = "".join(lines[:after]) + ("" if after == len(lines) or lines[after - 1].strip() == "" else "\n") + block + "".join(lines[after:])
        if service_name not in yaml.safe_load(text).get("services", {}):
            return jsonify({"error": "could not place the new service in the compose file"}), 500
        compose_file.write_text(text)

        return jsonify({"success": True, "service": service_name})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


SCORE_CONFIG = Path(__file__).parent.parent / "sunset_code" / "helpers" / "hsv_score.json"


@app.route("/api/scoring-config")
def get_scoring_config():
    """Every number in the HSV score (sunset_code/helpers/hsv_score.json, mounted live at /app/sunset_code)."""
    try:
        return Response(SCORE_CONFIG.read_text(), mimetype="application/json")
    except OSError as e:
        return jsonify({"error": str(e)}), 404


@app.route("/api/minutes")
def get_minutes():
    """One local day's minute-by-minute scores around sunset/sunrise (sunset_code/helpers/minute_frames.py)."""
    try:
        day = local_tz.localize(datetime.strptime(request.args.get("date", ""), "%Y-%m-%d"))
    except ValueError:
        return jsonify({"error": "date must look like 2026-10-27"}), 400
    start, end = (d.astimezone(pytz.utc).strftime("%Y-%m-%dT%H:%M:%SZ") for d in (day, day + timedelta(days=1)))
    rows = client.query("SELECT * FROM sunset_minutes WHERE camera = $camera AND time >= $start AND time < $end",
                        bind_params={"camera": request.args.get("camera", ""), "start": start, "end": end}).get_points()
    return jsonify(list(rows))


@app.route("/api/hist")
def get_hist():
    """A capture's sky histograms (hue / saturation / value shares), stored by the pipeline in sunset_hist."""
    found = list(client.query("SELECT hist FROM sunset_hist WHERE camera = $camera AND time = $ts",
                              bind_params={"camera": request.args.get("camera", ""), "ts": request.args.get("ts", "")}).get_points())
    if not found:
        return jsonify({"error": "no stored histogram (scored before they were stored)"}), 404
    return Response(found[0]["hist"], mimetype="application/json")


if __name__ == "__main__":
    threading.Thread(target=prune_thumbs_daily, daemon=True).start()
    from waitress import serve  # a production server; Flask's own is for development
    serve(app, host="0.0.0.0", port=8502, threads=8)
