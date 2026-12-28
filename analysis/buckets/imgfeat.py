"""Sky texture features (ai_analysis/skyfeat.py) for every camera-day's A/B/C/D shots, from the local photos.
Writes analysis_export/buckets/v3/imgfeat.json: {url: {feature: value}}.

    python analysis/buckets/imgfeat.py
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from ai_analysis import skyfeat, skytype, store  # noqa: E402
from label_set import load, local  # noqa: E402

OUT = ROOT / "analysis_export" / "buckets" / "v3" / "imgfeat.json"


def one(p):
    try:
        return p["url"], skyfeat.features(local(p["url"]).read_bytes(), p.get("horizon"))
    except Exception:
        return p["url"], {}


def main():
    pts = load()
    want = []
    for camera in sorted({p["camera"] for p in pts}):
        for day, dp in store.by_day([p for p in pts if p["camera"] == camera]).items():
            d = skytype.best_window_shot(dp)
            want += [p for p in dp if p["label"].startswith(("02_1h_pre", "05_15m_pre", "06_5m_pre", "07_", "08_5m_post"))] + ([d] if d else [])
    have = json.loads(OUT.read_text()) if OUT.exists() else {}
    todo = list({p["url"]: p for p in want if p["url"] not in have}.values())
    with ProcessPoolExecutor(4) as ex:
        for url, f in ex.map(one, todo, chunksize=16):
            have[url] = f
    OUT.write_text(json.dumps(have))
    print(f"{len(have)} shots ({len(todo)} new), {sum(1 for v in have.values() if not v)} without features")


if __name__ == "__main__":
    main()
