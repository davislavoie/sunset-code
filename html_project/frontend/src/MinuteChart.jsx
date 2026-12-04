// A night's score every minute from 15 min before to 30 min after sunset (sunset_code's minute frames),
// with each color's share of the photo under it, so a one-minute blow-up shows as a spike.

import { useEffect, useState } from "react";
import { curveLinear } from "@visx/curve";
import { Grid } from "@/components/charts/grid";
import { Line, LineChart } from "@/components/charts/line-chart";
import { ChartTooltip } from "@/components/charts/tooltip";
import { TooltipContent } from "@/components/charts/tooltip/tooltip-content";
import { XAxis } from "@/components/charts/x-axis";
import { YAxis } from "@/components/charts/y-axis";
import { GRID_STYLE, INSTANT_TOOLTIP } from "./chartTheme.js";
import { getJson } from "./api.js";
import { captureName } from "./DayDetail.jsx";
import { COLOR_META } from "./ScoreBreakdown.jsx";
import { COLORS } from "./scoring.js";

const TICKS = [0, 20, 40, 60, 80, 100];
const ago = (m) => (m === 0 ? "at" : `${Math.abs(m)} min ${m < 0 ? "before" : "after"}`);

/** dayImages: the day's captures, to name the minutes that were also normal captures. */
export default function MinuteChart({ camera, date, dayImages, event }) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    getJson(`/api/minutes?camera=${encodeURIComponent(camera)}&date=${date}`).then(setRows, () => setRows([]));
  }, [camera, date]);
  if (rows.length < 2) return null;

  const named = new Map(dayImages.map((img) => [img.ts, img.Label]));
  const points = rows.map((r) => ({
    date: new Date(r.time),
    minutes: r.minutes,
    score: r.score,
    label: named.get(r.time),
    ...Object.fromEntries(COLORS.map((c) => [c, 100 * (r[`${c}_coverage`] ?? 0)])),
  }));
  const zero = points[0].date.getTime() - points[0].minutes * 60000; // sunset/sunrise
  const tickDates = [-15, -10, -5, 0, 5, 10, 15, 20, 25, 30].map((m) => new Date(zero + m * 60000));
  const best = points.reduce((a, b) => (b.score > a.score ? b : a));
  const tipRows = (p) => [
    { color: "var(--sun)", label: "Score", value: `${p.score.toFixed(1)}%` },
    ...COLORS.map((c) => ({ color: COLOR_META[c].swatch, label: COLOR_META[c].label, value: `${p[c].toFixed(1)}%` })),
  ];

  return (
    <div className="detail minute-chart">
      <div className="detail-title">
        <h3>Every minute</h3>
        <span>{`Peak ${best.score.toFixed(1)}% ${ago(best.minutes)} ${event} · lines under it: each color's share of the photo`}</span>
      </div>
      <div className="minute-chart-plot">
        <LineChart data={points} aspectRatio="" className="h-full" margin={{ left: 40, right: 16, top: 12 }} yDomain={[0, 100]}>
          <Grid {...GRID_STYLE} horizontal rowTickValues={TICKS} />
          {COLORS.map((c) => (
            <Line key={c} dataKey={c} stroke={COLOR_META[c].swatch} strokeWidth={1} curve={curveLinear} />
          ))}
          <Line dataKey="score" stroke="var(--sun)" strokeWidth={2} curve={curveLinear} />
          <YAxis tickValues={TICKS} formatValue={(v) => `${v}`} />
          <XAxis tickDates={tickDates} formatTick={(d) => { const m = Math.round((d - zero) / 60000); return m === 0 ? event : `${m > 0 ? "+" : ""}${m}`; }} />
          <ChartTooltip
            {...INSTANT_TOOLTIP}
            showDatePill={false}
            rows={tipRows}
            content={({ point: p }) => <TooltipContent title={p.label ? captureName(p.label, event) : `${ago(p.minutes)} ${event}`} rows={tipRows(p)} />}
          />
        </LineChart>
      </div>
    </div>
  );
}
