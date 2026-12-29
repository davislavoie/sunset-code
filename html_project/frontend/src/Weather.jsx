// Weather at the time of a capture, saved with it in InfluxDB: observed cloud toward the sun from
// the GOES-East satellite (ai_analysis/goes.py), and Open-Meteo for the rest (temperature, humidity...).

import { ParentSize } from "@visx/responsive";
import useMobile from "./useMobile.js";

const pct = (v) => (v == null ? "–" : `${Math.round(v)}%`);

export default function Weather({ w, fill = false }) {
  if (!w) return null;
  return (
    <div className="weather-card">
      <div className="metric-label">Clouds toward the sun <span className="cp-source hide-mobile">· {cloudSource(w)}{thicknessNote(w) && ` · ${thicknessNote(w)}`}</span></div>
      <CloudProfile w={w} fill={fill} />
      <WeatherStats w={w} />
    </div>
  );
}

const wind = (speed, gust) => speed != null && `${Math.round(speed)} mph` + (gust != null ? ` g${Math.round(gust)}` : "");

/** Temperature, humidity, rain, wind and sky at capture time. */
export function WeatherStats({ w }) {
  const mobile = useMobile();
  if (!w) return null;
  const temp = w.temperature_2m != null && `${Math.round(w.temperature_2m)}°F`;
  const rows = [
    ["Temperature", temp],
    ["Humidity", pct(w.relative_humidity_2m)],
    ["Dew point", w.dew_point_2m != null && `${Math.round(w.dew_point_2m)}°F`],
    ["Chance of rain", pct(w.precipitation_probability)],
    ["Precipitation", w.precipitation != null && `${+w.precipitation.toFixed(1)} mm`],
    // Wind and sky as observed at the airport (METAR) when there's a report, else Open-Meteo's model.
    // Visibility left out: the model's misfires, and the airport's tops out at 10 mi.
    ["Wind", wind(w.obs_wind_mph ?? w.wind_speed_10m, w.obs_station ? w.obs_gust_mph : w.wind_gusts_10m)],
    ...(w.obs_station ? [[`Sky (${w.obs_station})`, w.obs_sky], [`Weather (${w.obs_station})`, w.obs_wx]] : []),
  ].filter(([, v]) => v);
  const list = (items) => (
    <dl className="weather-stats">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
  if (!mobile) return list(rows);
  // Phones: temperature and wind up front, the rest behind a tap.
  const brief = rows.filter(([l]) => l === "Temperature" || l === "Wind");
  const rest = rows.filter((r) => !brief.includes(r));
  return (
    <>
      {list(brief)}
      {rest.length > 0 && (
        <details className="more-weather">
          <summary>More weather</summary>
          {list(rest)}
        </details>
      )}
    </>
  );
}

// A side view of the sky from the camera out toward the sun: cloud cover in each layer
// overhead and 8 / 25 / 50 miles along the sunset (sunrise) direction, one bar per cell.
const COLUMNS = [
  { prefix: "", label: "Overhead" },
  { prefix: "path13_", label: "8 mi" },
  { prefix: "path40_", label: "25 mi" },
  { prefix: "path80_", label: "50 mi" },
];
const LAYERS = [
  { key: "high", label: "High" },
  { key: "mid", label: "Mid" },
  { key: "low", label: "Low" },
];
const W = 336, GROUND = 116, LEFT = 40, COL = 62, GAP = 4, SUN_X = 322;
const colX = (i) => LEFT + i * (COL + GAP);

/** Clouds toward the sun at its natural height, or (fill) stretched to its box's height. What the
 * satellite saw when the capture has a reading; otherwise Open-Meteo's forecast by layer. */
export function CloudProfile({ w, fill = false }) {
  const Svg = w?.goes_fan != null ? SatelliteSvg : CloudProfileSvg;
  if (!fill) return <Svg w={w} ground={GROUND} />;
  return (
    <div className="cloud-profile-fill">
      <ParentSize>
        {({ width, height }) => width > 0 && height > 0 && (
          // Same width scale as normal, so text keeps its size; only the rows get taller.
          <Svg w={w} ground={Math.max(GROUND, (W * height) / width - 26)} />
        )}
      </ParentSize>
    </div>
  );
}

// The satellite sees cloud or no cloud, not layers: one tall bar per zone, from the camera out
// toward the sun.
// Under each, how high the cloud tops are (GOES cloud-top height; the top layer only) and how thick the
// cloud is (GOES optical depth), which also sets how dark the bar is.
const ZONES = [
  { key: "goes_over", top: "goes_top_over", cod: "goes_cod_over", label: "Overhead" },
  { key: "goes_near", top: "goes_top_near", cod: "goes_cod_near", label: "3–25 mi" },
  { key: "goes_far", top: "goes_top_far", cod: "goes_cod_far", label: "50–190 mi" },
];
// The usual classes of optical depth (ISCCP): under 3.6 the sun shines through, 23 and up is a solid deck.
const thicknessOf = (cod) => (cod == null ? null : cod < 3.6 ? "thin" : cod < 23 ? "medium" : "thick");
const DENSITY = { thin: 0.1, medium: 0.26, thick: 0.48 }; // bar opacity
/** The satellite can't measure thickness once the sun is low, so later shots carry the last daylight
 * reading: "thickness 65 min earlier" when it's older than a scan or two, else null. */
export const thicknessNote = (w) => (w?.goes_cod_age > 20 ? `thickness ${Math.round(w.goes_cod_age)} min earlier` : null);
const KM_TO_KFT = 3.28084;
/** "31k ft" from a cloud-top height in km; "Tops 31k ft" where there's no "Tops" axis label beside it. */
const topsFt = (km) => `${Math.round(km * KM_TO_KFT)}k ft`;
const tops = (km) => `Tops ${topsFt(km)}`;
/** The cloud's height in plain words, from its top (km): below 2 km low, below 6 km mid, else high. */
const levelOf = (km) => (km < 2 ? "low" : km < 6 ? "mid" : "high");
const ZONE_COL = (SUN_X - 16 - LEFT - GAP * (ZONES.length - 1)) / ZONES.length;

function SatelliteSvg({ w, ground }) {
  const top = 8, cellH = ground - top - 8;
  const x = (i) => LEFT + i * (ZONE_COL + GAP);
  const thick = (z) => (w[z.key] > 0 ? thicknessOf(w[z.cod]) : null);
  const summary = ZONES.map((z) => `${z.label} ${pct(w[z.key] != null ? 100 * w[z.key] : null)}${w[z.top] != null ? ` (${tops(w[z.top])})` : ""}${thick(z) ? ` ${thick(z)}` : ""}`).join(", ")
    + (thicknessNote(w) ? `; ${thicknessNote(w)}` : "");
  // With a thickness line the three lines sit a little higher, so they stay centred in the bar.
  const up = ZONES.some(thick) ? 14 : 0;
  return (
    <svg
      className="cloud-profile"
      viewBox={`0 0 ${W} ${ground + 26}`}
      role="img"
      aria-label={`Cloud seen by the GOES-East satellite toward the sun: ${summary}`}
    >
      <line className="cp-horizon" x1={LEFT} x2={W} y1={ground} y2={ground} />
      <circle className="cp-sun" cx={SUN_X} cy={ground} r="7" />
      {ZONES.map((z, i) => {
        const v = w[z.key] != null ? 100 * w[z.key] : null;
        const h = v == null ? 0 : Math.max(4, (cellH * v) / 100);
        return (
          <g key={z.key} className="cp-cell">
            <rect className="cp-cell-frame" x={x(i)} y={top} width={ZONE_COL} height={cellH} rx="6" />
            {v != null && (
              <rect className="cp-fill" x={x(i)} y={top + cellH - h} rx="6"
                width={ZONE_COL} height={h} opacity={DENSITY[thick(z)] ?? 0.18} />
            )}
            <text className="cp-value cp-big" x={x(i) + ZONE_COL / 2} y={top + cellH / 2 + 6 - up} textAnchor="middle">
              {pct(v)}
            </text>
            {w[z.top] != null && v > 0 && (
              <text className="cp-tops" x={x(i) + ZONE_COL / 2} y={top + cellH / 2 + 32 - up} textAnchor="middle">
                {levelOf(w[z.top])}
                <title>{`Cloud tops at ${topsFt(w[z.top])}`}</title>
              </text>
            )}
            {thick(z) && (
              <text className="cp-tops" x={x(i) + ZONE_COL / 2} y={top + cellH / 2 + 54 - up} textAnchor="middle">
                {thick(z)}
                {thicknessNote(w) && <title>{thicknessNote(w)}</title>}
              </text>
            )}
            <text x={x(i) + ZONE_COL / 2} y={ground + 18} textAnchor="middle" className="cp-axis">{z.label}</text>
          </g>
        );
      })}
      <text x={LEFT - 8} y={top + cellH / 2 + 4 - up} textAnchor="end" className="cp-axis">Cloud</text>
      {ZONES.some((z) => w[z.top] != null && w[z.key] > 0) && (
        <text x={LEFT - 8} y={top + cellH / 2 + 30 - up} textAnchor="end" className="cp-axis">Height</text>
      )}
      <text x={SUN_X} y={ground + 18} textAnchor="middle" className="cp-axis cp-sun">Sun</text>
    </svg>
  );
}

/** "Satellite" or "Forecast": where the cloud panel's numbers come from. */
export function cloudSource(w) {
  return w?.goes_fan != null ? "Satellite" : "Forecast";
}

/** One number for the whole panel: the cloudy share (0-100) of the satellite's wedge toward the sun,
 * 3-190 mi out; null without a satellite reading. Ranked images sorts by it. */
export const cloudTowardSun = (w) => (w?.goes_fan != null ? 100 * w.goes_fan : null);

function CloudProfileSvg({ w, ground }) {
  const step = (ground - 8) / LAYERS.length; // row pitch; 36 at the natural height
  const cellH = step - 8;
  const rowY = (i) => 8 + i * step;
  const value = (col, layer) => w[`${col.prefix}cloud_cover_${layer.key}`];
  const summary = LAYERS.map((l) => `${l.label}: ${COLUMNS.map((c) => pct(value(c, l))).join(" / ")}`).join(". ");

  return (
    <svg
      className="cloud-profile"
      viewBox={`0 0 ${W} ${ground + 26}`}
      role="img"
      aria-label={`Cloud cover overhead and 8, 25, 50 miles toward the sun. ${summary}`}
    >
      <line className="cp-horizon" x1={LEFT} x2={W} y1={ground} y2={ground} />
      <circle className="cp-sun" cx={SUN_X} cy={ground} r="7" />

      {LAYERS.map((layer, li) =>
        COLUMNS.map((col, i) => {
          const v = value(col, layer);
          return (
            <g key={layer.key + i} className="cp-cell">
              <rect className="cp-cell-frame" x={colX(i)} y={rowY(li)} width={COL} height={cellH} rx="6" />
              {v != null && (
                <rect className="cp-fill" x={colX(i)} y={rowY(li)} rx="6"
                  width={Math.max(4, (COL * v) / 100)} height={cellH} opacity={0.18} />
              )}
              <text className="cp-value" x={colX(i) + 8} y={rowY(li) + cellH / 2 + 4.5}>
                {pct(v)}
              </text>
            </g>
          );
        }),
      )}

      {LAYERS.map((l, li) => (
        <text key={l.key} x={LEFT - 8} y={rowY(li) + cellH / 2 + 4} textAnchor="end" className="cp-axis">
          {l.label}
        </text>
      ))}
      {COLUMNS.map((c, i) => (
        <text key={c.label} x={colX(i) + COL / 2} y={ground + 18} textAnchor="middle" className="cp-axis">
          {c.label}
        </text>
      ))}
      <text x={SUN_X} y={ground + 18} textAnchor="middle" className="cp-axis cp-sun">
        Sun
      </text>
    </svg>
  );
}
