# Sunset buckets, three cloud lines, and a bucket-first forecast (2026-12-17)

Three questions:
1. Do the evenings fall into sky types that behave differently?
2. Does reading cloud along three lines (the sun line and ±35°) beat the single line?
3. Does a forecast that first predicts the type and then the score do better than the live forecast?

## What was done

- **Tagged every camera-day (806).** Scripts: `composites.py` → `TAGGING.md`.
  - Each day got one composite image: the 1h-before shot, the 15m-before shot, and the evening's best shot.
  - Haiku agents tagged the composites (24 parallel batches): sky type at 1h before (`type_a`) and at the
    best shot (`type_c`), cloud cover, layers, horizon gap, lit clouds, peak colour, glow, haze, and a
    0–100 "beauty".
  - A second pass with Sonnet re-tagged the 101 days where the tag clashed with the score, plus all of
    Bolton's "haze" days. It changed 62% of them, mostly "haze" that was really a smudged lens over a clear
    sky, and "overcast" that was really a textured, lit deck. The common mistakes went back into `TAGGING.md`.
  - The tags are in `sky_tags.csv`.
- **Three cloud lines.** `fan.py` fetches ICON cloud on a fixed fan of points (every 10°, 15/40/80/160 km) and
  reads three lines: the sun's bearing and ±35°, 1 h (or 2 h) before sunset.
  - Open-Meteo's historical-forecast API answered nothing but 429 "too many concurrent requests" all
    evening, so the fan only covers **2026-09-16 onward (338 camera-days)**, through the plain forecast API.
  - Rerun `python analysis/buckets/fan.py` without `FAN_SINCE` once the API lets us, to get the full history.
- **Models.** `bucket_models.py`, leave-one-month-out.
  - *Direct*: one gradient-boosted model straight to the score.
  - *Bucket*: a classifier for the sunset's bucket, a score model inside each bucket, and the
    probability-weighted expected score.
  - Each model is scored three ways: against the HSV score (percentile within camera), the tagger's beauty
    rating, and My ranking. Agreement with all three counts; none of them is treated as gospel.

## 1. The buckets are real and very different

Sky types grouped into six buckets: clear = bluebird; canvas = cirrus + mid_broken; puffy = cumulus + towering;
breakup = dark deck with a gap at the horizon; grey = overcast + precip; haze = smoke/fog/milky.

| bucket   | days | HSV pct median | HSV pct IQR | top-25% share | ranked days | your rank median | your rank IQR | beauty median |
|:---------|-----:|---------------:|------------:|--------------:|------------:|-----------------:|--------------:|--------------:|
| clear    | 183 | 67 | 27 | 34% | 28 | **40** | 25 | 50 |
| canvas   | 255 | 68 | 40 | 42% | 74 | **62** | 33 | 60 |
| puffy    |  36 | 65 | 32 | 42% | 12 | 56 | 15 | 58 |
| breakup  | 105 | 47 | 33 | 16% | 24 | 47 | 24 | 45 |
| grey     | 149 | 16 | 20 |  1% | 15 | 10 | 15 |  8 |
| haze     |  50 | 14 |  0 |  0% |  3 | 26 | 15 |  5 |

- **Grey and haze evenings are settled:** 1% and 0% top-25% days. "Will it be grey?" is the one question
  that matters most, and it is the easiest to forecast.
- **The HSV score overrates bluebird evenings against your eye.** It puts clear days level with canvas
  days (67th vs 68th percentile); you rank them 40 vs 62. A clean horizon glow is lots of saturated orange
  pixels, so the colour score likes it. This matches your sense that bluebirds are a steady 50ish.
- **Canvas has the widest spread** (IQR 40 percentile points, 33 rank points). It holds both the best and
  the merely okay evenings, so it is where the remaining forecast error lives.

## 2. Three lines vs one

Readings at 1 h before, 326 days (since 2026-09-16). Spearman ρ with the HSV percentile:

| reading | ρ |
|---|---|
| low cloud, sun line (mean of 4 distances) | −0.58 |
| low cloud, line 35° left / right | −0.55 / −0.56 |
| low cloud, all 3 lines | −0.59 |
| share of points clear (low < 20 %, mid < 30 %), sun line only | +0.57 |
| **same, all 3 lines (`fan_clear`)** | **+0.61** |
| **disagreement between the 3 lines, total cloud (`fan_spread_tot`)** | **+0.32** (new information) |
| sides minus centre | +0.06 (nothing) |
| GOES observed cloud fan (already stored) | −0.61 |

- ICON's cloud field is smooth over 35°, so the side lines mostly repeat the centre line.
- Two things are new:
  - The fan's overall clear share is a little better than the centre line's.
  - How much the three lines *disagree* is a decent "broken sky" signal, which a single line can't give.
- With those two plus a few summaries (9 features), the forecast on these 326 days improves:
  - **1h:** ρ 0.722 → **0.740**, AUC 0.809 → **0.825**.
  - **2h:** ρ 0.669 → **0.689**, AUC 0.773 → **0.795**.
  - (5 × repeated 5-fold by week.)
- Feeding all 106 raw fan readings overfits and gains nothing.
- The earlier GOES study (`../cloud_angles.md`) reached the same conclusion with satellite sectors.

## 3. Forecasts compared (full history, ~780 days, leave-one-month-out)

"sky_a" = the camera's own sky type at the 1h shot (from the tagger). Live, it would need a vision call on the 1h
photo, like the existing qwen `sky_*` step. **Correction:** the 2h "+ sky_a" figures used the 1h shot's tag, which
doesn't exist yet at 2h, so they are not a fair 2h forecast. At 2h, read the rows without sky_a. The live model uses
the sky read at the 1h shot only.

| model | 2h ρ / AUC (HSV) | 1h ρ / AUC (HSV) | 1h ρ beauty | 2h ρ your rank | 1h ρ your rank |
|---|---|---|---|---|---|
| live `predicted_pct` | 0.591 / 0.721 | 0.655 / 0.742 | 0.559 | 0.178 | 0.229 |
| direct, weather + fan + shot | 0.614 / 0.740 | 0.664 / 0.757 | 0.555 | 0.260 | 0.339 |
| direct, + sky_a | **0.638 / 0.746** | **0.675 / 0.759** | 0.576 | 0.300 | 0.316 |
| bucket, weather + fan + shot | 0.620 / 0.732 | 0.662 / 0.745 | 0.578 | 0.293 | 0.328 |
| bucket, + sky_a | 0.635 / 0.733 | 0.667 / 0.750 | **0.600** | **0.326** | **0.364** |

(The live forecast's coefficients were fitted on these same days, so its numbers are flattering.)

- **On the HSV score, both new models beat the live forecast:** about +0.045 ρ at 2h and +0.02 at 1h.
  Direct and bucket are close.
- **On the two ratings that aren't the HSV score (beauty and your rank), the bucket model wins clearly.**
  Your rank at 1h: 0.229 → 0.364. Your rank at 2h: 0.178 → 0.326. The bucket step learns "grey vs canvas vs
  clear", which is what you care about, instead of copying the colour score's taste for clear glows.
- **Bucket accuracy at 1h is 58% from weather alone (majority guess 33%), and 67% with the camera's sky type.**
  - Clear (144/183 right) and grey (108/149) are well forecast.
  - Haze rises from 26 to 38 of 50 with the camera tag.
  - Breakup is the hard one: it gets called canvas or grey.
  - Puffy (36 days) is too rare to learn.

### A readable tree (1h, depth 3)

```
GOES cloud along the sun line <= 15%
    -> clear (108 of 145)
GOES cloud along the sun line > 15%
    1h shot below its camera's ~14th percentile
        RH <= 95%  -> grey (95 of 203; breakup 39, canvas 28)
        RH  > 95%  -> haze / fog (19 of 25)
    1h shot brighter than that
        ICON low cloud 80 km out <= 72%  -> canvas (179 of 318)
        ICON low cloud 80 km out  > 72%  -> breakup / grey (26 + 25 of 87)
```

## Recommendation

1. **Switch to a bucket-first forecast.** Have it show the bucket as well as the number ("canvas likely,
   60%"). It explains itself, and it tracks your eye far better than the current line.
   - Inputs, all already stored or one extra fetch: ICON + GOES path, RH, the 1h/2h shot's HSV percentile,
     and the fan summaries.
   - It needs scikit-learn (or exported trees) in `ai_analysis`, or a pre-fitted model file.
2. **Add the fan to the live weather fill:** 3 lines × 4 distances of ICON low/mid/high, stored as
   `fan_clear`, `fan_spread_tot`, `fan_low`, etc. It's the same Open-Meteo call pattern, and it lets the
   history grow. Re-test once the full-history backfill works.
3. **Tag the 1h shot's sky type live.** It is the single biggest boost to bucket accuracy (58% → 67%).
   - qwen already runs on the 1h shot; a short sky-type prompt using `TAGGING.md`'s table would do.
   - Or tag nightly with a better vision model.
4. **Score within the bucket for the dashboard.** A clear evening at 55 is a typical clear evening; a canvas
   evening at 55 is a dud. Ranking against the bucket's own history (`sky_tags.csv` gives it) would match
   how you rank.
5. **Retag new days** (it takes minutes with the agents) and rerun `bucket_models.py`. Puffy and towering
   need more examples.

## Live (wired in 2026-12-17)

- **`ai_analysis/fan.py`**: the 3-line ICON fan summaries (`fan_clear`, `fan_spread_tot`, ...) on every capture.
  - `watch` does the last 3 days.
  - `python -m ai_analysis fan --camera all --since ...` does history; it was backfilled from 2026-09-23.
  - The historical-forecast API was rate-limiting, so it falls back to the plain forecast API (last ~85 days).
- **`ai_analysis/skytype.py`**: qwen reads the sky type on each day's 1h shot (sunset cameras) and on its best
  shot once the window is over. Fields: `sky_type`, `sky_bucket`, `sky_type_cover`, `sky_type_gap`,
  `sky_type_model`.
  - The tags here were imported onto history's best shots: `skytype --import analysis/buckets/sky_tags.csv`.
  - Backfilling the 1h shots with qwen takes about 70 s per shot.
- **`ai_analysis/buckets.py` + `bucket_model.json`**: the bucket-first forecast at the 2h and 1h shots.
  - The trees are exported to JSON and evaluated in plain Python, so the image needs no scikit-learn.
  - `predict.py` uses it for days after `trained_through`, so the dashboard's hit rates stay honest. It writes
    `predicted_with = buckets` (or `buckets+sky` at 1h once that variant exists), `bucket_forecast` and
    `bucket_probs`.
- **`train_live.py`** fits it from the InfluxDB export with the live feature code.
  - It refuses to export unless the plain-Python evaluator matches scikit-learn on every row.
  - Leave-one-month-out, live features, 740 days:

  | | 2h ρ HSV | 1h ρ HSV | 2h ρ your rank | 1h ρ your rank |
  |---|---|---|---|---|
  | previous forecast | 0.591 | 0.647 | 0.178 | 0.229 |
  | buckets | **0.614** | **0.677** | **0.291** | **0.278** |

  - The `buckets+sky` variant (1h, using qwen's read) is fitted automatically once 300+ 1h shots have one.
  - To retrain:
    1. Re-export `sunset_images` (and `my_rank`) to `analysis_export/`.
    2. Run `python analysis/buckets/train_live.py`.
    3. Rebuild ai-analysis.
- **Dashboard (Calendar → Day → Forecast):**
  - A "Sky bucket" column: the likeliest bucket and its chance, all buckets in the tooltip, and at 1h what the
    camera sees.
  - The header adds the evening's actual bucket and its rank among earlier evenings of that bucket.
  - The Ranking page's 1 hr forecast shows the forecast bucket.

## Caveats

- **Tag noise.** Even after the review, expect around 10–15% of Haiku's first-pass types to be debatable. The
  review only re-checked days that clashed with the score. That makes the bucket labels agree with the score a
  little more than an unbiased relabel would.
- **The fan result rests on 3 months.**
- **Bolton** is mostly a lift-and-trees view, and the wcax cameras have only 4 months of data.

## Files

- `composites.py`: builds the tagging composites (`analysis_export/buckets/img`, not committed).
- `TAGGING.md`: the tag guide given to the agents.
- `sky_tags.csv`: final tags for 778 usable camera-days.
- `fan.py`: the three-line ICON fan → `analysis_export/buckets/fan.csv`.
- `bucket_models.py`: all model comparisons → `analysis_export/buckets/eval_*.csv`.
