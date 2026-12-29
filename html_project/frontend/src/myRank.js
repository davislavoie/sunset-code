// Ordering helpers for the My ranking page (and the Score tracker's trend line).

const round = (x) => Math.round(x * 100) / 100;
export const byScore = (a, b) => b.score - a.score || (a.date < b.date ? 1 : -1);

/** Arrow press: to the next half point up (dir -1) or down (dir 1), kept within 0-100. */
export const step = (score, dir) =>
  Math.min(100, Math.max(0, (dir < 0 ? Math.floor(score * 2) + 1 : Math.ceil(score * 2) - 1) / 2));

/** The auto ranking's best shot per day: {date: ranked image}. */
function bestByDay(rankedImages) {
  const best = {};
  for (const r of rankedImages) if (!best[r.Date] || r.Score > best[r.Date].Score) best[r.Date] = r;
  return best;
}

/** The auto ranking's score per day ({date: score}; 0 where the day's best shot is ruled out). */
export function autoScores(rankedImages) {
  return Object.fromEntries(Object.entries(bestByDay(rankedImages)).map(([d, b]) => [d, b.Excluded ? 0 : round(b.Score)]));
}

/** One row per day: your saved pick, else the auto ranking's best frame and score (auto: true). */
export function withAuto(ranks, frames, rankedImages) {
  const best = bestByDay(rankedImages);
  const mine = Object.fromEntries(ranks.map((r) => [r.date, r]));
  return Object.keys(frames).map((date) => {
    if (mine[date]) return mine[date];
    const b = best[date];
    const f = frames[date].find((x) => x.Image === b?.["Raw Image"]) ?? frames[date].find((x) => /^07_/.test(x.Label)) ?? frames[date][0];
    return { date, ts: f.ts, label: f.Label, url: f.Image, score: b && !b.Excluded ? round(b.Score) : 0, auto: true };
  });
}

/** A stable shuffle (by date), so the queue mixes seasons and doesn't reorder between visits. */
export function queueOrder(dates) {
  const h = (s) => [...s].reduce((a, c) => (Math.imul(a ^ c.charCodeAt(0), 2654435761) >>> 0), 2166136261);
  return [...dates].sort((a, b) => h(a) - h(b) || (a < b ? -1 : 1));
}

/** Adds avg: the mean score of the days in the 7 days up to each point. */
export function withRollingAverage(points, days = 7) {
  let start = 0;
  let sum = 0;
  return points.map((p, i) => {
    sum += p.value;
    while (p.date - points[start].date >= days * 864e5) sum -= points[start++].value;
    return { ...p, avg: sum / (i - start + 1) };
  });
}
