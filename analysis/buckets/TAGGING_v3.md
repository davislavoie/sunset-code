# Sunset type tagging guide, v3

You tag what kind of sky an evening's (or morning's) sunset had. Each composite is 2x2 webcam frames from one
evening: **A** = 1 h before (top left), **B** = 15 min before (top right), **C** = at sunset/sunrise (bottom
left), **D** = the evening's best lit shot (bottom right; its title says when). File name `<camera>__<day>.jpg`.
`wcax_tower_sunrise` is a sunrise camera: its A/B frames are before dawn and may be dark.

Look at the **sky only**; ignore trees, buildings, poles, lake, snow and lens dirt.

## What to tag

- `type_a`: the sky in frame A (1 h before) alone.
- `type`: the **sunset itself**, judged on B, C and D together: the sky in the sunset window. When the frames
  differ, describe the sky that made the colour (usually C and D). A deck that broke up just before sunset is
  `breakup`; a clear sky with one thin streak is still `bluebird`.

## Types

| tag | bucket | what it looks like |
|---|---|---|
| `bluebird` | clear | Clear or nearly clear sky (under ~10% cloud). Colour only as a smooth glow band along the horizon. |
| `cirrus` | canvas | Thin, wispy, high cloud: streaks, hooks, veils, a thin milky sheet; sun or blue shows through. Lit, it goes orange/pink. |
| `mid_broken` | canvas | Mid-level patchy cloud: altocumulus ripples/rows/puffs, or a broken deck with many holes. |
| `cumulus` | puffy | Separate low puffy fair-weather clouds with flat bases, mostly clear between. |
| `towering` | puffy | Tall convective cloud: congestus, cumulonimbus, anvils. |
| `breakup` | breakup | A thick deck over most of the sky BUT a clear gap or bright band at the horizon toward the sun, so light gets under the deck. |
| `overcast` | grey | Flat, featureless cloud over nearly all the sky, no real gap at the horizon. |
| `precip` | grey | Rain, snow, falling streaks or virga visible, or drops on the lens. |
| `haze` | haze | The air itself is milky, smoky or foggy; sun a dim disc or hidden; no clear cloud shapes. |
| `unusable` | unusable | Black, frozen, pointing away from the sky, or the sky isn't visible. |

## Decide in this order

1. Sky not visible or frames black → `unusable`. Falling rain/snow or drops on the lens → `precip`.
2. How much of the sky is cloud (in B-D)?
   - **Under ~10%** → `bluebird`. Look closely first: faint streaks or a veil over the glow are `cirrus`.
   - **Most of the sky (~70%+) is one deck:**
     - a clear or bright gap at the horizon toward the sun, or the deck's underside lit from below → `breakup`;
     - flat and grey, no gap → `overcast`.
   - **In between (patches, streaks, rows with sky between):** thin/wispy/streaky → `cirrus`; rippled, rows,
     puffy patches, holes in a mid deck → `mid_broken`; separate low puffy clouds → `cumulus`; tall → `towering`.
3. Milky air with no cloud shapes and a dim sun → `haze`. A smudged lens or glare is **not** haze; a textured
   deck with gaps or lit edges is **not** overcast; real orange/pink/red colour on clouds is almost never
   `overcast`/`haze`.

## The data card (when you are given one)

The photos come first. Use the card to settle what the photos leave unclear, above all thin high cloud the
camera barely shows, and whether a dark deck is solid or broken. It is read at frame D's time.

- `goes` (GOES-East satellite, observed): `cloudy_toward_sun` 0-1 is the cloudy share along the line toward
  the sun (0-160 km); `near` is 0-40 km, `far` 40-160 km, `overhead` the camera's own spot. `low/mid/high`
  split it by layer. `cloud_top_km` above ~7 means high cloud; `optical_depth` under ~4 means thin cloud the
  sun shines through (cirrus-like), above ~10 thick. Optical depth is missing near/after dark.
  Clear-day signature: cloudy_toward_sun under ~0.2. Cirrus: high layer, thin optical depth, tops 8-11 km.
- `metar_kbtv`: Burlington airport, observed: `sky` lists layers as cover + base in ft
  (FEW < SCT < BKN < OVC; CLR = nothing below 12,000 ft, so cirrus can still be there). Low visibility with
  HZ/FU/BR/FG supports `haze`. `precip` must be visible in the photos (falling streaks, virga, drops on the
  lens): rain or snow at the airport under a flat deck is `overcast`. The airport looks up, not toward the sun.
- `forecast`: the weather model's cloud % toward the sun and overhead (a forecast, the weakest source).

If the photos clearly show clear sky but the satellite says cloudy, trust the photos unless you can find the
thin cloud in them. If the photos are ambiguous (dark, dirty lens, glare), lean on GOES.

## Output

One JSON object per composite, one per line (JSONL), keys in this order:

```
{"img": "btv_echo_cam__2025-07-02.jpg", "type_a": "mid_broken", "type": "cirrus", "cover": 25, "layers": ["high"], "clouds_lit": "vivid", "confidence": "high", "note": "pink cirrus streaks over a clear horizon"}
```

- `cover`: cloud cover 0-100 in the sunset window. `layers`: any of "low", "mid", "high" ([] if clear).
- `clouds_lit`: "none", "some" or "vivid" (cloud undersides/edges coloured by the sun; "none" if no cloud).
- `confidence`: "high", "medium" or "low" in `type`.
- `note`: at most 12 words.
