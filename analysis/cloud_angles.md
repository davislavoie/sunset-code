# Cloud by angle toward the sun: straight out, ±15°, ±30° (2026-12-09)

Question: does it help to split the cloud toward the sun into angle sectors, straight out to the sun and
off to the sides, and can a decision tree use them?

Scripts: `cloud_angles.py` (reads the GOES-19 cloud mask, `ABI-L2-ACMC`, at each day's at-sunset/sunrise
capture), `cloud_angles_trees.py` (the trees). Data: `cloud_angles_<camera>.csv`, 778 days on four cameras
(btv 379, Bolton 190, wcax sunrise 106, wcax sunset 103). Target: the day's best score (best non-excluded
frame, after the horizon rescore).

Sectors, measured from the sun's bearing: C = within 7.5°, L15/R15 = 7.5–22.5° left/right, L30/R30 =
22.5–37.5° left/right. Each split by distance: near 5–40 km, mid 40–120 km, far 120–300 km (15 readings).
Today's fields (`goes.py`): one ±30° fan, overhead / near 5–40 km / far 80–300 km, plus cloud height, cloud
thickness and Open-Meteo cover.

## Verdict

**Not worth adding as a set of 15 readings; one of them is worth keeping in mind.**

1. **As predictors, the sectors add nothing beyond today's fields.** Cloud decks are wide, so the five
   sectors move together and mostly say the same thing as the one fan.
2. **One pattern is real: on partly cloudy evenings, a clear line straight at the sun far out is better.**
   With the far band 20–80% cloudy, days that were clearer straight at the sun than at the sides had a
   median best of 41.5, against 23.8 when it was cloudier straight at the sun (p = 0.012, 62 vs 87 days).
   It holds on btv (47.5 vs 24.4) and Bolton (18.0 vs 8.4). The wcax cameras have too few such days to say.
   The 40–120 km band shows no such effect.

## Cross-validated rank agreement of predicted vs actual best score (Spearman, 5-fold × 5)

| Readings | Tree depth 2 | depth 3 | depth 4 | Random forest |
|---|---|---|---|---|
| A: today's fields | 0.439 | 0.514 | 0.525 | **0.579** |
| B: 15 angle sectors | 0.443 | 0.458 | 0.435 | 0.458 |
| B + side-minus-centre features | 0.446 | 0.446 | 0.441 | 0.460 |
| C: both | 0.483 | 0.516 | 0.513 | 0.567 |

Per camera the picture is the same; btv's trees gain a little from the sectors (depth 4: 0.452 → 0.496) but
its forest doesn't (0.518 → 0.509), which is within noise.

The forest leans most on cloud thickness far out (`goes_cod_far`), then the 15° right sector at 40–120 km,
Open-Meteo low cloud, and low cloud far out.

## A readable tree (depth 3, all cameras, fit on everything)

```
R15_mid <= 0.95  (some gaps 40-120 km just right of the sun)
  R15_far <= 0.22
    low cloud far <= 0.01 -> 33
    low cloud far >  0.01 -> 55
  R15_far > 0.22
    sides minus centre far <= 0.16 -> 35
    sides minus centre far >  0.16 -> 53   (clearer straight at the sun than the sides)
R15_mid > 0.95  (solid cloud 40-120 km)
  thickness far <= 3.2
    Open-Meteo low cloud <= 41% -> 44
    Open-Meteo low cloud >  41% -> 18
  thickness far > 3.2
    fan cloud <= 0.95 -> 18
    fan cloud >  0.95 -> 6
```

The right-hand (north of the sun for sunset) splits winning over the left ones is probably chance or local
geography; the forest uses left and right about equally.

## If we use it

The one reading with support is **"far band: sides minus centre"** (cloudier at ±15–30° than straight at the
sun, 120–300 km out). It could be added to `goes.py` as one more stored field and given to the forecast, then
checked against new days. These are readings at sunset, not a forecast made an hour before, so how much it
helps the 1 hr forecast is untested.
