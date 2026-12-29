// Quick rate (My ranking): one day you haven't reviewed at a time, big, with five buttons. Built for rating a
// few hundred days on a phone in an evening: your ranking is what the forecast is measured against, and only a
// small share of days have one. Saves through the same my_rank point as the full list.

import { useEffect, useMemo, useState } from "react";
import { SkipForward, Undo2 } from "lucide-react";
import { thumb } from "../api.js";
import { captureName } from "../DayDetail.jsx";
import Img, { SIZES } from "../Img.jsx";
import SkyTypePill from "../SkyTypePill.jsx";

// Anchors as in analysis/buckets/TAGGING.md's beauty scale.
export const LEVELS = [
  [10, "Dud", "grey, nothing"],
  [30, "Meh", "a little colour"],
  [50, "Nice", "a clean glow"],
  [70, "Great", "coloured clouds"],
  [90, "On fire", "the sky lit up"],
];

/** A stable shuffle (by date), so the queue mixes seasons and doesn't reorder between visits. */
export function queueOrder(dates) {
  const h = (s) => [...s].reduce((a, c) => (Math.imul(a ^ c.charCodeAt(0), 2654435761) >>> 0), 2166136261);
  return [...dates].sort((a, b) => h(a) - h(b) || (a < b ? -1 : 1));
}

export default function QuickRate({ rows, frames, skyTypes, save, onDone }) {
  const queue = useMemo(() => queueOrder(rows.filter((r) => r.auto).map((r) => r.date)), []); // fixed for the visit
  const byDate = useMemo(() => Object.fromEntries(rows.map((r) => [r.date, r])), [rows]);
  const [pos, setPos] = useState(0);
  const [history, setHistory] = useState([]); // [{date, saved}] for Undo
  const [frameTs, setFrameTs] = useState(null);
  const date = queue[pos];
  const r = date && byDate[date];
  const dayFrames = (frames[date] ?? []).filter((f) => !/^0[1-3]_/.test(f.Label)); // the sunset window
  const shown = dayFrames.find((f) => f.ts === frameTs) ?? dayFrames.find((f) => f.ts === r?.ts) ?? dayFrames[0];

  useEffect(() => setFrameTs(null), [date]);
  // Load the next day's photo before it's needed.
  useEffect(() => {
    const next = queue[pos + 1] && byDate[queue[pos + 1]];
    if (next) new Image().src = thumb(next.url, 960);
  }, [pos]);

  const rate = (score) => {
    if (!r || !shown) return;
    save({ date, ts: shown.ts, label: shown.Label, url: shown.Image, score });
    setHistory((h) => [...h, { date, saved: true }]);
    setPos((p) => p + 1);
  };
  const skip = () => {
    setHistory((h) => [...h, { date, saved: false }]);
    setPos((p) => p + 1);
  };
  const undo = () => {
    const last = history.at(-1);
    if (!last) return;
    if (last.saved) save({ ...byDate[last.date], score: -1 });
    setHistory((h) => h.slice(0, -1));
    setPos((p) => p - 1);
  };

  useEffect(() => {
    const onKey = (e) => {
      if (e.target.closest?.("input, textarea")) return;
      const n = Number(e.key);
      if (n >= 1 && n <= 5) rate(LEVELS[n - 1][0]);
      else if (e.key === "s" || e.key === "ArrowRight") skip();
      else if (e.key === "u" || e.key === "Backspace") undo();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const rated = history.filter((h) => h.saved).length;
  if (!r || !shown) {
    return (
      <div className="quickrate-done">
        <h2>All caught up</h2>
        <p className="muted">{rated ? `You rated ${rated} days this time.` : "Every day here has your rating."}</p>
        <button className="btn" onClick={onDone}>Back to the list</button>
      </div>
    );
  }

  return (
    <div className="quickrate">
      <div className="quickrate-head">
        <span>
          <strong>{longDate(date)}</strong> · {captureName(shown.Label)}
        </span>
        <SkyTypePill sky={skyTypes[date]} />
        <span className="muted quickrate-count">{queue.length - pos} left · {rated} rated</span>
      </div>
      <Img className="quickrate-photo" src={thumb(shown.Image, 960)} alt={`Sunset on ${date}`} {...SIZES.photo} />
      {dayFrames.length > 1 && (
        <div className="quickrate-strip" role="group" aria-label="Pick the frame that shows it best">
          {dayFrames.map((f) => (
            <button key={f.ts} className={`myrank-frame${f.ts === shown.ts ? " active" : ""}`} onClick={() => setFrameTs(f.ts)}
              aria-label={captureName(f.Label)} aria-pressed={f.ts === shown.ts}>
              <Img src={thumb(f.Image)} loading="lazy" alt="" {...SIZES.photo} />
            </button>
          ))}
        </div>
      )}
      <div className="quickrate-levels">
        {LEVELS.map(([score, name, hint], i) => (
          <button key={score} className={`quickrate-level level-${i + 1}`} onClick={() => rate(score)}>
            <span className="quickrate-name">{name}</span>
            <span className="quickrate-hint">{hint}</span>
          </button>
        ))}
      </div>
      <div className="quickrate-actions">
        <button className="btn" onClick={undo} disabled={!history.length}><Undo2 size={16} /> Undo</button>
        <span className="muted hide-mobile">Keys: 1-5 rate · S skip · U undo</span>
        <button className="btn" onClick={skip}>Skip <SkipForward size={16} /></button>
      </div>
    </div>
  );
}

const longDate = (iso) =>
  new Date(`${iso}T12:00`).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: "numeric" });
