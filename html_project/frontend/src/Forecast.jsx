// The sunset forecast next to what actually happened: a table per day (Day view) and a
// compact metric (Ranked images). See forecast.js for how "actual" and accuracy are worked out.

import { useMemo } from "react";
import { captureName } from "./DayDetail.jsx";
import {
  BUCKET_TONE,
  CALL_MEANING,
  CALL_TONE,
  VERDICT_TONE,
  accuracy,
  actualPct,
  bucketName,
  bucketPct,
  callFor,
  dailyBests,
  dayBuckets,
  horizonOf,
  rankedProbs,
  summary,
} from "./forecast.js";
import Tip from "./Tip.jsx";
import useMobile from "./useMobile.js";

const Bubble = ({ tone, children }) => (
  <span className={`bubble ${tone}`} style={{ textTransform: "capitalize" }}>
    {children}
  </span>
);

const pctText = (pct) => `top ${Math.max(1, Math.round(100 - pct))}%`;
const probText = (p) => `${Math.round(100 * p)}%`;

/** The bucket forecast: likeliest kind of sunset and its chance, the rest in a tooltip. */
function BucketCell({ forecast, seen }) {
  const ranked = rankedProbs(forecast?.probs);
  if (!ranked.length) return seen ? <span className="muted">{`Camera sees ${seen.type.replace("_", " ")}`}</span> : <span className="muted">-</span>;
  const [top, p] = ranked[0];
  return (
    <Tip label={ranked.map(([b, v]) => `${bucketName(b)} ${probText(v)}`).join(" · ")}>
      <span className="forecast-acc">
        <Bubble tone={BUCKET_TONE[top] ?? ""}>{`${bucketName(top)} ${probText(p)}`}</Bubble>
        {seen && <span className="muted">{`camera sees ${seen.type.replace("_", " ")}`}</span>}
      </span>
    </Tip>
  );
}

export function ForecastCard({ date, dayImages, allData, event = "sunset" }) {
  const bests = useMemo(() => dailyBests(allData), [allData]);
  const totals = useMemo(() => summary(allData), [allData]);
  const buckets = useMemo(() => dayBuckets(allData), [allData]);
  const mobile = useMobile();
  const shots = dayImages.filter((img) => horizonOf(img.Label) && img.Forecast);
  if (!shots.length) return null;
  const actual = actualPct(bests, date);
  const inBucket = bucketPct(bests, buckets, date);
  if (mobile) return <ForecastList shots={shots} actual={actual} best={bests[date]} event={event} />;

  return (
    <div className="detail forecast-card">
      <div className="detail-title">
        <h3>Forecast</h3>
        <span>
          {bests[date] == null
            ? "No sunset-window shots yet"
            : `Day's best ${Math.round(bests[date])}${actual == null ? "" : ` · ${pctText(actual)} of days · ${callFor(actual)}`}${
                buckets[date] ? ` · ${bucketName(buckets[date])}${inBucket == null ? "" : `, ${pctText(inBucket)} of ${bucketName(buckets[date]).toLowerCase()} evenings`}` : ""
              }`}
        </span>
      </div>
      <table className="info-table forecast-table">
        <thead>
          <tr>
            <th>Shot</th>
            <th>Shot score</th>
            <th>Predicted best</th>
            <th>Call</th>
            <th>Sky bucket</th>
            <th>Accuracy</th>
            <th>AI sky read</th>
          </tr>
        </thead>
        <tbody>
          {shots.map((img) => {
            const f = img.Forecast;
            const acc = accuracy(f.pct, actual);
            return (
              <tr key={img.Image}>
                <td className="forecast-shot">{captureName(img.Label, event)}</td>
                <td data-label="Shot score">{Math.round(img.Score)}</td>
                <td data-label="Predicted best">
                  {f.score != null && `${Math.round(f.score)} · `}
                  <span className="muted">{pctText(f.pct)}</span>
                </td>
                <td data-label="Call">
                  <Bubble tone={CALL_TONE[f.call] ?? ""}>{f.call}</Bubble>
                </td>
                <td data-label="Sky bucket">
                  <BucketCell forecast={f} seen={horizonOf(img.Label) === "02_1h_pre" ? img.Sky1h ?? img.SkyType : null} />
                </td>
                <td data-label="Accuracy">
                  {acc ? (
                    <Tip label={`Predicted ${pctText(f.pct)}, actual ${pctText(actual)}`}>
                      <span className="forecast-acc">
                        <Bubble tone={VERDICT_TONE[acc.verdict]}>{acc.verdict}</Bubble>
                        <span className="muted">{`${acc.points} pts off`}</span>
                      </span>
                    </Tip>
                  ) : (
                    <span className="muted">Waiting for sunset</span>
                  )}
                </td>
                <td className="forecast-sky" data-label="AI sky read">
                  {img.Sky ? (
                    <>
                      <span>{`${Math.round(img.Sky.quality)}/100`}</span>
                      {img.Sky.reason && <div className="muted">{img.Sky.reason}</div>}
                    </>
                  ) : (
                    <span className="muted">-</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <ForecastSummary totals={totals} event={event} />
    </div>
  );
}

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/** Phones: one line per shot (call and how it went); tap a line for the details. */
function ForecastList({ shots, actual, best, event }) {
  return (
    <div className="detail forecast-card forecast-list">
      <div className="detail-title">
        <h3>Forecast</h3>
        <span>{best == null ? "Waiting for sunset" : `Actual: ${callFor(actual)}`}</span>
      </div>
      {best == null && shots.length > 0 && CALL_MEANING[shots.at(-1).Forecast.call] && (
        <p className="muted forecast-meaning">{`${cap(shots.at(-1).Forecast.call)}: ${CALL_MEANING[shots.at(-1).Forecast.call]}.`}</p>
      )}
      {shots.map((img) => {
        const f = img.Forecast;
        const acc = accuracy(f.pct, actual);
        const top = rankedProbs(f.probs)[0];
        return (
          <details key={img.Image} className="forecast-row">
            <summary>
              <span className="forecast-shot">{captureName(img.Label, event)}</span>
              <Bubble tone={CALL_TONE[f.call] ?? ""}>{f.call}</Bubble>
              {acc && <Bubble tone={VERDICT_TONE[acc.verdict]}>{acc.verdict}</Bubble>}
            </summary>
            <div className="forecast-more muted">
              {f.score != null && <div>{`Predicted best ${Math.round(f.score)}`}</div>}
              {top && <div>{`Likeliest sky: ${bucketName(top[0])} (${probText(top[1])})`}</div>}
              {img.Sky?.reason && <div>{img.Sky.reason}</div>}
            </div>
          </details>
        );
      })}
    </div>
  );
}

export function ForecastSummary({ totals, event }) {
  const rows = Object.entries(totals).sort(([a], [b]) => (a < b ? -1 : 1));
  if (!rows.length) return null;
  const pct = (n, d) => `${Math.round((100 * n) / d)}%`;
  return (
    <div className="forecast-summary">
      <table className="forecast-summary-table">
        <thead>
          <tr><th>Forecast made</th><th>Right call</th><th>Right or one off</th><th>Days</th></tr>
        </thead>
        <tbody>
          {rows.map(([h, s]) => (
            <tr key={h}>
              <td>{captureName(h, event)}</td>
              <td>{pct(s.Hit, s.days)}</td>
              <td>{pct(s.Hit + s.Close, s.days)}</td>
              <td className="muted">{s.days}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted forecast-summary-note">
        The forecast calls each day poor, maybe, good or banger. "Right call" means the day turned out in that same
        band; "one off" means the next band up or down (said maybe, turned out good).
      </p>
    </div>
  );
}

/** Compact "1 hr before" forecast + accuracy for a ranked day. */
export function ForecastMetric({ date, allData }) {
  const bests = useMemo(() => dailyBests(allData), [allData]);
  const shot = allData.find((r) => r.Date === date && horizonOf(r.Label) === "02_1h_pre" && r.Forecast);
  if (!shot) return null;
  const acc = accuracy(shot.Forecast.pct, actualPct(bests, date));
  return (
    <div className="ranking-score">
      <div className="metric-label">1 hr forecast</div>
      <div className="forecast-metric">
        {shot.Forecast.score != null && <span className="ranking-score-value">{Math.round(shot.Forecast.score)}</span>}
        <Bubble tone={CALL_TONE[shot.Forecast.call] ?? ""}>{shot.Forecast.call}</Bubble>
        {shot.Forecast.bucket && (
          <Bubble tone={BUCKET_TONE[shot.Forecast.bucket] ?? ""}>{bucketName(shot.Forecast.bucket)}</Bubble>
        )}
        {acc && <Bubble tone={VERDICT_TONE[acc.verdict]}>{acc.verdict}</Bubble>}
      </div>
    </div>
  );
}
