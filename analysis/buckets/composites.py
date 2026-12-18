"""One composite JPEG per camera-day for sky tagging: 1h-pre | 15m-pre | best sunset-window frame.

Writes analysis_export/buckets/img/<camera>__<day>.jpg and analysis_export/buckets/frames.csv.
"""
import sys
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import data  # noqa: E402

PICS = Path.home() / "Pictures"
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
    (OUT / "img").mkdir(parents=True, exist_ok=True)
    cap = data.captures()
    ok = cap[~cap["excluded"]]
    rows = []
    for (cam, day), g in cap.groupby(["camera", "day"]):
        win = ok[(ok.camera == cam) & (ok.day == day) & ok.label.isin(data.WINDOW)]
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
    pd.DataFrame(rows).to_csv(OUT / "frames.csv", index=False)
    print(len(rows), "composites")


if __name__ == "__main__":
    main()
