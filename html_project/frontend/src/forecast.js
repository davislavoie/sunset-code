// Sunset forecast helpers (ai_analysis/predict.py writes the forecast on each pre shot).
// A day's actual result is its best score from 15 min before to 30 min after sunset, as a
// percentile of the earlier days' bests: the same scale the forecast predicts.

const WINDOW = /^(05|06|07|08|09|10)_/;
const MIN_DAYS = 10;
// Same cut points as ai_analysis/predict.py (percentile 0-100).
export const CALLS = [
  [80, "banger"],
  [60, "good"],
  [35, "maybe"],
  [0, "poor"],
];
export const callFor = (pct) => CALLS.find(([cut]) => pct >= cut)[1];
/** What each call means, in a line: where among this camera's past days the evening should land. */
export const CALL_MEANING = {
  banger: "should be one of this camera's best fifth of evenings",
  good: "should beat most of this camera's evenings (top 40%)",
  maybe: "about an average evening for this camera: could go either way",
  poor: "likely one of this camera's duller evenings (bottom third)",
};
export const CALL_TONE = { banger: "success", good: "success", maybe: "warning", poor: "destructive" };

const baseLabel = (label) => (label ?? "").split("/").pop();

/** {date: best in-window score} from all_data rows (Score is already 0 for shots that don't count). */
export function dailyBests(allData) {
  const best = {};
  for (const r of allData) {
    if (!WINDOW.test(baseLabel(r.Label))) continue;
    best[r.Date] = Math.max(best[r.Date] ?? 0, r.Score ?? 0);
  }
  return best;
}

/** The day's actual percentile (0-100) among earlier days, or null without enough history. */
export function actualPct(bests, date) {
  if (bests[date] == null) return null;
  const earlier = Object.entries(bests).filter(([d]) => d < date).map(([, v]) => v);
  if (earlier.length < MIN_DAYS) return null;
  return (100 * earlier.filter((v) => v <= bests[date]).length) / earlier.length;
}

/** Hit = same call, Close = one call off, Miss = further. */
export function accuracy(predictedPct, actual) {
  if (predictedPct == null || actual == null) return null;
  const order = CALLS.map(([, c]) => c);
  const off = Math.abs(order.indexOf(callFor(predictedPct)) - order.indexOf(callFor(actual)));
  return { verdict: off === 0 ? "Hit" : off === 1 ? "Close" : "Miss", points: Math.round(Math.abs(predictedPct - actual)) };
}
export const VERDICT_TONE = { Hit: "success", Close: "warning", Miss: "destructive" };

const HORIZON = /^(0[1-6])_(\w+?)_pre/;
/** "02_1h_pre..." -> "02_1h_pre", or null for shots that carry no forecast. */
export const horizonOf = (label) => {
  const m = HORIZON.exec(baseLabel(label));
  return m ? `${m[1]}_${m[2]}_pre` : null;
};

/** Per horizon across all days: {horizon: {days, hit, close, miss}}. */
export function summary(allData) {
  const bests = dailyBests(allData);
  const out = {};
  for (const r of allData) {
    const h = horizonOf(r.Label);
    const acc = h && r.Forecast && accuracy(r.Forecast.pct, actualPct(bests, r.Date));
    if (!acc) continue;
    const s = (out[h] ??= { days: 0, Hit: 0, Close: 0, Miss: 0 });
    s.days += 1;
    s[acc.verdict] += 1;
  }
  return out;
}

// ---- Sky buckets (ai_analysis/skytype.py, buckets.py) ----
// Each evening falls in one of these; a score means different things in each (a 55 is normal for a clear
// evening, a dud for a canvas one), so a day is also ranked against earlier days of its own bucket.
export const BUCKETS = {
  clear: "Clear",
  canvas: "Cloud canvas",
  puffy: "Puffy cloud",
  breakup: "Breakup",
  grey: "Grey",
  haze: "Haze / fog",
  unusable: "No view",
};
export const BUCKET_TONE = { clear: "success", canvas: "success", puffy: "success", breakup: "warning", grey: "destructive", haze: "destructive" };
export const bucketName = (b) => BUCKETS[b] ?? b;
// The finer sky types inside the buckets (analysis/buckets/TAGGING.md), in bucket order.
export const SKY_TYPES = {
  bluebird: "Bluebird",
  cirrus: "Cirrus",
  mid_broken: "Mid-level clouds",
  cumulus: "Cumulus",
  towering: "Storm towers",
  breakup: "Breakup",
  overcast: "Overcast",
  precip: "Rain / snow",
  haze: "Haze",
  unusable: "No view",
};
export const skyTypeName = (t) => SKY_TYPES[t] ?? (t ? t.replaceAll("_", " ") : "");
const MIN_BUCKET_DAYS = 5;

/** {date: bucket} from the sky type read on each day's best sunset-window shot. */
export function dayBuckets(allData) {
  const out = {};
  for (const r of allData) {
    // Not the vision model's read of the near-dark 30-min frame (it says "bluebird" on grey evenings).
    const dark = /^10_/.test(baseLabel(r.Label)) && r.SkyType?.model !== "claude-tags";
    if (r.SkyType?.bucket && WINDOW.test(baseLabel(r.Label)) && !dark) out[r.Date] = r.SkyType.bucket;
  }
  return out;
}

/** The day's percentile (0-100) among earlier days of the same bucket, or null with fewer than 5 of them. */
export function bucketPct(bests, buckets, date) {
  const b = buckets[date];
  if (!b || bests[date] == null) return null;
  const earlier = Object.entries(bests)
    .filter(([d]) => d < date && buckets[d] === b)
    .map(([, v]) => v);
  if (earlier.length < MIN_BUCKET_DAYS) return null;
  return (100 * earlier.filter((v) => v <= bests[date]).length) / earlier.length;
}

/** [[bucket, probability], ...] most likely first. */
export const rankedProbs = (probs) => Object.entries(probs ?? {}).sort(([, a], [, b]) => b - a);
