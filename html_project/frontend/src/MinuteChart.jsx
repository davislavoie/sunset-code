// The day's score over time around sunset/sunrise: every capture, plus a frame every minute from 15 min before
// to 30 min after where sunset_code's minute frames ran. Thin lines under it: each color's share of the photo.
// A marker follows the photo shown above; clicking a capture's dot shows that photo.

import { useEffect, useState } from "react";
import { LinePath } from "@visx/shape";
import { scaleLinear } from "@visx/scale";
import { ParentSize } from "@visx/responsive";
import { getJson } from "./api.js";
import { captureName } from "./DayDetail.jsx";
import { COLOR_META } from "./ScoreBreakdown.jsx";
import { COLORS } from "./scoring.js";
import useMobile from "./useMobile.js";

const M = { top: 10, right: 12, bottom: 34, left: 44 };
const Y_TICKS = [0, 25, 50, 75, 100];
const when = (m, event) => (m === 0 ? `at ${event}` : `${Math.abs(m)} min ${m < 0 ? "before" : "after"} ${event}`);

/** dayImages: the day's captures (sorted); current: the one shown above; onSelect(index) shows another. */
export default function MinuteChart({ camera, date, dayImages, current, onSelect, event }) {
  const [rows, setRows] = useState([]);
  const [hover, setHover] = useState(null);
  // Phones: the score line alone, and an x label every hour plus sunset and the end.
  const mobile = useMobile();
  useEffect(() => {
    getJson(`/api/minutes?camera=${encodeURIComponent(camera)}&date=${date}`).then(setRows, () => setRows([]));
  }, [camera, date]);

  // Minutes are counted from the at-sunset/sunrise capture.
  const zero = Date.parse(dayImages.find((img) => /^07_/.test(img.Label))?.ts ?? "");
  if (Number.isNaN(zero)) return null;
  const minuteOf = (ts) => Math.round((Date.parse(ts) - zero) / 60000);

  const byMinute = new Map();
  for (const r of rows) {
    byMinute.set(minuteOf(r.time), { score: r.score, colors: COLORS.map((c) => 100 * (r[`${c}_coverage`] ?? 0)) });
  }
  dayImages.forEach((img, index) => {
    const b = img.Breakdown;
    byMinute.set(minuteOf(img.ts), {
      score: img["HSV Score"] ?? img.Score,
      colors: COLORS.map((c) => 100 * (b?.[`${c}_coverage`] ?? 0)),
      label: img.Label,
      index,
    });
  });
  const points = [...byMinute].map(([minutes, p]) => ({ minutes, ...p })).sort((a, b) => a.minutes - b.minutes);
  if (points.length < 2) return null;

  const best = points.reduce((a, b) => (b.score > a.score ? b : a));
  const now = current ? points.find((p) => p.minutes === minuteOf(current.ts)) : null;
  const first = points[0].minutes, last = points.at(-1).minutes;
  const xTicks = [];
  for (let m = Math.ceil(first / 15) * 15; m <= last; m += 15) if (!mobile || m % 60 === 0 || m === 0 || m === last) xTicks.push(m);

  return (
    <div className="detail minute-chart">
      <div className="detail-title">
        <h3>{`Score through the ${event}`}</h3>
        <span>{mobile ? `Peak ${Math.round(best.score)}/100 ${when(best.minutes, event)}` : `Peak ${Math.round(best.score)}/100 ${when(best.minutes, event)}${rows.length ? " · a frame every minute from 15 before to 30 after" : ""}`}</span>
      </div>
      {!mobile && <div className="minute-chart-legend">
        <span><i style={{ background: "var(--sun)" }} /> Score</span>
        {COLORS.map((c, k) => <span key={c}><i style={{ background: COLOR_META[c].swatch }} /> {COLOR_META[c].label} {k === 0 ? "(% of photo)" : ""}</span>)}
      </div>}
      <div className="minute-chart-plot">
        <ParentSize>
          {({ width, height }) => {
            if (!width) return null;
            const x = scaleLinear({ domain: [first, last], range: [M.left, width - M.right] });
            const y = scaleLinear({ domain: [0, 100], range: [height - M.bottom, M.top] });
            const nearest = (e) => {
              const m = x.invert(e.clientX - e.currentTarget.getBoundingClientRect().left);
              return points.reduce((a, b) => (Math.abs(b.minutes - m) < Math.abs(a.minutes - m) ? b : a));
            };
            return (
              <>
                <svg width={width} height={height} onMouseMove={(e) => setHover(nearest(e))} onMouseLeave={() => setHover(null)}
                  onClick={(e) => { const p = nearest(e); if (p.index != null) onSelect?.(p.index); }}>
                  {Y_TICKS.map((t) => (
                    <g key={t}>
                      <line className="hsv-hist-grid" x1={M.left} x2={width - M.right} y1={y(t)} y2={y(t)} />
                      <text className="hsv-hist-tick" x={M.left - 6} y={y(t) + 3} textAnchor="end">{t}</text>
                    </g>
                  ))}
                  {xTicks.map((t) => (
                    <g key={t}>
                      <line className="hsv-hist-grid" x1={x(t)} x2={x(t)} y1={M.top} y2={height - M.bottom} />
                      <text className="hsv-hist-tick" x={x(t)} y={height - M.bottom + 13} textAnchor="middle">{t === 0 ? event : mobile && t % 60 === 0 ? `${t / 60}h` : t > 0 ? `+${t}` : t}</text>
                    </g>
                  ))}
                  <text className="hsv-hist-axis-label" x={(M.left + width - M.right) / 2} y={height - 3} textAnchor="middle">{`Minutes from ${event}`}</text>
                  {!mobile && <text className="hsv-hist-axis-label" transform={`translate(11 ${(M.top + height - M.bottom) / 2}) rotate(-90)`} textAnchor="middle">Score (0-100)</text>}

                  {!mobile && COLORS.map((c, k) => (
                    <LinePath key={c} data={points} x={(p) => x(p.minutes)} y={(p) => y(p.colors[k])} stroke={COLOR_META[c].swatch} strokeWidth={1} strokeOpacity={0.7} />
                  ))}
                  <LinePath data={points} x={(p) => x(p.minutes)} y={(p) => y(p.score)} stroke="var(--sun)" strokeWidth={2} />
                  {points.filter((p) => p.label).map((p) => (
                    <circle key={p.minutes} className="minute-chart-dot" cx={x(p.minutes)} cy={y(p.score)} r={3.5} />
                  ))}

                  {/* The photo shown above: slides along when you click through them. */}
                  {now && (
                    <g className="minute-chart-now" style={{ transform: `translate(${x(now.minutes)}px, 0)` }}>
                      <line x1={0} x2={0} y1={M.top} y2={height - M.bottom} />
                      <circle cx={0} cy={y(now.score)} r={5.5} />
                    </g>
                  )}
                  {hover && <line className="hsv-hist-cursor" x1={x(hover.minutes)} x2={x(hover.minutes)} y1={M.top} y2={height - M.bottom} />}
                </svg>
                {hover && (
                  <div className="scatter-tip minute-chart-tip" style={x(hover.minutes) > width / 2 ? { right: width - x(hover.minutes) + 10, top: 4 } : { left: x(hover.minutes) + 10, top: 4 }}>
                    <div className="scatter-tip-title">{hover.label ? captureName(hover.label, event) : when(hover.minutes, event)}</div>
                    <div><span>Score</span><b>{Math.round(hover.score)}</b></div>
                    {!mobile && COLORS.map((c, k) => <div key={c}><span>{COLOR_META[c].label}</span><b>{`${hover.colors[k].toFixed(1)}%`}</b></div>)}
                    {hover.index != null && <div className="minute-chart-hint">Click to show this photo</div>}
                  </div>
                )}
              </>
            );
          }}
        </ParentSize>
      </div>
    </div>
  );
}

/** Week view: a tiny version of the chart from the day's captures alone, on the same -2 h to +30 min, 0-100
 *  scale on every card so days compare at a glance. A tick marks sunset/sunrise and a dot the peak. */
export function ScoreSparkline({ dayImages, event }) {
  const zero = Date.parse(dayImages.find((img) => /^07_/.test(img.Label))?.ts ?? "");
  if (Number.isNaN(zero)) return null;
  const points = dayImages
    .map((img) => ({ minutes: (Date.parse(img.ts) - zero) / 60000, score: img["HSV Score"] ?? img.Score }))
    .filter((p) => p.minutes >= -125 && p.minutes <= 35)
    .sort((a, b) => a.minutes - b.minutes);
  if (points.length < 2) return null;
  const x = (m) => ((m + 120) / 150) * 150, y = (s) => 38 - (s / 100) * 34;
  const best = points.reduce((a, b) => (b.score > a.score ? b : a));
  return (
    <figure className="week-spark-wrap">
      <figcaption>{`Score through the ${event}`}</figcaption>
      <div className="week-spark-y" aria-hidden="true"><span>100</span><span>0</span></div>
      <svg className="week-spark" viewBox="0 0 150 40" role="img"
        aria-label={`Score through the ${event}: peak ${Math.round(best.score)} of 100`}>
        <line className="week-spark-zero" x1={x(0)} x2={x(0)} y1={0} y2={40} />
        <polyline points={points.map((p) => `${x(p.minutes)},${y(p.score)}`).join(" ")} />
        <circle cx={x(best.minutes)} cy={y(best.score)} r={2.5} />
      </svg>
      {/* x labels at -2 h, -1 h and the event (120/150 of the way across; the line runs on to +30 min) */}
      <div className="week-spark-x" aria-hidden="true"><span>−2h</span><span style={{ left: "40%" }}>−1h</span><span style={{ left: "80%" }}>{event}</span></div>
    </figure>
  );
}
