"""Benchmark vision models on the sunset type: each model reads the best lit shot of labelled days (v3 labels,
clean days only: 3 of 3 or a sure ruling), same prompt as skytype.py's outcome read, no cloud hint.
Runs inside the ai-analysis container (InfluxDB + Ollama on the compose network).

    python bench_vision.py <labels.csv> <out.jsonl> <model> [<model> ...] [--days N] [--width 896]
Resumable: (model, camera, day) already in out.jsonl are skipped.
"""
import argparse
import csv
import json
import os
import random
import time
from collections import Counter, defaultdict
from datetime import date

import requests
from influxdb import InfluxDBClient

from ai_analysis import sky, skytype, store

QUOTA = {"canvas": 35, "clear": 20, "breakup": 20, "grey": 15, "haze": 10}


def pick_days(labels_path, n):
    rows = [r for r in csv.DictReader(open(labels_path))
            if r["how"] in ("3 of 3", "ruling (high)") and r["camera"] != "wcax_tower_sunrise" and r["bucket"] in QUOTA]
    random.seed(5)
    random.shuffle(rows)
    scale = n / sum(QUOTA.values())
    out, have = [], Counter()
    for r in rows:
        if have[r["bucket"]] < round(QUOTA[r["bucket"]] * scale):
            out.append(r)
            have[r["bucket"]] += 1
    return out


def ask(model, image_bytes, width, url):
    # skytype.ask with the model swapped in (sky.MODEL is read at call time)
    sky.MODEL = model
    return skytype.ask(image_bytes, " around sunset", url, "sunset", width)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labels"); ap.add_argument("out"); ap.add_argument("models", nargs="+")
    ap.add_argument("--days", type=int, default=100); ap.add_argument("--width", type=int, default=skytype.OUTCOME_WIDTH)
    args = ap.parse_args()
    url = os.environ["OLLAMA_URL"]
    skytype.OLLAMA_TIMEOUT = 900  # a benchmark on a shared CPU: slow is fine, an answer is what counts
    c = InfluxDBClient(host="influxdb", port=8086, database="sunset_images")
    days = pick_days(args.labels, args.days)
    done = set()
    if os.path.exists(args.out):
        for line in open(args.out):
            r = json.loads(line)
            if not r.get("err"):
                done.add((r["model"], r["camera"], r["day"]))
    images = {}
    for model in args.models:
        for r in days:
            key = (model, r["camera"], r["day"])
            if key in done:
                continue
            if (r["camera"], r["day"]) not in images:
                d0 = date.fromisoformat(r["day"])
                pts = store.captures(c, r["camera"], since=d0, before=date.fromordinal(d0.toordinal() + 1))
                best = skytype.best_window_shot(pts)
                images[(r["camera"], r["day"])] = store.image_bytes(best) if best else None
            img = images[(r["camera"], r["day"])]
            if img is None:
                continue
            t = time.time()
            try:
                a = ask(model, img, args.width, url)
                typ, err = a.get("sky_type"), None
            except (requests.RequestException, ValueError, KeyError) as e:
                typ, err = None, str(e)[:120]
            rec = {"model": model, "camera": r["camera"], "day": r["day"], "label": r["type"], "bucket": r["bucket"],
                   "read": typ, "read_bucket": skytype.BUCKET.get(typ), "secs": round(time.time() - t, 1), "err": err}
            with open(args.out, "a") as f:
                f.write(json.dumps(rec) + "\n")
            print(json.dumps(rec), flush=True)


if __name__ == "__main__":
    main()
