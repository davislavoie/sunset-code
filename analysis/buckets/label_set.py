"""Labelling set v3 for the sunset type: one 2x2 composite and one data card per camera-day.

Panels: A = 1h before, B = 15m before, C = sunset, D = the evening's best lit shot (what the dashboard's sunset
type describes: skytype.best_window_shot). Each panel 640 px wide. The card holds the cloud data for that
evening from every source we store, read on the D shot: GOES (observed, by layer), METAR (KBTV observed), the
Open-Meteo / ICON forecast toward the sun, plus the earlier tags and the vision model's reads.

    python analysis/buckets/label_set.py            # writes analysis_export/buckets/v3/{img/,cards.jsonl}
"""
import csv
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from ai_analysis import skytype, store  # noqa: E402
from composites import PICS  # noqa: E402

OUT = ROOT / "analysis_export" / "buckets" / "v3"
W = 640


def load():
    s = json.loads((ROOT / "analysis_export" / "sunset_images.json").read_text())["results"][0]["series"][0]
    return [p for p in (dict(zip(s["columns"], v)) for v in s["values"]) if not str(p.get("label") or "").startswith(("11_", "12_"))]  # old ranked points: exports made before 2026-12-29 still hold them


def local(url):
    return PICS / url.split(":8080/", 1)[1] if url and ":8080/" in url else None


def panel(point, title):
    try:
        im = Image.open(local(point["url"])).convert("RGB")
    except Exception:
        im = Image.new("RGB", (W, round(W * 0.5625)), (40, 40, 40))
        title += " (missing)"
    im = im.resize((W, round(im.height * W / im.width)))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 9 * len(title) + 10, 22], fill=(0, 0, 0))
    d.text((5, 5), title, fill=(255, 255, 255))
    return im


def r(v, n=2):
    return None if v is None else round(v, n)


def card(camera, day, d, one_h, old):
    g = lambda k: r(d.get(k))  # noqa: E731
    return {
        "img": f"{camera}__{day}.jpg", "camera": camera, "day": str(day), "event": "sunrise" if "sunrise" in camera else "sunset",
        "d_label": d["label"], "hsv_score": r(d.get("score"), 1),
        "goes": {"cloudy_toward_sun": g("goes_fan"), "cloudy_overhead": g("goes_over"), "cloudy_near_0_40km": g("goes_near"),
                 "cloudy_far_40_160km": g("goes_far"),
                 "low_over/near/far": [g("goes_low_over"), g("goes_low_near"), g("goes_low_far")],
                 "mid_over/near/far": [g("goes_mid_over"), g("goes_mid_near"), g("goes_mid_far")],
                 "high_over/near/far": [g("goes_high_over"), g("goes_high_near"), g("goes_high_far")],
                 "cloud_top_km_over/near/far": [g("goes_top_over"), g("goes_top_near"), g("goes_top_far")],
                 "optical_depth_over/near/far": [g("goes_cod_over"), g("goes_cod_near"), g("goes_cod_far")]},
        "metar_kbtv": {"sky": d.get("obs_sky"), "visibility_mi": d.get("obs_visibility_mi"), "weather": d.get("obs_wx"),
                       "rh": r(d.get("obs_rh"), 0)},
        "forecast": {"fan_clear_share": g("fan_clear"), "fan_low/mid/high": [r(d.get("fan_low"), 0), r(d.get("fan_mid"), 0),
                                                                            r(d.get("fan_high"), 0)],
                     "overhead_low/mid/high": [d.get("cloud_cover_low"), d.get("cloud_cover_mid"), d.get("cloud_cover_high")],
                     "rh": d.get("relative_humidity_2m"), "precip_mm": d.get("precipitation"), "snow_cm": d.get("snowfall")},
        "vision_1h": one_h.get("sky_type") if one_h else None,
        "old_tags": old,
    }


def main():
    tags = {}
    for name in ("sky_tags.csv", "sky_tags_v2.csv"):
        for row in csv.DictReader(open(Path(__file__).with_name(name))):
            tags.setdefault((row["camera"], row["day"]), {})[name.split(".")[0]] = row["type_c"]
    (OUT / "img").mkdir(parents=True, exist_ok=True)
    pts = load()
    cards = []
    for camera in sorted({p["camera"] for p in pts}):
        for day, dp in store.by_day([p for p in pts if p["camera"] == camera]).items():
            d = skytype.best_window_shot(dp)
            if not d:
                continue
            find = lambda pre: next((p for p in dp if p["label"].startswith(pre)), None)  # noqa: E731
            one_h, b, c = find("02_1h_pre"), find("05_15m_pre"), find("07_")
            if not (one_h and b and c):
                continue
            ims = [panel(one_h, "A: 1h before"), panel(b, "B: 15m before"), panel(c, "C: sunset/sunrise"),
                   panel(d, f"D: best lit shot ({d['label'][:16]})")]
            h = max(i.height for i in ims)
            comp = Image.new("RGB", (2 * W, 2 * h))
            for k, im in enumerate(ims):
                comp.paste(im, ((k % 2) * W, (k // 2) * h))
            name = f"{camera}__{day}.jpg"
            if not (OUT / "img" / name).exists():
                comp.save(OUT / "img" / name, quality=82)
            cards.append(card(camera, day, d, one_h, tags.get((camera, str(day)), {})))
    with open(OUT / "cards.jsonl", "w") as f:
        for c in cards:
            f.write(json.dumps(c) + "\n")
    print(f"{len(cards)} camera-days -> {OUT}")


if __name__ == "__main__":
    main()
