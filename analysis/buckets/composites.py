"""One composite JPEG per camera-day for sky tagging: 1h-pre | 15m-pre | best sunset-window frame.

Writes analysis_export/buckets/img/<camera>__<day>.jpg and analysis_export/buckets/frames.csv.
"""
import os
import sys
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import data  # noqa: E402

def pictures_dir():
    """PICTURES_HOST_DIR (environment, else the repo's .env), as docker-compose mounts it; ~/Pictures by default."""
    if os.environ.get("PICTURES_HOST_DIR"):
        return Path(os.environ["PICTURES_HOST_DIR"])
    env = Path(__file__).resolve().parents[2] / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        if line.startswith("PICTURES_HOST_DIR="):
            return Path(line.split("=", 1)[1].strip())
    return Path.home() / "Pictures"


PICS = pictures_dir()
OUT = data.EXPORT / "buckets"
W = 420


def local_path(url):
    return PICS / url.split(":8080/", 1)[1] if url and ":8080/" in url else None


def panel(path, title):
    try:
        im = Image.open(path).convert("RGB")
    except Exception:
        im = Image.new("RGB", (W, int(W * 0.5625)), (40, 40, 40))
        title += " (missing)"
    im = im.resize((W, int(im.height * W / im.width)))
    ImageDraw.Draw(im).rectangle([0, 0, 150, 16], fill=(0, 0, 0))
    ImageDraw.Draw(im).text((4, 2), title, fill=(255, 255, 0))
    return im


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--untagged", action="store_true",
                    help="only camera-days not in sky_tags.csv; list them in untagged.txt (frames.csv is left alone)")
    args = ap.parse_args()
    (OUT / "img").mkdir(parents=True, exist_ok=True)
    cap = data.captures()
    tagged = set()
    if args.untagged:
        tags = pd.read_csv(Path(__file__).with_name("sky_tags.csv"))
        tagged = set(zip(tags.camera, tags.day.astype(str)))
    ok = cap[~cap["excluded"]]
    rows = []
    for (cam, day), g in cap.groupby(["camera", "day"]):
        if (cam, str(day)) in tagged:
            continue
        # The near-dark 30-min frame only when no lit window frame exists (ai_analysis/skytype.py LIT_WINDOW).
        win = ok[(ok.camera == cam) & (ok.day == day) & ok.label.isin([w for w in data.WINDOW if w != "10_30m_post"])]
        if win.empty and args.untagged:
            continue
        if win.empty:
            continue
        best = win.loc[win.score.idxmax()]
        by = g.set_index("label")
        pick = [("A 1h before", "02_1h_pre"), ("B 15m before", "05_15m_pre"), ("C best", None)]
        ims = []
        for title, lab in pick:
            url = best.url if lab is None else (by.loc[lab, "url"] if lab in by.index else None)
            ims.append(panel(local_path(url), title if lab else f"C best ({best.label[3:]})"))
        h = max(i.height for i in ims)
        comp = Image.new("RGB", (W * 3 + 8, h), (0, 0, 0))
        for k, im in enumerate(ims):
            comp.paste(im, (k * (W + 4), 0))
        name = f"{cam}__{day}.jpg"
        comp.save(OUT / "img" / name, quality=80)
        rows.append(dict(camera=cam, day=day, img=name, best_label=best.label, best_score=best.score))
    if args.untagged:
        (OUT / "untagged.txt").write_text("".join(r["img"] + "\n" for r in rows))
        pd.DataFrame(rows).to_csv(OUT / "frames_untagged.csv", index=False)
    else:
        pd.DataFrame(rows).to_csv(OUT / "frames.csv", index=False)
    print(len(rows), "composites")


if __name__ == "__main__":
    main()
