"""How well can the sky at the 1h-before shot be typed from every source, against the v3 votes' type_a?
Compared with the vision model's own 1h read (skytype.py), which feeds the bucket forecast.

    python analysis/buckets/fuse1h.py
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from ai_analysis import skyfeat, skyfuse, skytype, store  # noqa: E402
from fuse import IMGFEAT, V3, fit, load_points, to_buckets  # noqa: E402


def votes_a():
    out = {}
    for f in (V3 / "votes").glob("*.jsonl"):
        for line in f.read_text().splitlines():
            v = json.loads(line)
            if v.get("type_a") in skytype.TYPES:
                cam, day = v["img"][:-4].split("__")
                out.setdefault((cam, day), Counter())[v["type_a"]] += 1
    return out


def features(p, tx, camera, day):
    x = {k: skyfuse.num(p.get(k)) for k in skyfuse.GOES + ["obs_cloud", "obs_ceiling_ft", "obs_visibility_mi", "obs_rh"]}
    x.update(skyfuse.metar(p))
    x.update({k: skyfuse.num(p.get(k)) for k in skyfuse.HSV + skyfuse.SKY + ["horizon_lift"]})
    x.update({f"tx_{k}": skyfuse.num(tx.get(k)) for k in skyfeat.NAMES})
    x["season_s"], x["season_c"] = np.sin(2 * np.pi * day.month / 12), np.cos(2 * np.pi * day.month / 12)
    for c in skyfuse.CAMS:
        x[f"cam_{c}"] = float(camera == c)
    return x


def main():
    cache = json.loads(IMGFEAT.read_text())
    va = votes_a()
    rows, soft, vis, keys = [], [], [], []
    for camera in skyfuse.CAMS[:3]:  # sunset cameras: the sunrise camera's 1h shot is dark
        pts = [p for p in load_points() if p["camera"] == camera]
        for day, dp in store.by_day(pts).items():
            one_h = next((p for p in dp if p["label"].startswith("02_1h_pre")), None)
            v = va.get((camera, str(day)))
            if not one_h or not v:
                continue
            top, n = v.most_common(1)[0]
            if skytype.BUCKET[top] not in skytype.BUCKETS:
                continue
            rows.append(features(one_h, cache.get(one_h["url"], {}), camera, day))
            soft.append({t: c / sum(v.values()) for t, c in v.items() if skytype.BUCKET[t] in skytype.BUCKETS})
            vis.append(skytype.BUCKET.get(one_h.get("sky_type")) if (one_h.get("sky_type_model") or "").startswith("qwen") else None)
            keys.append((camera, str(day), top, n))
    names = list(rows[0])
    X = np.array([[r[n] for n in names] for r in rows])
    y = np.array([skytype.BUCKET[k[2]] for k in keys])
    t = np.array([k[2] for k in keys])
    soft = np.array(soft, dtype=object)
    months = np.array([k[1][:7] for k in keys])
    unanimous = np.array([k[3] == 3 for k in keys])
    pred = np.empty(len(y), dtype=object)
    oof = {}
    for mo in np.unique(months):
        tr = months != mo
        clf = fit(X[tr], t[tr], soft[tr])
        pred[~tr] = to_buckets(clf, X[~tr])
        pr = clf.predict_proba(X[~tr])
        for i, k in zip(np.where(~tr)[0], range(pr.shape[0])):
            by = Counter()
            for c, v in zip(clf.classes_, pr[k]):
                by[skytype.BUCKET[c]] += float(v)
            oof[f"{keys[i][0]}|{keys[i][1]}"] = dict(by)
    (V3 / "sky1h_oof.json").write_text(json.dumps(oof))
    vis = np.array(vis, dtype=object)
    hv = np.array([v is not None for v in vis])
    print("1h labels:", dict(Counter(y)), f"(3 of 3 on type: {unanimous.mean():.2f})")
    for name, p, m in (("vision 1h read alone", vis, hv), ("combined, same days", pred, hv), ("combined, all", pred, np.ones(len(y), bool)),
                       ("combined, unanimous days", pred, unanimous)):
        rec = " ".join(f"{b} {np.mean(p[m & (y == b)] == b):.2f}" for b in skytype.BUCKETS if (m & (y == b)).any())
        print(f"{name:26s} acc {np.mean(p[m] == y[m]):.3f} (n {m.sum()})  {rec}")


if __name__ == "__main__":
    main()
