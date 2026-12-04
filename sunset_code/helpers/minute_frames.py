import os
import shutil
from datetime import datetime, timezone
from influxdb import InfluxDBClient
from sunset_code.helpers.get_photo import get_photo
from sunset_code.helpers.sunset_process import rank_sunset
from sunset_code.helpers.helpers import influxdb_push

# Every minute from 15 min before sunset (or sunrise) to 30 min after, a frame is grabbed and scored.
# Every score is saved (sunset_minutes measurement) so the night can be plotted. Only the best picture
# is kept: if a minute frame beats every normal capture in the window, it is saved as the "best frame".
WINDOW_START = -15
WINDOW_END = 30


def in_window(minutes):
    return WINDOW_START <= minutes <= WINDOW_END


def minute_times(intervals, target_epoch):

    """ One entry per minute in the window ("m-14", "m+12", ...), skipping minutes that already have
    a normal capture (15m pre, 5m pre, sunset, 5m post, 15m post, 30m post). """

    taken = list(intervals.values())

    minutes = {}
    for m in range(WINDOW_START, WINDOW_END + 1):
        epoch_time = target_epoch + (60 * m)
        if epoch_time not in taken:
            minutes[f"m{m:+d}"] = epoch_time

    return minutes


def minute_capture(photo_interval, epoch_time, minutes, youtube_url, camera_tag, best):

    """ Grab one minute frame, score it, save the score. The picture (13_minute_check) is deleted
    after scoring, unless it is the best so far, then it is copied to 13_best_frame first. """

    photo_filename = None
    try:
        frame, photo_filename = get_photo("13_minute_check", youtube_url, camera_tag)
        if photo_filename is None:
            print(f"[{photo_interval}] No frame, skipped.")
            return

        score, fields, hist = rank_sunset(photo_filename, camera_tag)
        minute_push(camera_tag, epoch_time, minutes, score, fields)
        check_best(best, photo_interval, epoch_time, minutes, score, fields, hist, photo_filename)
        print(f"[{photo_interval}] Score: {score}")

    except Exception as e:
        print(f"[{photo_interval}] ERROR: {e}")

    if photo_filename and os.path.exists(photo_filename):
        os.remove(photo_filename)


def minute_push(camera_tag, time_epoch, minutes, score, fields):

    """ Save one minute's score and colour breakdown (no picture) to the sunset_minutes measurement. """

    influxdb_host = os.environ.get("INFLUXDB_HOST", "localhost")
    influxdb_port = int(os.environ.get("INFLUXDB_PORT", 8086))
    client = InfluxDBClient(host=influxdb_host, port=influxdb_port, database="sunset_images")

    point = [
        {
            "measurement": "sunset_minutes",
            "tags": {
                "camera": camera_tag,
            },
            "time": datetime.fromtimestamp(time_epoch, tz=timezone.utc).isoformat(),
            "fields": {
                "score": float(score),
                "minutes": float(minutes),
                **fields,
            }
        }
    ]

    try:
        client.write_points(point)
    except Exception as e:
        print(f"[ERROR] Could not write minute score to InfluxDB: {e}")


def check_best(best, label, time_epoch, minutes, score, fields, hist, photo_filename):

    """ Keep `best` up to date. A minute frame that wins has its picture copied to 13_best_frame,
    overwriting the last one, so there is only one best-frame picture a night. A normal capture that
    wins needs no copy: its picture is already saved. """

    if score <= best["score"]:
        return

    best.update(label=label, epoch=time_epoch, minutes=minutes, score=score, fields=fields, hist=hist)

    if label.startswith("m"):
        best["file"] = photo_filename.replace("13_minute_check", "13_best_frame")
        shutil.copyfile(photo_filename, best["file"])


def save_best_frame(best, camera_tag):

    """ End of the night. If a minute frame was the best, save it as a normal capture named after
    when it was taken (e.g. 13_12m_post_best), so it gets weather and shows on the dashboard.
    If a normal capture was the best, nothing is saved: that picture is already there. """

    best_file = best.get("file")
    if best_file is None:
        print("[best frame] No minute frame beat the normal captures, no best frame saved.")
        return

    if not best["label"].startswith("m"):
        os.remove(best_file)
        print(f"[best frame] {best['label']} was the best ({best['score']}), no best frame saved.")
        return

    minutes = best["minutes"]
    label = f"13_{abs(minutes)}m_{'pre' if minutes < 0 else 'post'}_best"
    photo_filename = best_file.replace("13_best_frame", label)
    os.replace(best_file, photo_filename)

    influxdb_push(photo_filename, best["epoch"], label, camera_tag, best["score"], fields=best["fields"], hist=best["hist"])
    print(f"[best frame] {label} | Score: {best['score']}")
