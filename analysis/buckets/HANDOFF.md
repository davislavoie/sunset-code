# Handoff: sky buckets and the bucket-first forecast (2026-12-18)

Branch `claude/sunset-prediction` (furthest ahead; main and the others are behind it). Commits:
- `7e284d7`: analysis.
- `745e858`: live wiring.

Full write-up and numbers: `analysis/buckets/README.md`.

## Why

The old forecast was tuned to My ranking. The user says not to treat that as gospel: the camera was often pointed
badly, and they plan to set up their own camera. Their ideas:
1. Read cloud along 3 lines (the sun line and ±30–40°), not 1.
2. Group sunsets into types (bluebird, stormy, cirrus/"citrus", cumulonimbus, ...) and forecast the type first.
   Bluebirds are steady, easy 50–60s.

## What exists now

### Analysis (`analysis/buckets/`)

- **`TAGGING.md`**: the sky-type guide. 10 types grouped into 6 buckets: clear, canvas, puffy, breakup, grey, haze.
- **`composites.py`**: builds one image per camera-day (1h / 15m / best shot) for tagging.
- **`sky_tags.csv`**: 778 tagged camera-days. Haiku tagged them; Sonnet re-checked the 101 that clashed with the
  score.
- **`fan.py`**: the analysis version of the 3-line ICON fan.
- **`bucket_models.py`**: model comparisons.
- **`train_live.py`**: fits the live model → `ai_analysis/bucket_model.json`.

**Key findings:**
- Grey and haze evenings are almost never good.
- The HSV score rates clear evenings level with cloud-canvas ones (67th vs 68th percentile); the user ranks them
  40 vs 62.
- The ±35° lines mostly repeat the sun line. Two summaries add about +0.02 ρ:
  - the clear share across all 3 lines (`fan_clear`);
  - how much the lines disagree (`fan_spread_tot`).
- Bucket-first beats the old forecast, by most on My ranking.

### Live (`ai_analysis/`, deployed on the NUC: ai-analysis + dashboard containers rebuilt)

- **`fan.py`**: `fan_*` fields on every capture. `watch` fills the last 3 days. History is filled from 2026-09-23.
- **`skytype.py`**: qwen3-vl sky type on each sunset camera's 1h shot (a forecast input) and on each day's best
  shot (the outcome). Fields: `sky_type`, `sky_bucket`, `sky_type_cover`, `sky_type_gap`, `sky_type_model`. The
  checked tags are imported onto history's best shots (`sky_type_model = claude-tags`).
- **`buckets.py` + `bucket_model.json`**: the trees are evaluated in plain Python (no scikit-learn in the image).
  - `predict.py` uses them at the 2h and 1h shots, for days after `trained_through` (2026-12-15).
  - It writes `predicted_with = buckets`, `bucket_forecast` and `bucket_probs`.
  - The 1h sky read is never used at 2h.
- **Dashboard (Calendar → Day → Forecast):**
  - A "Sky bucket" column: chance, what the camera sees at 1h.
  - The header shows the actual bucket and the rank within it.
  - Ranking page: the bucket on the 1 hr forecast.
- **Tests:** `ai_analysis/test_buckets.py`, and bucket tests in `html_project/frontend/src/forecast.test.js`. All
  ai_analysis tests pass (51).
  - `html_project/test_backend.py` fails with `KeyError: 'zoom'`. It fails the same way on the code before these
    changes (it looks like it hits the real InfluxDB's `day_zoom`); not looked into.

**Leave-one-month-out, live features, 740 days:**

| | 2h ρ HSV | 1h ρ HSV | 2h ρ My ranking | 1h ρ My ranking |
|---|---|---|---|---|
| previous forecast | 0.591 | 0.647 | 0.178 | 0.229 |
| buckets | 0.614 | 0.677 | 0.291 | 0.278 |

## In progress

**qwen sky-type backfill on history.**
- It runs as a detached container, `sunset-skytype-backfill`, started 2026-12-18 02:20 UTC.
- At 14:10 UTC: Bolton done (231 of 237); btv underway; **404 1h shots read**.
- About 13 reads failed with Ollama HTTP 500; those shots are retried on a re-run.
- Each read takes about 70 s.

Check it:

```
docker ps --filter name=sunset-skytype-backfill
docker logs sunset-skytype-backfill 2>&1 | tail
curl -sG localhost:8086/query --data-urlencode db=sunset_images \
  --data-urlencode "q=SELECT count(sky_type) FROM sunset_images WHERE sky_type_model = 'qwen3-vl:4b' AND label =~ /^02_1h/"
```

## Update 2026-12-26

- **`buckets+sky` fitted and live** (commit `85b8368`). On the same 619 days at 1h: HSV ρ 0.696 → 0.699, beauty
  0.543 → 0.558, My ranking 0.342 → 0.358. Small, but ahead on all three. Plain `buckets` unchanged.
- **Bug fixed: outcome sky type read on the near-dark 30-min frame** (commit `010e8aa`). On dull evenings that
  frame won the best shot and qwen called it "bluebird", so most grey days since Dec 17 were typed clear. The
  read now uses the best shot up to 15 min after; the dashboard skips stored 30-min reads. A re-read ran as
  container `sunset-skytype-reread`. Re-check the live bucket hit rate after it (it read 6 of 27 before, on
  bad labels; score ρ 0.54 on 27 sunset-camera days after Dec 15).
- **Fan history backfill** runs paced: `python -m ai_analysis fan --camera all --pause 20` (container
  `sunset-fan-backfill`). Open-Meteo 429s after ~40 fast requests; with `--pause` a 429 waits 10 min and retries.
  Re-run it if it stops on the daily cap, then retrain.
- The dashboard shows each day's sunset type (pill on Day view and Ranked images, a type filter on Ranked).

### Tag review (2026-12-26, later)

- **Second opinion on all 778 tags.** Fresh Sonnet agents re-tagged every day blind (`TAGGING.md`, same
  composites). Same bucket on only **69%** of days; the main confusions are clear↔canvas, canvas↔breakup and
  grey↔breakup. Beauty ratings agree well (ρ 0.75–0.95 per batch), so tags weren't mismatched to photos.
- **Opus ruled on the 242 disagreements** blind to which tag was the original: kept the original 32%, took the
  second tagger 62%, chose a third type 7%; only 35 rulings were high-confidence. 165 labels changed.
  Every ruling: `tag_review_2026-12-26.csv`. Corrected labels plus 50 newly tagged days (Dec 16–26 and gaps):
  `sky_tags_v2.csv` (828 rows).
- **The corrected labels don't improve the forecast** (same 778 days, leave-one-month-out, old → v2):
  1h buckets HSV ρ 0.663 → 0.683 but My ranking 0.282 → 0.257; 1h buckets+sky My ranking 0.344 → 0.278;
  2h flat. So the live model stays on `sky_tags.csv`. `train_live.py --tags sky_tags_v2.csv` trains on v2.
- With v2 labels you still rank canvas above clear, by less: 57 vs 43 (was 62 vs 40).
- **Live bucket hit rate vs the Claude tags, days after Dec 15: 7 of 26.** Seven of the misses are grey↔breakup,
  the boundary the taggers disagree on most. Small, all-December sample; re-check in a month.
- Composites read photos from `PICTURES_HOST_DIR` now (they moved to /mnt/photos/sunsets);
  `composites.py --untagged` makes sets only for untagged days.

### State at end of 2026-12-26

- **Fan history backfill: done for every camera** (btv 3351, bolton 927, wcax 282 + 280 captures). The vision
  re-read of sunset types on lit shots is done too. Both job containers were removed.
- Reports from three review agents, in `analysis_export/` (gitignored):
  - `AUDIT_2026-12-26.md`: 16 findings. Top ones: **InfluxDB :8086 open on the tailnet with no password**;
    `predict.py` ignores the minute best frames (13_*_best; 52 days scored too low) and the zoom offsets.
  - `MIDDAY_FORECAST_2026-12-26.md`: a forecast-weather-only midday model (fan_clear, low cloud toward the sun,
    humidity) matches the live 2h forecast (ρ 0.68 vs 0.65 on days with fan fields). Good enough for a
    poor / maybe / good call on the Tonight card. Caveat: the stored values are near-sunset forecasts.
  - `PHONE_UX_2026-12-26.md`: 14 items; done: one camera picker, Month scrolls to the tapped day, bigger Watch live.
- Dashboard JSON is gzipped now (/api/data 12.7 MB → 1.5 MB).

### Done 2026-12-27 (commit `0de6541`, deployed)

- **Forecast history fixed:** `predict.WINDOW` includes the `13_*_best` minute frames, and daily bests and shot
  scores take the zoom offset (`store.ZOOMED_DAYS` + `day_zoom`; since 2026-12-31 the dashboard imports them from store.py).
  `train_live.py` reads `analysis_export/day_zoom.json` (export it with the other two).
  `predict --refill --since 2026-12-16` ran; older forecasts were left as made.
- **Retrained** with the complete fan history and the fixed targets (still trained through 2026-12-15, since
  `sky_tags.csv` ends there). LOMO is within ±0.01 of the old code on the same export; 1h buckets+sky
  HSV ρ 0.684 vs live 0.661, My ranking 0.339 vs 0.229.
- **Midday call on the Tonight card** (`tonight.MIDDAY`): ridge on fan_clear/low/mid/high/spread_tot + humidity,
  722 sunset-camera days, LOMO ρ 0.60 / AUC 0.74 (live 2h on the same days: 0.60 / 0.75). Sunsets only. Shown as
  "Good chance / Maybe / Poor chance of a nice sunset". A GBM was only +0.02 ρ. Caveat: fitted on near-sunset
  stored forecasts, so a noon fetch is probably a bit worse. Humidity comes from ICON (training used best_match).

### Sunset type, night of 2026-12-27 (commit `3c97197`, deployed)

The vision model's best-shot read (qwen3-vl:4b) was the dashboard's sunset type for new days, and it never
called a lit cirrus / altocumulus evening "canvas": canvas recall 0-9% on the checked history. It says
"bluebird" whenever the clouds glow (btv and wcax 2026-12-22).

- **v3 reference labels** (`sky_tags_v3.csv`, 827 camera-days; every vote in `tag_votes_v3.csv`):
  `label_set.py` makes 2x2 composites (1h, 15m, sunset, best lit shot) and a data card per day (GOES by layer,
  top height and optical depth; METAR layers; forecast). Three Haiku votes per day (`jobs/tag_job.sh`: d1, d2
  see the card, p photos only; guide `TAGGING_v3.md`), then Opus ruled the 335 days without a 3-of-3 bucket
  (`jobs/adj_job.sh`). `votes.py` combines them.
  - Agreement: d1-d2 78%, card-photo only 68%. **A blind Opus re-judge of 80 random days matched v3 on 78% and
    v2 on 81%**: these categories are only ~80% reproducible. The fuzzy edges are canvas/breakup,
    breakup/grey and puffy/canvas; better labels can't go much past that.
  - v3 buckets: canvas 298, breakup 162, grey 156, clear 130, haze 44, puffy 25, unusable 12.
- **`skyfeat.py`**: texture/colour of the sky part of a photo (blue, grey, edges, horizontal streaks,
  top-vs-horizon brightness). `imgfeat.py` caches it for history.
- **`skyfuse.py` + `skytype_model.json`**, trained by `fuse.py --soft --write` (every vote as a weighted label):
  leave-one-month-out bucket accuracy **73% on all days, 83% on clean days** (3/3 or a sure ruling); the vision
  read alone 55% on the 119 days it has. Per camera 72-75%. Single sources: texture 66%, GOES 60%, HSV colour 59%,
  METAR 54%, vision pre-shot reads 54%. The forecast adds nothing and is left out.
  Live and training features match exactly (checked on 16 days).
- Deployed: v3 imported onto history's best shots (`claude-tags`); `skyfuse` runs in watch for the last day.
  Dashboard pill says how sure the call is and what the vision model alone said.
- The vision read's cross-check (896 px, re-ask with the GOES figure) fixes btv/wcax Dec 22 and Mar 16, but the
  small model gives in to the hint on clear days too (2025-10-11, 2026-11-25 became mid_broken/breakup). Fine
  as an opinion, which is all it is now.
- **Bucket forecast on v3 labels: mixed** (2h vs My ranking ρ 0.35 vs 0.29; 1h buckets+sky worse vs HSV), and it
  would move `trained_through` to Dec 27. Live forecast left on `sky_tags.csv`.
- **Out of time, trained through Dec 15, Dec 16-27: 27 of 37 right (73%)**; the vision read 13 of 22. Every
  miss is a boundary call (breakup vs canvas/grey; haze vs grey on Bolton's smudged lens).
- Tried and dropped (all within noise or worse, leave-one-month-out, soft labels): texture on 3 more frames
  (A, 5m pre, 5m post) and GOES at sunset (71.2% / 80.0% clean); derived GOES contrasts (72.6% / 81.9%);
  dropping vision, METAR, HSV or GOES (69.7-72.9%); depth 2/4, more regularisation. Shipped: 73.1% / 82.7%.
- **The 1h sky read** (`fuse1h.py`): the same approach on the 1h frame, against the votes' `type_a`, scores
  64.9% vs the vision model's 54.5% (79% on unanimous days). As a bucket-forecast input it adds little
  (1h ρ vs HSV 0.684 → 0.692; the vision 1h read itself adds ~0 over no read). Not shipped; it would make the
  Forecast tab's 1h "what the camera sees" column more accurate if wanted.
- The host venv moved: `/tmp/sv` lost files to /tmp cleanup. Use `~/.cache/sunset-venv`.
- Headless tagging: `claude -p` needs `--setting-sources project` because `~/.claude/settings.json` has an
  invalid `"mcp__*"` allow rule (Claude Code refuses to start with it).

### Done 2026-12-28 (deployed: captures, ai-analysis, dashboard)

- **Capture date bug fixed** (`22e2249`): `sunset_time` defaulted to `date.today()` (UTC, fixed at import); a
  restart between midnight UTC and a summer sunset scheduled tomorrow, and post-sunset shots went into
  tomorrow's folder. Now `helpers.local_today()` (camera's TIMEZONE).
- **Ollama**: reads time out at 300 s (real reads take 70-200 s) and a timeout ends that step's pass; the model
  pull gives up after 10 silent minutes.
- **Track records** (`cca073e`): `midday.py` logs the Tonight card's call once a day per sunset camera between
  11:00 and 2 h before sunset (measurement `midday_call`, with its cloud inputs); `skyfuse` also writes
  `sky_type_fused`, which tag imports don't overwrite. `python -m ai_analysis track` reports both.
- **Quick rate** (My ranking): one unreviewed day at a time, Dud/Meh/Nice/Great/On fire (10-90), Skip/Undo,
  keys 1-5. 157 of 432 btv days were rated.
- **Phone fixes**: dots + 7-day average on the score chart, forecast accuracy table, whole-number scores
  everywhere, low/mid/high cloud words, side-by-side selects, two colour chips, Year jump bar, call meaning,
  44 px tap targets.
- First live combined sunset types (Dec 28): wcax overcast 90%, Bolton haze 97% (summit in the low deck); btv
  none (every shot view_blocked).

### Vision model benchmark, night of 2026-12-28 (64 GB RAM)

`bench_vision.py` (runs in the ai-analysis container) reads each labelled day's best lit shot (896 px, the
outcome prompt, no hint); `bench_report.py` scores it. Results in `bench/`. 46-51 clean v3 days:

| | right | clear | canvas | median s/read |
|---|---|---|---|---|
| qwen3-vl:30b (MoE, CPU) | 23/46 | 1/9 | 7/17 | 114 |
| qwen3-vl:4b (CPU) | 23/46 | 6/9 | 2/17 | 73 |
| qwen3-vl:4b (Iris Xe, Vulkan) | 27/51 | | | 31 |
| combined classifier (held out) | 37/46 | | | |

- The 30B is no better overall (better on canvas, calls clear evenings "haze"), and right on only 1 of the
  combined classifier's misses: not worth a 45 h CPU backfill. qwen3-vl:8b was slower than both (417 s).
  Both deleted; the 4B stays.
- **The Iris Xe is on** (`OLLAMA_IGPU_ENABLE`, /dev/dri): the 4B agrees with the CPU on 49/51 days at 2.3x
  speed. It returns garbage for the 30B: test any other model before using it on the iGPU.
- Ollama: 28 GB cap, 2 models loaded, 4k context. Watch loop reads only the last 3 days (audit 12, `e1390b2`).
- An eGPU over Thunderbolt 4 (NVIDIA, 16-24 GB) would make reads ~2-5 s and a 30B-class backfill an hour.

### Done 2026-12-29

- **InfluxDB bound to 127.0.0.1** (audit's top finding; `~/Documents/influxdb/compose.yml`, not in git). Every
  container uses `http://influxdb:8086` on the `influx` network; the only port users in 72 h of logs were the host
  crons (geotag, tracy refresh) and curl, all on localhost. `influx -host 100.107.153.41` no longer works: use
  `influx` (localhost) on the NUC, or `ssh -L 8086:localhost:8086 nuc12` from elsewhere. The web apps (Grafana :3000,
  dashboard :8502, track-map :8090/:8092, tracy :8094, Immich :2283) still work over the tailnet. To undo: put
  the port back to `"8086:8086"` and `docker compose up -d` there (or add auth instead).
- **Audit 5-7, 9, 13 done** (deployed: dashboard, ai-analysis, imageserver):
  - 5: `/api/image-proxy` serves .jpg/.png under the photos folder only (404 for folders and other files).
  - 6: the image server is `imageserver/serve.py` (photos only, no folder listings) instead of `http.server`.
    Port 8080 stays open on the tailnet: browsers load the stored image urls straight from it.
  - 7: `/api/data` and `/api/vote` refuse a camera that isn't in InfluxDB (`known_cameras()`), so junk names
    don't fill the cache.
  - 9: Add-camera inserts the service as text at the end of `services:` (comments kept); dropped `PICTURES_PATH`.
  - 13: deleted the 1,072 old 11_/12_ points and 1,138 PNGs (66 of them had no point); removed
    `drop-ranked`, `store.is_raw_capture` and the backend's label filter. The analysis scripts still skip
    11_/12_ rows, since exports made before today hold them.
  - `html_project/test_backend.py` passes (18) in the dashboard image; the old `KeyError: 'zoom'` is gone.
- **Rest of the audit done** (deployed: dashboard, ai-analysis, all 4 captures):
  - 14: thumbnails are written to a temp file of their own (`tempfile.NamedTemporaryFile`).
  - 15: the dashboard prunes thumbnails whose photo is gone, at start and daily (`prune_thumbs`; skipped if the
    photo folder is empty, i.e. the drive isn't mounted).
  - 16: `/api/minutes` gives 400 on a bad date; the dashboard runs on waitress (8 threads), not Flask's dev server.
  - Dead code: `generate_ranked_image.py` deleted, matplotlib out of the image (and 7 packages from
    `constraints.txt`), the commented test main gone, `draw_overlay` and its helpers moved into
    `tests/sunset_process_testing.py` (the only user), and the backend uses `ai_analysis.weather.parse_env`.
  - Tests: backend 21, ai_analysis 69, all pass.

### Night of 2026-12-30

- **Combined 1h sky read live** (`ai_analysis/sky1h.py`, `sky1h_model.json`, fitted by `fuse1h.py --write` on the
  690 v3-voted days): GOES, METAR, HSV, texture and the vision quality read of the 1h shot. LOMO 64.9% vs the
  vision model's 54.5% (79% on unanimous days). Fields `sky1h_type/bucket/probs` on the 1h shot; the shot's own
  `sky_type` stays the vision read because the bucket forecast was trained on it. Watch refills the last day each
  pass; history filled (`python -m ai_analysis sky1h --camera all`: 796 shots; in-sample on training days).
  The Forecast tab's "camera sees ..." uses it (falls back to the vision read). Live = training features on 16
  random shots.

- **Live sunset-type check, Dec 28-30** (the combined classifier went live Dec 28; it never saw these days).
  Tagged with the v3 pipeline (label_set.py, batch b36: 3 Haiku votes, Opus on the 4 disputed days a19;
  `sky_tags_v3.csv` now 838 days): **7 of 10 right** (70%, LOMO said 73%). Misses: btv Dec 30 called overcast at
  27% (ref cirrus, 3 of 3); wcax sunrise Dec 28 cirrus vs overcast; wcax sunrise Dec 30 haze vs precip. Bolton Dec 29
  is "unusable" (snow/ice on the lens all evening) and the classifier said haze 67%: it has no way to say "lens
  blocked". Tiny sample; repeat around Jan 19 with `track`.

- **Fresh audit** (`analysis_export/AUDIT_2026-12-31.md`, gitignored): healthy; fixed 1-8, deployed:
  - 1: a raising frame grab crashed the capture cycle (`photo_filename` unset in the except) and lost the
    night's minute-frame best; now it logs and carries on (checked: the old code dies, the new one finishes).
  - 2: Admin → Config refuses settings that would crash-loop a capture container (non-number LAT/LON/ALTITUDE,
    MODE not sunset/sunrise, line breaks): `config_error`.
  - 3: the dashboard imports `exclusion`, `GLASS_BONUS` and `zooms` (ZOOMED_DAYS + day_zoom) from
    `ai_analysis/store.py`; no more hand-synced copies.
  - 4: watch runs `predict.fill` for the last 3 days only (was every day of history each pass, 4.2 s for btv).
  - 5, 6: `imageserver/test_serve.py`; the image server sends the cache-forever header only with a 200.
  - 7, 8: `/api/data` no longer turns internal KeyErrors into "unknown camera"; `/api/cameras` and the image
    proxy lost their duplicate checks.
  - Not done (9): the bad-view rule still rereads every capture each pass (4.6 s for btv); fine at this load.
  - Correction: the midday call does not read the whole history each pass (only `track` does).

- **Dashboard bug hunt** (headless Chromium in `~/.cache/sunset-venv` + `~/.cache/ms-playwright`; every page and
  tab on desktop and iPhone size, then a click-through with all non-GET requests blocked). No JavaScript errors
  anywhere. Fixed and deployed:
  - Quick rate: Ctrl/Cmd/Alt+1-5 (switching browser tabs) also rated the day, and a held key rated several.
  - Calendar: a bad `date=` (2026-13-45 showed Feb 14 2027) or `view=` (blank page) falls back to the default.
  - Score tracker: phone date labels overlapped (`monthTicks(..., maxTicks)`); "Total images" is "Days".
  - Day view colour breakdown: "Pink/Purple 1.1 pts" wrapped into two broken lines.
  - API: JSON bodies that aren't objects (`[1]`, `"x"`, bad JSON) gave 500 on /api/vote, /api/camera-requests
    and the admin writes (`json_body()`); /api/hist without a valid `ts` gave 500. Now 400s, with a test.
  - Phone: the More menu had no way to close but its Collapse button (taps beside it went to the page, and it
    covered the Best/Stats tabs); now a dimmed backdrop closes it.
  - Day view: arrow keys under the fullscreen photo changed the shot hidden behind it; Alt/Ctrl/Cmd+arrows
    (Alt+Left = Back) stepped it too.
  - Frontend tests: `npm test` needs `sunset_code/hsv_score.json`, outside the Docker build context:
    `docker build --target frontend -t sunset-frontend-test . && docker run --rm -v "$PWD/sunset_code":/sunset_code:ro sunset-frontend-test npm test`
    (19 pass).
  - Open: btv 2026-04-23 has 10 captures whose photos were deleted (broken tile in the Year view; `cleanup`
    lists them). `python -m ai_analysis cleanup --camera btv_echo_cam --delete` removes the rows; not run.

## Next steps (in order)

1. Rate days with Quick rate (a few hundred), then refit the forecast against My ranking as the target.
2. After ~3 weeks: `python -m ai_analysis track`: is "good" from the midday call right about half the time?
   Does the combined sunset type match new hand tags (re-tag with `label_set.py` + `jobs/` + `votes.py`)?
3. The 2026-12-26 audit is fully done.

## Older next steps

1. **Fit the `buckets+sky` variant.** It needs 300+ 1h shots with a qwen read, which there are now. Ideally wait
   for the backfill to finish first.
   - The host has no pandas, so make a throwaway venv:
     `python3 -m venv /tmp/sv && /tmp/sv/bin/pip install pandas scikit-learn scipy numpy requests pillow influxdb`.
   - Export the data:
     ```
     mkdir -p analysis_export
     curl -sG localhost:8086/query --data-urlencode db=sunset_images --data-urlencode "q=SELECT * FROM sunset_images" -o analysis_export/sunset_images.json
     curl -sG localhost:8086/query --data-urlencode db=sunset_images --data-urlencode "q=SELECT * FROM my_rank" -o analysis_export/my_rank.json
     ```
   - Train: `/tmp/sv/bin/python analysis/buckets/train_live.py`. It prints the leave-one-month-out check against
     the live forecast.
   - Keep `buckets+sky` only if it beats `buckets` at 1h. Tags from qwen are noisier than the Haiku/Sonnet tags
     the +9-point bucket-accuracy gain was measured on.
   - Retraining moves `trained_through` forward. Commit `bucket_model.json`, then
     `docker compose -f docker-compose.existing-infra.yml up -d --build --no-deps ai-analysis`.
2. **Backfill the fan for all of history** once Open-Meteo's historical-forecast API stops returning 429:
   `python -m ai_analysis fan --camera all` (with CONFIG_DIR=config INFLUXDB_HOST=localhost from the host), then
   retrain. The fan currently rests on 3 months.
3. **Watch the honest track record.** Days after 2026-12-15 are out of sample. The dashboard's Forecast footer
   and the `predicted_with = buckets` shots show how it does live.
4. **Tag new days for training.** Tag the best shots with the agents (`composites.py` → `TAGGING.md`, Haiku plus
   a Sonnet review of clashes), or rely on qwen's best-shot read. Append the tags to `sky_tags.csv`, which
   `train_live.py` reads for the target bucket. Puffy and towering need more examples.
5. **Ideas not done:**
   - Rank the dashboard's daily list within each bucket (the Forecast header does it per day already).
   - A bucket filter on the Ranking page.
   - A sunrise-specific model (the sunrise camera's 1h shot is dark, so it gets no sky read).

## Gotchas

- Open-Meteo's historical-forecast API returned 429 for hours on 2026-12-17. The plain forecast API only covers
  about the last 85 days. `fan.py` tries both.
- There is no rebuild webhook any more: pushing doesn't deploy. Rebuild the containers yourself.
- qwen reads compete for one Ollama (28 GB cap, 2 models loaded): `sky.py`, `skytype.py` in `watch`, and any backfill. They queue.
- A bad sky tag is the commonest error. Bolton's smudged lens reads as "haze"; a textured lit deck reads as
  "overcast". `TAGGING.md` and the qwen prompt both warn about this.
- `analysis_export/` is gitignored. Recreate it from InfluxDB as above.
