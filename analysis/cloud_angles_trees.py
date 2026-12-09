"""Do cloud angle sectors (centre / +-15 / +-30 deg from the sun) predict a day's best score better than
today's zone fields? Cross-validated decision trees (and a random forest as an upper bound)."""
import glob
import sys

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import RepeatedKFold, cross_val_predict
from sklearn.tree import DecisionTreeRegressor, export_text

df = pd.concat([pd.read_csv(f) for f in glob.glob("analysis/cloud_angles_*.csv")], ignore_index=True)
SECT = [f"{s}_{b}" for s in ("C", "L15", "R15", "L30", "R30") for b in ("near", "mid", "far")]
for b in ("near", "mid", "far"):  # hypothesis features: off-axis cloud vs the sun line, and left/right balance
    df[f"side15_{b}"] = df[[f"L15_{b}", f"R15_{b}"]].mean(axis=1)
    df[f"side30_{b}"] = df[[f"L30_{b}", f"R30_{b}"]].mean(axis=1)
    df[f"sides_minus_C_{b}"] = df[[f"L15_{b}", f"R15_{b}", f"L30_{b}", f"R30_{b}"]].mean(axis=1) - df[f"C_{b}"]
    df[f"left_minus_right_{b}"] = df[[f"L15_{b}", f"L30_{b}"]].mean(axis=1) - df[[f"R15_{b}", f"R30_{b}"]].mean(axis=1)
HYP = [c for c in df.columns if c.startswith(("side15", "side30", "sides_minus", "left_minus"))]
BASE = ["goes_over", "goes_near", "goes_far", "goes_fan", "goes_high_far", "goes_mid_far", "goes_low_far", "goes_cod_far",
        "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high", "cloud_cover_total"]
df = df.dropna(subset=["C_far", "goes_fan"])
print(f"days: {len(df)}  ({df.camera.value_counts().to_dict()})\n")

print("Each reading on its own vs the day's best score (Spearman rho; + = more cloud, better day):")
rows = [(c, spearmanr(df[c], df.best, nan_policy="omit")[0]) for c in SECT + HYP + BASE]
for c, r in sorted(rows, key=lambda t: -abs(t[1]))[:18]:
    print(f"  {c:22} {r:+.3f}")

cv = RepeatedKFold(n_splits=5, n_repeats=5, random_state=0)
def score(model, cols, data):
    X, y = data[cols].to_numpy(float), data.best.to_numpy()
    rhos = []
    for rep in range(5):
        pred = cross_val_predict(model, X, y, cv=__import__("sklearn.model_selection", fromlist=["KFold"]).KFold(5, shuffle=True, random_state=rep))
        rhos.append(spearmanr(pred, y)[0])
    return np.mean(rhos), np.std(rhos)

sets = {"A today's fields": BASE, "B angle sectors": SECT, "B+ sectors + side/centre": SECT + HYP, "C both": BASE + SECT + HYP}
for name, data in [("all cameras", df)] + [(c, d) for c, d in df.groupby("camera") if len(d) >= 80]:
    print(f"\n== {name} ({len(data)} days): cross-validated rank agreement (Spearman) of predicted vs actual best score")
    for label, cols in sets.items():
        res = [f"depth{d} {score(DecisionTreeRegressor(max_depth=d, min_samples_leaf=15, random_state=0), cols, data)[0]:.3f}" for d in (2, 3, 4)]
        rf = score(RandomForestRegressor(300, min_samples_leaf=5, random_state=0, n_jobs=-1), cols, data)[0]
        print(f"  {label:26} " + "  ".join(res) + f"   forest {rf:.3f}")

print("\n== Depth-3 tree on sectors + today's fields, all cameras (fit on everything, for reading):")
tree = DecisionTreeRegressor(max_depth=3, min_samples_leaf=15, random_state=0).fit(df[BASE + SECT + HYP].to_numpy(float), df.best)
print(export_text(tree, feature_names=BASE + SECT + HYP, decimals=2))
forest = RandomForestRegressor(300, min_samples_leaf=5, random_state=0, n_jobs=-1).fit(df[BASE + SECT + HYP].to_numpy(float), df.best)
imp = sorted(zip(BASE + SECT + HYP, forest.feature_importances_), key=lambda t: -t[1])[:12]
print("Forest's most used readings: " + ", ".join(f"{c} {v:.2f}" for c, v in imp))
