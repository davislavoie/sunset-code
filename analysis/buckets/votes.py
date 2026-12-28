"""Combine the v3 tagging votes into reference labels.

Per camera-day there are three new Haiku votes (d1, d2: with the data card; p: photos only) and up to two older
labels (sky_tags.csv v1, sky_tags_v2.csv). A day whose three new votes agree on the bucket is settled by them
(type: the most common type among the votes in that bucket). Every other day goes to adjudication.

    python analysis/buckets/votes.py            # agreement report, writes v3/settled.csv and v3/adjudicate.jsonl
    python analysis/buckets/votes.py --final    # also folds in v3/rulings/*.jsonl -> analysis/buckets/sky_tags_v3.csv
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ai_analysis import skytype  # noqa: E402

V3 = ROOT / "analysis_export" / "buckets" / "v3"
VOTERS = ("d1", "d2", "p")


def bucket(t):
    return skytype.BUCKET.get(t)


def load_votes():
    votes = {}
    for f in sorted((V3 / "votes").glob("*.jsonl")):
        voter = f.stem.split("_")[0]
        for line in f.read_text().splitlines():
            try:
                v = json.loads(line)
            except json.JSONDecodeError:
                continue
            if v.get("type") in skytype.TYPES:
                votes.setdefault(v["img"], {})[voter] = v
    return votes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--final", action="store_true")
    args = ap.parse_args()
    cards = {c["img"]: c for c in map(json.loads, (V3 / "cards.jsonl").read_text().splitlines())}
    votes = load_votes()
    complete = {k: v for k, v in votes.items() if all(x in v for x in VOTERS)}
    print(f"{len(complete)} of {len(cards)} days have all three votes")

    pairs = [("d1", "d2"), ("d1", "p"), ("d2", "p")]
    for a, b in pairs:
        same = sum(bucket(v[a]["type"]) == bucket(v[b]["type"]) for v in complete.values())
        print(f"  bucket agreement {a} vs {b}: {same / len(complete):.2f}")
    for old in ("sky_tags", "sky_tags_v2"):
        both = [(v, cards[k]["old_tags"].get(old)) for k, v in complete.items() if cards[k]["old_tags"].get(old)]
        same = sum(Counter(bucket(v[x]["type"]) for x in VOTERS).most_common(1)[0][0] == bucket(o) for v, o in both)
        print(f"  new majority vs {old}: {same / max(1, len(both)):.2f} (n {len(both)})")

    settled, todo = {}, []
    for k, v in complete.items():
        bs = Counter(bucket(v[x]["type"]) for x in VOTERS)
        top, n = bs.most_common(1)[0]
        if n == 3:
            types = Counter(v[x]["type"] for x in VOTERS)
            settled[k] = {"type": types.most_common(1)[0][0], "how": "3 of 3"}
        else:
            c = cards[k]
            todo.append({"img": k, "votes": {x: {f: v[x][f] for f in ("type", "cover", "confidence", "note")} for x in VOTERS},
                         "older_labels": c["old_tags"], "vision_model_1h": c["vision_1h"],
                         "card": {f: c[f] for f in ("event", "goes", "metar_kbtv", "forecast")}})
    print(f"settled 3-of-3: {len(settled)}; to adjudicate: {len(todo)}")
    print("settled buckets:", Counter(bucket(s["type"]) for s in settled.values()))
    with open(V3 / "adjudicate.jsonl", "w") as f:
        for t in todo:
            f.write(json.dumps(t) + "\n")
    # Batches of 20 for adj_job.sh; a day keeps its batch once written (rulings are matched by img).
    (V3 / "adj").mkdir(exist_ok=True)
    done = {json.loads(l)["img"] for f in (V3 / "adj").glob("*.jsonl") for l in f.read_text().splitlines()}
    new = [t for t in todo if t["img"] not in done]
    start = len(list((V3 / "adj").glob("*.jsonl")))
    for i in range(0, len(new), 20):
        with open(V3 / "adj" / f"a{start + i // 20 + 1:02d}.jsonl", "w") as f:
            for t in new[i:i + 20]:
                f.write(json.dumps(t, separators=(",", ":")) + "\n")
    print(f"adjudication batches: {start} before, {len(list((V3 / 'adj').glob('*.jsonl')))} now")

    if args.final:
        for f in sorted((V3 / "rulings").glob("*.jsonl")):
            for line in f.read_text().splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("type") in skytype.TYPES and r["img"] not in settled:
                    settled[r["img"]] = {"type": r["type"], "how": f"ruling ({r.get('confidence', '')})"}
        out = Path(__file__).with_name("sky_tags_v3.csv")
        with open(out, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["camera", "day", "type", "bucket", "how", "type_a", "cover", "clouds_lit"])
            for k in sorted(settled):
                cam, day = k[:-4].split("__")
                v = votes[k]
                w.writerow([cam, day, settled[k]["type"], bucket(settled[k]["type"]), settled[k]["how"],
                            Counter(v[x]["type_a"] for x in VOTERS if x in v).most_common(1)[0][0],
                            round(sum(v[x]["cover"] for x in VOTERS if x in v) / len(v)),
                            Counter(v[x]["clouds_lit"] for x in VOTERS if x in v).most_common(1)[0][0]])
        print(f"wrote {out}: {len(settled)} days ({len(cards) - len(settled)} without a label)")


if __name__ == "__main__":
    main()
