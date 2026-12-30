"""Fit the live bucket forecast (ai_analysis/buckets.py) and write ai_analysis/bucket_model.json.

Training rows are built exactly as predict.py builds them live: the stored fields on each day's 2h / 1h shot, the
shot's score as a percentile of the camera's *earlier* daily bests, the day's 1h sky read (skytype.py, vision model)
for the 1h shot. Target: the day's best sunset-window score as a percentile of the earlier daily bests (what
predicted_pct means); bucket: analysis/buckets/sky_tags.csv.

Variants, best first in the file: "buckets+sky" (1h shot, needs the vision model's read; only fitted once at least
MIN_SKY days have one) and "buckets" (2h and 1h). Prints the leave-one-month-out check next to the live forecast.

    python analysis/buckets/train_live.py [--export analysis_export/sunset_images.json]
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ai_analysis import buckets, predict, store  # noqa: E402

TAGS = Path(__file__).with_name("sky_tags.csv")
MIN_SKY = 300
MIN_BUCKET_ROWS = 40
BASE = buckets.WX + buckets.PATH + buckets.GOES + buckets.OBS + buckets.SHOT + buckets.FAN + \
    ["season_s", "season_c", "score_pct"] + [f"cam_{c}" for c in buckets.CAMS]


def load_points(export):
    s = json.loads(Path(export).read_text())["results"][0]["series"][0]
    cols = s["columns"]
    pts = [dict(zip(cols, v)) for v in s["values"]]
    return [p for p in pts if not str(p.get("label") or "").startswith(("11_", "12_"))]  # old ranked points: exports made before 2026-12-29 still hold them


def load_mine():
    path = ROOT / "analysis_export" / "my_rank.json"
    if not path.exists():
        return {}
    s = json.loads(path.read_text())["results"][0]["series"][0]
    return {(r["camera"], r["date"]): r["score"] for r in (dict(zip(s["columns"], v)) for v in s["values"])}


def load_zooms():
    """{camera: {date: offset}}: store.ZOOMED_DAYS plus the admin's day_zoom rows (analysis_export/day_zoom.json)."""
    out = {c: dict(d) for c, d in store.ZOOMED_DAYS.items()}
    path = ROOT / "analysis_export" / "day_zoom.json"
    series = json.loads(path.read_text())["results"][0].get("series", []) if path.exists() else []
    for s in series:
        for r in (dict(zip(s["columns"], v)) for v in s["values"]):
            out.setdefault(r["camera"], {})[r["time"][:10]] = int(r["zoom"])
    return out


def rows(points, tags_path=None):
    tags = {(r["camera"], r["day"]): r for r in csv.DictReader(open(tags_path or TAGS))}
    mine = load_mine()
    all_zooms = load_zooms()
    out = {h: [] for h in ("01_2h_pre", "02_1h_pre")}
    by_cam = {}
    for p in points:
        by_cam.setdefault(p["camera"], []).append(p)
    for camera, pts in by_cam.items():
        zooms = all_zooms.get(camera, {})
        bests = predict.daily_bests(pts, zooms)
        for day, day_points in store.by_day(pts).items():
            history = sorted(v for d, v in bests.items() if d < day)
            tag = tags.get((camera, str(day)))
            if len(history) < predict.MIN_DAYS or day not in bests or not tag or tag["bucket"] not in buckets.BUCKETS:
                continue
            y = 100 * predict.percentile(history, bests[day])
            one_h = next((p for p in day_points if predict.label_of(p) == "02_1h_pre"), None)
            for p in day_points:
                h = predict.label_of(p)
                if h not in out:
                    continue
                shot = 0 if store.exclusion(p) else store.zoomed_score(p, zooms.get(str(day), 0))
                x = buckets.features(p, camera, 100 * predict.percentile(history, shot),
                                     one_h if h == "02_1h_pre" else None)
                out[h].append(dict(x=x, y=y, bucket=tag["bucket"], beauty=float(tag.get("beauty") or "nan"),
                                   mine=mine.get((camera, str(day))), live=p.get("predicted_pct"),
                                   month=str(day)[:7], day=str(day), camera=camera))
    return out


def fit(X, y, b):
    clf = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, l2_regularization=1.0,
                                         random_state=0).fit(X, b)
    regs = {}
    for k in buckets.BUCKETS:
        sel = b == k
        if sel.sum() >= MIN_BUCKET_ROWS:
            regs[k] = HistGradientBoostingRegressor(max_depth=2, learning_rate=0.05, max_iter=100,
                                                    l2_regularization=2.0, random_state=0).fit(X[sel], y[sel])
        else:
            regs[k] = float(y[sel].mean()) if sel.any() else float(y.mean())
    return clf, regs


def predict_sk(clf, regs, X):
    p = clf.predict_proba(X)
    exp = np.column_stack([regs[k].predict(X) if not isinstance(regs[k], float) else np.full(len(X), regs[k])
                           for k in clf.classes_])
    return (p * exp).sum(axis=1), p


def export_tree(pred):
    nodes = pred.nodes
    return [[-1, 0, 0, 0, 0, float(n["value"])] if n["is_leaf"] else
            [int(n["feature_idx"]), float(n["num_threshold"]), int(n["missing_go_to_left"]), int(n["left"]),
             int(n["right"]), 0] for n in nodes]


def export(clf, regs, feats):
    base = np.ravel(clf._baseline_prediction)
    classes = list(clf.classes_)
    trees = [[export_tree(it[k]) for it in clf._predictors] for k in range(len(classes))]
    out_regs = {}
    for k, r in regs.items():
        out_regs[k] = {"mean": r} if isinstance(r, float) else {
            "baseline": float(np.ravel(r._baseline_prediction)[0]), "trees": [export_tree(it[0]) for it in r._predictors]}
    for k in buckets.BUCKETS:
        out_regs.setdefault(k, {"mean": 50.0})
    return {"features": feats, "classifier": {"classes": classes, "baseline": [float(v) for v in base], "trees": trees},
            "regressors": out_regs}


def score(y, p):
    ok = ~np.isnan(y) & ~np.isnan(p)
    if ok.sum() < 30:
        return "  -  "
    top = y[ok] >= np.percentile(y[ok], 75)
    return f"rho {spearmanr(y[ok], p[ok])[0]:.3f} AUC {roc_auc_score(top, p[ok]):.3f} (n {ok.sum()})"


def lomo(R, feats):
    X = np.array([[r["x"][f] for f in feats] for r in R], dtype=float)
    y, b, m = np.array([r["y"] for r in R]), np.array([r["bucket"] for r in R]), np.array([r["month"] for r in R])
    pred = np.full(len(R), np.nan)
    for month in np.unique(m):
        tr, te = m != month, m == month
        clf, regs = fit(X[tr], y[tr], b[tr])
        pred[te] = predict_sk(clf, regs, X[te])[0]
    return pred


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", default=str(ROOT / "analysis_export" / "sunset_images.json"))
    ap.add_argument("--out", default=str(buckets.MODEL_FILE))
    ap.add_argument("--no-cv", action="store_true")
    ap.add_argument("--tags", default=str(TAGS), help="sky tag CSV for the target bucket (default sky_tags.csv)")
    args = ap.parse_args()
    data = rows(load_points(args.export), args.tags)
    variants = []
    sky_rows = [r for r in data["02_1h_pre"] if r["x"]["a_cover"] == r["x"]["a_cover"]]
    plan = []
    if len(sky_rows) >= MIN_SKY:
        plan.append(("buckets+sky", ["a_cover"], {"02_1h_pre": sky_rows}, BASE + buckets.SKY))
    else:
        print(f"buckets+sky: only {len(sky_rows)} 1h shots have a vision sky read (need {MIN_SKY}); not fitted")
    plan.append(("buckets", [], data, BASE))
    trained_through = max(r["day"] for R in data.values() for r in R)
    for name, requires, by_h, feats in plan:
        horizons = {}
        for h, R in by_h.items():
            X = np.array([[r["x"][f] for f in feats] for r in R], dtype=float)
            y, b = np.array([r["y"] for r in R]), np.array([r["bucket"] for r in R])
            if not args.no_cv:
                p = lomo(R, feats)
                live = np.array([np.nan if r["live"] is None else r["live"] for r in R], dtype=float)
                for target in ("y", "beauty", "mine"):
                    t = np.array([np.nan if r[target] is None else r[target] for r in R], dtype=float)
                    print(f"{name:12s} {h} vs {target:6s}  model: {score(t, p)}   live: {score(t, live)}")
            clf, regs = fit(X, y, b)
            spec = export(clf, regs, feats)
            # The plain-Python evaluator must give what scikit-learn gives.
            sk = predict_sk(clf, regs, X)[0]
            mine = np.array([100 * buckets.forecast(spec, r["x"])[0] for r in R])
            assert np.allclose(np.clip(sk, 0, 100), mine, atol=1e-6), np.abs(np.clip(sk, 0, 100) - mine).max()
            horizons[h] = spec
            print(f"{name:12s} {h}: {len(R)} days, exported and checked")
        variants.append({"name": name, "requires": requires, "horizons": horizons})
    Path(args.out).write_text(json.dumps({"trained_through": trained_through, "buckets": buckets.BUCKETS,
                                          "variants": variants}, separators=(",", ":")))
    print(f"wrote {args.out} ({Path(args.out).stat().st_size // 1024} KB), trained through {trained_through}")


if __name__ == "__main__":
    main()
