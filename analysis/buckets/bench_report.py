"""Score bench_vision.py runs against the labels: bucket accuracy, per-bucket recall, confusions, speed.

    python analysis/buckets/bench_report.py run1.jsonl [run2.jsonl ...]   # each file: one model / width
"""
import json
import sys
from collections import Counter, defaultdict
from statistics import median

BUCKETS = ["clear", "canvas", "breakup", "grey", "haze", "puffy"]


def main(paths):
    runs = {}
    for path in paths:
        for line in open(path):
            r = json.loads(line)
            if not r.get("err") and r.get("read"):
                runs.setdefault(f"{r['model']} {path.split('/')[-1]}", {})[(r["camera"], r["day"])] = r
    common = set.intersection(*(set(v) for v in runs.values())) if runs else set()
    print(f"days read by every run: {len(common)}")
    for name, rows in runs.items():
        for label, keys in (("all its days", rows.keys()), ("common days", common)):
            rs = [rows[k] for k in keys]
            if not rs:
                continue
            acc = sum(r["read_bucket"] == r["bucket"] for r in rs) / len(rs)
            rec = " ".join(f"{b} {sum(r['read_bucket'] == b for r in rs if r['bucket'] == b)}/{sum(r['bucket'] == b for r in rs)}"
                           for b in BUCKETS if any(r["bucket"] == b for r in rs))
            print(f"{name:34s} {label:13s} n {len(rs):3d}  acc {acc:.2f}  recall {rec}  median {median(r['secs'] for r in rs):.0f}s")
        conf = Counter((r["bucket"], r["read_bucket"]) for r in rows.values() if r["read_bucket"] != r["bucket"])
        print(f"    misses: {conf.most_common(6)}")


if __name__ == "__main__":
    main(sys.argv[1:])
