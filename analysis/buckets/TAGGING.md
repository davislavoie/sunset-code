# Sky tagging guide (used by the image-tagging agents)

Each image is a composite of three webcam frames from one evening, left to right:
**A** = 1 hour before sunset (or sunrise), **B** = 15 min before, **C** = the evening's most colourful frame
(the panel title says when it was taken). The file name is `<camera>__<YYYY-MM-DD>.jpg`.
`wcax_tower_sunrise` frames are sunrises (A/B are before sunrise, so they may be dark).

Look at the sky only; ignore trees, buildings, poles and lens dirt.

## Sky types (pick exactly one for A and one for C)

| tag | what it looks like |
|---|---|
| `bluebird` | Clear or nearly clear sky (under ~10% cloud). Colour, if any, is a smooth glow band along the horizon. |
| `cirrus` | Thin, wispy, high cloud: streaks, hooks, veils, a thin milky sheet. When lit it turns orange/pink ("citrus clouds"). Sun or blue sky often visible through it. |
| `mid_broken` | Mid-level patchy cloud: altocumulus (mackerel/ripples/puffy rows), broken altostratus with holes. Mixed cloud and gaps across the sky. |
| `cumulus` | Low, separate, puffy fair-weather clouds with flat bases, mostly blue/clear between them. |
| `towering` | Tall convective clouds: cumulus congestus, cumulonimbus, anvils, storm towers, often with dramatic sides lit. |
| `breakup` | A thick or dark cloud deck over most of the sky BUT a clear gap or bright band near the horizon, so the sun gets under the deck (clearing after a storm, a deck edge). |
| `overcast` | Solid grey or flat cloud over nearly all the sky with no real gap near the horizon. |
| `haze` | Milky, washed-out, smoky or foggy sky. Sun is a dim disc or invisible, little contrast; no clear cloud shapes. |
| `precip` | Rain, snow, falling streaks or virga clearly visible, or water drops on the lens. |
| `unusable` | Frame is black, frozen, pointing at the ground/buildings, or the sky isn't visible. |

## Other fields (judge on frame C unless stated)

- `cover_a`, `cover_c`: cloud cover 0-100 (percent of visible sky).
- `layers_c`: list of cloud levels seen in C, any of `"low"`, `"mid"`, `"high"`; empty list if clear.
- `horizon_gap_a`: `true` if in frame A the sky right above the horizon toward the sun is clear or bright (light can get through), else `false`.
- `clouds_lit`: are cloud undersides/edges coloured by the sun in C? `"none"`, `"some"`, `"vivid"`. Use `"none"` when there are no clouds.
- `peak_color`: strongest sunset colour in C: `"none"`, `"yellow"`, `"orange"`, `"red"`, `"pink"`, `"purple"`.
- `color_extent`: how much of the sky in C is coloured: `"none"`, `"horizon"` (thin band), `"partial"`, `"most"`.
- `glow`: 0-10 intensity of the colour in C (0 grey, 5 a nice normal sunset, 10 spectacular).
- `haze`: 0-3 (0 crisp, 3 heavy smoke/haze/fog).
- `sun_visible_b`: `true` if the sun disc or a bright sun spot is visible in B.
- `beauty`: 0-100 how beautiful the C frame is as a sunset photo, as a person would rate it.
  Anchors: a grey nothing evening 5-15; a clean clear-sky glow 45-60; good coloured clouds 65-80; a sky on fire 85-100.
- `note`: at most 12 words, e.g. "orange cirrus streaks over clear horizon".

## Output

One JSON object per image, one per line (JSONL), keys in this order:

```
{"img": "btv_echo_cam__2025-07-02.jpg", "type_a": "haze", "type_c": "cirrus", "cover_a": 20, "cover_c": 25, "layers_c": ["high"], "horizon_gap_a": true, "clouds_lit": "vivid", "peak_color": "red", "color_extent": "partial", "glow": 7, "haze": 2, "sun_visible_b": true, "beauty": 72, "note": "red sun in smoke, pink cirrus streaks"}
```

## Common mistakes (added after the first pass)

- **Dirty or wet lens, glare, flare streaks are not `haze`.** Bolton's lens is often smudged: if the sky behind
  the smudge is clear with a glow band, it is `bluebird`. `haze` means the air itself is milky/smoky/foggy.
- **A cloud deck with texture and lit edges is not `overcast`.** Rows or patches of cloud with gaps or bright
  edges are `mid_broken` (or `breakup` if the gap is at the horizon). `overcast` is flat and featureless.
- When the C frame has real orange/pink/red colour, double-check you did not pick `overcast`/`haze`.
