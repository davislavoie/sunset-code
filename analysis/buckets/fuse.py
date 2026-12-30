"""Leave-one-month-out check of the combined sunset-type classifier (ai_analysis/skyfuse.py) against reference
labels, and the fit that ships it.

    python analysis/buckets/fuse.py --labels analysis/buckets/sky_tags_v3.csv [--ablate] [--drop forecast]
    python analysis/buckets/fuse.py --labels ... --write      # fit on all labelled days -> ai_analysis/skytype_model.json

Rows are built by skyfuse.day_features, exactly as live; photo texture comes from the imgfeat.py cache.
The classes are sky types (skyfuse.classify sums them into buckets). Reports bucket accuracy and per-bucket recall,
next to the vision model's own outcome read on the days it has one.
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from ai_analysis import skyfuse, skytype, store  # noqa: E402
from train_live import export_tree  # noqa: E402

IMGFEAT = ROOT / "analysis_export" / "buckets" / "v3" / "imgfeat.json"
PARAMS = dict(max_depth=3, learning_rate=0.03, max_iter=400, l2_regularization=1.0, random_state=0)


def load_points():
    s = json.loads((ROOT / "analysis_export" / "sunset_images.json").read_text())["results"][0]["series"][0]
    return [p for p in (dict(zip(s["columns"], v)) for v in s["values"]) if not str(p.get("label") or "").startswith(("11_", "12_"))]  # old ranked points: exports made before 2026-12-29 still hold them


def day_rows(points):
    """{(camera, day): (features, best lit shot)}"""
    cache = json.loads(IMGFEAT.read_text()) if IMGFEAT.exists() else {}
    rows = {}
    for camera in sorted({p["camera"] for p in points}):
        for day, dp in store.by_day([p for p in points if p["camera"] == camera]).items():
            x, d = skyfuse.day_features(camera, day, dp, lambda p: cache.get(p.get("url"), {}))
            if x:
                rows[(camera, str(day))] = (x, d)
    return rows


def groups(names):
    pick = lambda pre: [n for n in names if n.startswith(pre)]  # noqa: E731
    return {"goes": pick("goes_"), "metar": [n for n in names if n in skyfuse.METAR],
            "forecast": [n for n in names if n in skyfuse.FORECAST],
            "hsv": [n for n in names if n in skyfuse.HSV or n.startswith("sunset_") or n == "window_max_score"],
            "vision": pick("02_1h_") + pick("04_30m") + pick("05_15m") + pick("vis1h_"), "texture": pick("tx_")}


V3 = ROOT / "analysis_export" / "buckets" / "v3"


def soft_votes():
    """{(camera, day): {type: weight}} from every tagging pass: the three v3 votes (1 each), the Opus ruling (2),
    the v2 label (1). Days are normalised to weight 1."""
    out = {}

    def add(img, t, w):
        if t in skytype.TYPES:
            cam, day = img[:-4].split("__")
            out.setdefault((cam, day), Counter())[t] += w
    for f in (V3 / "votes").glob("*.jsonl"):
        for line in f.read_text().splitlines():
            v = json.loads(line)
            add(v["img"], v.get("type"), 1)
    for f in (V3 / "rulings").glob("*.jsonl"):
        for line in f.read_text().splitlines():
            v = json.loads(line)
            add(v["img"], v.get("type"), 2)
    for r in csv.DictReader(open(Path(__file__).with_name("sky_tags_v2.csv"))):
        add(f"{r['camera']}__{r['day']}.jpg", r["type_c"], 1)
    return {k: {t: w / sum(c.values()) for t, w in c.items()} for k, c in out.items()}


def weights(t):
    """Balanced by bucket, so the rare buckets count; types inside a bucket keep their natural shares."""
    b = np.array([skytype.BUCKET[v] for v in t])
    count = Counter(b)
    return np.array([len(b) / (len(count) * count[v]) for v in b])


def fit(X, t, soft=None):
    """soft: per row {type: weight}; each row is then repeated once per voted type with that weight."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    if soft is None:
        return HistGradientBoostingClassifier(**PARAMS).fit(X, t, sample_weight=weights(t))
    rows, ts, ws = [], [], []
    for i, votes in enumerate(soft):
        for typ, w in votes.items():
            rows.append(i), ts.append(typ), ws.append(w)
    ts = np.array(ts)
    return HistGradientBoostingClassifier(**PARAMS).fit(X[rows], ts, sample_weight=np.array(ws) * weights(ts))


def to_buckets(clf, X):
    p = clf.predict_proba(X)
    by = {}
    for k, c in enumerate(clf.classes_):
        by.setdefault(skytype.BUCKET[c], np.zeros(len(X)))
        by[skytype.BUCKET[c]] = by[skytype.BUCKET[c]] + p[:, k]
    names = list(by)
    return np.array(names, dtype=object)[np.argmax(np.column_stack([by[n] for n in names]), axis=1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", required=True)
    ap.add_argument("--ablate", action="store_true", help="also each source alone and all-but-each (slow)")
    ap.add_argument("--drop", default="forecast", help="comma-separated source groups to leave out of the model")
    ap.add_argument("--params", default="{}", help="JSON overrides of the gradient boosting settings")
    ap.add_argument("--soft", action="store_true", help="train on every tagging pass's vote, weighted (analysis_export/buckets/v3)")
    ap.add_argument("--write", action="store_true", help="fit on every labelled day and write skytype_model.json")
    args = ap.parse_args()
    PARAMS.update(json.loads(args.params))
    label_rows = {(r["camera"], r["day"]): r for r in csv.DictReader(open(args.labels))}
    labels = {k: r.get("type") or r["type_c"] for k, r in label_rows.items()}
    rows = day_rows(load_points())
    keys = [k for k in rows if skytype.BUCKET.get(labels.get(k)) in skytype.BUCKETS]
    names = list(rows[keys[0]][0])
    g = groups(names)
    drop = {n for grp in args.drop.split(",") if grp for n in g.get(grp, [])}
    feats = [n for n in names if n not in drop]
    X = np.array([[rows[k][0][n] for n in names] for k in keys])
    t = np.array([labels[k] for k in keys])
    y = np.array([skytype.BUCKET[v] for v in t])
    months = np.array([k[1][:7] for k in keys])
    soft = None
    if args.soft:
        sv = soft_votes()
        soft = np.array([sv.get(k, {labels[k]: 1.0}) for k in keys], dtype=object)
    clean = np.array([r.get("how", "3 of 3") in ("3 of 3", "ruling (high)") for r in
                      (next((x for x in [label_rows.get(k)] if x), {}) for k in keys)])

    def lomo(cols):
        idx = [names.index(c) for c in cols]
        pred = np.empty(len(y), dtype=object)
        for mo in np.unique(months):
            tr = months != mo
            pred[~tr] = to_buckets(fit(X[tr][:, idx], t[tr], None if soft is None else soft[tr]), X[~tr][:, idx])
        return pred

    def report(name, pred, mask=None):
        mask = np.ones(len(y), bool) if mask is None else mask & np.array([p is not None for p in pred])
        rec = " ".join(f"{b} {np.mean(pred[mask & (y == b)] == b):.2f}" for b in skytype.BUCKETS if (mask & (y == b)).any())
        print(f"{name:32s} acc {np.mean(pred[mask] == y[mask]):.3f} (n {mask.sum()})  recall: {rec}")

    print("label counts:", dict(Counter(y)))
    vis = np.array([skytype.BUCKET.get(rows[k][1].get("sky_type_vision") or (
        rows[k][1].get("sky_type") if (rows[k][1].get("sky_type_model") or "").startswith("qwen") else None)) for k in keys],
        dtype=object)
    has_vis = np.array([v is not None for v in vis])
    report("vision outcome read alone", vis, has_vis)
    full = lomo(feats)
    report(f"combined (without {args.drop or '-'})", full)
    report("  same days as the vision read", full, has_vis)
    report("  clean days (3/3 or sure ruling)", full, clean)
    for cam in skyfuse.CAMS:
        report(f"  {cam}", full, np.array([k[0] == cam for k in keys]))
    print("confusions:", Counter((a, b) for a, b in zip(y, full) if a != b).most_common(8))
    if args.ablate:
        base = [n for n in names if n.startswith(("cam_", "season_"))]
        for gname, cols in g.items():
            report(f"only {gname}", lomo(cols + base))
        for gname, cols in g.items():
            report(f"all but {gname}", lomo([n for n in feats if n not in cols]))
    if args.write:
        idx = [names.index(c) for c in feats]
        clf = fit(X[:, idx], t, soft)
        classes = list(clf.classes_)
        model = {"features": feats, "trained_days": len(keys), "labels": Path(args.labels).name,
                 "classifier": {"classes": classes, "baseline": [float(v) for v in np.ravel(clf._baseline_prediction)],
                                "trees": [[export_tree(it[k]) for it in clf._predictors] for k in range(len(classes))]}}
        # The plain-Python evaluator must agree with scikit-learn.
        sk = to_buckets(clf, X[:, idx])
        mine = np.array([skyfuse.classify(model, dict(zip(names, row)))[0] for row in X], dtype=object)
        assert (sk == mine).mean() > 0.995, (sk == mine).mean()
        skyfuse.MODEL_FILE.write_text(json.dumps(model, separators=(",", ":")))
        print(f"wrote {skyfuse.MODEL_FILE} ({skyfuse.MODEL_FILE.stat().st_size // 1024} KB) from {len(keys)} days")


if __name__ == "__main__":
    main()
