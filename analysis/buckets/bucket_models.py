"""Bucket-first sunset forecast vs direct regression, leave-one-month-out.

Inputs: the Haiku sky tags (analysis_export/buckets/tags/*.jsonl, see TAGGING.md), the stored fields on each
day's 2h-pre / 1h-pre capture, and (if present) the 3-line ICON fan (analysis_export/buckets/fan.csv).

Target: the day's best sunset-window HSV score as a percentile within its camera (y_pct). Also scored against
the tagger's own beauty rating and against My ranking where it exists, so no single rating is "gospel".

    python analysis/buckets/bucket_models.py         # prints tables, writes analysis_export/buckets/eval_*.csv
"""
import glob
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import data  # noqa: E402

warnings.filterwarnings("ignore")
OUT = data.EXPORT / "buckets"

# Sky types grouped into buckets that behave alike (TAGGING.md has the definitions).
BUCKET = {"bluebird": "clear", "cirrus": "canvas", "mid_broken": "canvas", "cumulus": "puffy", "towering": "puffy",
          "breakup": "breakup", "overcast": "grey", "precip": "grey", "haze": "haze", "unusable": None}
BUCKETS = ["clear", "canvas", "puffy", "breakup", "grey", "haze"]

WX = ["cloud_cover_low", "cloud_cover_mid", "cloud_cover_high", "cloud_cover_total", "relative_humidity_2m",
      "dew_point_2m", "temperature_2m", "visibility", "precipitation_probability", "precipitation"]
PATH = [f"path{km}_{m}cloud_cover_{lay}" for km in (13, 40, 80) for m in ("", "icon_") for lay in ("low", "mid", "high")]
GOES = [f"goes_{k}" for k in ("fan", "over", "near", "far", "low_over", "low_near", "low_far", "mid_over", "mid_near",
                              "mid_far", "high_over", "high_near", "high_far", "top_near", "top_far", "cod_far")]
OBS = ["obs_cover", "obs_ceiling_ft", "obs_visibility_mi", "obs_rh"]
SHOT = ["score", "contrast", "hue_spread", "lit_contrast"]


def tags():
    # First pass (Haiku, every day), then a second look (Sonnet) at the days whose tag clashed with the score
    # and Bolton's "haze" days (often a smudged lens): the review wins.
    files = sorted(glob.glob(str(OUT / "tags" / "*.jsonl"))) + sorted(glob.glob(str(OUT / "review" / "*.jsonl")))
    t = pd.DataFrame([json.loads(line) for f in files for line in open(f) if line.strip()]).drop_duplicates("img", keep="last")
    t[["camera", "day"]] = t.img.str.replace(".jpg", "", regex=False).str.split("__", expand=True)
    t["day"] = pd.to_datetime(t.day).dt.date
    t["bucket"] = t.type_c.map(BUCKET)
    t["bucket_a"] = t.type_a.map(BUCKET)
    return t


def my_rank():
    s = json.loads((data.EXPORT / "my_rank.json").read_text())["results"][0]["series"][0]
    r = pd.DataFrame(s["values"], columns=s["columns"])
    r["day"] = pd.to_datetime(r.date).dt.date
    return r[["camera", "day", "score"]].rename(columns={"score": "mine"}).drop_duplicates(["camera", "day"])


def table(label):
    cap = data.captures()
    d = data.days(cap)[["camera", "day", "y", "month"]]
    d["y_pct"] = d.groupby("camera").y.rank(pct=True) * 100
    at = cap[cap.label == label].copy()
    at["obs_cover"] = pd.to_numeric(at.get("obs_cover"), errors="coerce")
    # The shot's own HSV score as a percentile of its camera's day-bests (what the camera sees now).
    at = at.merge(d[["camera", "day", "y"]], on=["camera", "day"], how="left")
    at["score"] = [(d.loc[d.camera == c, "y"] < s).mean() * 100 for c, s in zip(at.camera, at.score)]
    cols = [c for c in WX + PATH + GOES + OBS + SHOT + ["predicted_pct"] if c in at]
    x = at[["camera", "day"] + cols]
    t = d.merge(x, on=["camera", "day"], how="inner").merge(tags(), on=["camera", "day"], how="inner")
    t = t.merge(my_rank(), on=["camera", "day"], how="left")
    fan = OUT / "fan.csv"
    if fan.exists():
        f = pd.read_csv(fan)
        f["day"] = pd.to_datetime(f.day).dt.date
        t = t.merge(f, on=["camera", "day"], how="left")
    doy = pd.to_datetime(t.day).dt.dayofyear
    t["season_s"], t["season_c"] = np.sin(2 * np.pi * doy / 365), np.cos(2 * np.pi * doy / 365)
    for cam in data.CAMS:
        t[f"cam_{cam}"] = (t.camera == cam).astype(int)
    t = t[t.bucket.notna()].reset_index(drop=True)
    return t


def feature_sets(t):
    base = [c for c in WX + PATH + GOES + OBS if c in t] + ["season_s", "season_c"] + [f"cam_{c}" for c in data.CAMS]
    # The 3-line fan, boiled down: 106 raw readings overfit on ~330 days, and the lines mostly repeat each other.
    fan = [c for c in ("fan_clear", "C_clear", "fan_spread_tot", "fan_spread_low", "fan_low", "fan_mid", "fan_high",
                       "Cfar_low", "sides_minus_C_tot") if c in t]
    shot = [c for c in SHOT if c in t]
    sky_a = [f"a_{b}" for b in BUCKETS]
    for b in BUCKETS:
        t[f"a_{b}"] = (t.bucket_a == b).astype(int)
    t["a_cover"] = t.cover_a
    t["a_gap"] = t.horizon_gap_a.astype(float)
    sky_a += ["a_cover", "a_gap"]
    sets = {"weather": base, "weather+shot": base + shot, "weather+shot+sky_a": base + shot + sky_a}
    if fan:
        sets["weather+fan"] = base + fan
        sets["weather+fan+shot"] = base + fan + shot
        sets["weather+fan+shot+sky_a"] = base + fan + shot + sky_a
    return sets


def lomo(t, feats, target="y_pct", how="direct"):
    """Leave-one-month-out predictions. direct: one GBM on the target. bucket: classifier for the sunset bucket,
    then a GBM per bucket (with bucket-mean fallback), combined as the probability-weighted expected score."""
    pred = np.full(len(t), np.nan)
    probs = np.full((len(t), len(BUCKETS)), np.nan)
    for m in t.month.unique():
        tr, te = t.month != m, t.month == m
        X, Xt, y = t.loc[tr, feats], t.loc[te, feats], t.loc[tr, target]
        if how == "direct":
            reg = HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=200, l2_regularization=1.0)
            pred[te.values] = reg.fit(X, y).predict(Xt)
            continue
        clf = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, l2_regularization=1.0)
        lab = t.loc[tr, "bucket"].map(BUCKETS.index)
        clf.fit(X, lab)
        p = np.zeros((te.sum(), len(BUCKETS)))
        p[:, clf.classes_] = clf.predict_proba(Xt)
        probs[te.values] = p
        exp = np.zeros((te.sum(), len(BUCKETS)))
        for k, b in enumerate(BUCKETS):
            sel = (t.loc[tr, "bucket"] == b).values
            if sel.sum() >= 40:
                reg = HistGradientBoostingRegressor(max_depth=2, learning_rate=0.05, max_iter=100, l2_regularization=2.0)
                exp[:, k] = reg.fit(X[sel], y[sel]).predict(Xt)
            else:
                exp[:, k] = y[sel].mean() if sel.any() else y.mean()
        pred[te.values] = (p * exp).sum(axis=1)
    return pred, probs


def score(y, p, mine=None):
    ok = ~np.isnan(p) & ~np.isnan(y)
    top = y[ok] >= np.nanpercentile(y[ok], 75)
    return dict(n=int(ok.sum()), spearman=spearmanr(y[ok], p[ok])[0], auc_top25=roc_auc_score(top, p[ok]),
                mae=np.mean(np.abs(y[ok] - p[ok])))


def main():
    rows, bucket_rows = [], []
    for label in ("01_2h_pre", "02_1h_pre"):
        t = table(label)
        sets = feature_sets(t)
        ev = {"live predicted_pct": t.predicted_pct.values.astype(float)}
        for name, feats in sets.items():
            for how in ("direct", "bucket"):
                p, probs = lomo(t, feats, how=how)
                ev[f"{how}: {name}"] = p
                if how == "bucket":
                    hit = np.nanargmax(np.nan_to_num(probs, nan=-1), axis=1) == t.bucket.map(BUCKETS.index).values
                    bucket_rows.append(dict(shot=label, features=name, bucket_accuracy=hit.mean(),
                                            majority=t.bucket.value_counts(normalize=True).iloc[0]))
        for name, p in ev.items():
            for target in ("y_pct", "beauty", "mine"):
                y = t[target].values.astype(float)
                if np.isfinite(y).sum() < 50:
                    continue
                rows.append(dict(shot=label, model=name, target=target, **score(y, p)))
        if label == "02_1h_pre":
            t.assign(**{k: v for k, v in ev.items()}).to_csv(OUT / "eval_1h.csv", index=False)
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "eval_models.csv", index=False)
    pd.set_option("display.width", 200)
    for target in ("y_pct", "beauty", "mine"):
        print(f"\n== target: {target}")
        print(r[r.target == target].pivot_table(index="model", columns="shot", values=["spearman", "auc_top25"]).round(3))
    print(pd.DataFrame(bucket_rows).round(3))


if __name__ == "__main__":
    main()
