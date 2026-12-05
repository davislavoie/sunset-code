// How sunset ranking works. Every number comes from /api/scoring-config, which serves
// sunset_code/helpers/hsv_score.json: the same file sunset_process.py scores with.

import { useEffect, useState } from "react";
import { fetchScoringConfig } from "../api.js";

const COLOR_ROWS = [
  { color: "red", label: "Red", swatch: "hsl(0, 70%, 50%)", why: "Deep reds indicate intense light scattering, typically seen at peak sunset moments." },
  { color: "orange", label: "Orange", swatch: "hsl(20, 70%, 50%)", why: "Common in good sunsets but less dramatic than reds." },
  { color: "yellow", label: "Yellow", swatch: "hsl(30, 70%, 50%)", why: "Often present but can indicate earlier/later timing or less atmospheric drama." },
  { color: "pink", label: "Pink/Purple", swatch: "hsl(300, 70%, 50%)", why: "Rare and visually striking. Only counted when bright: dim mauve dusk cloud isn't a pink sunset." },
];

export default function RankingExplained() {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetchScoringConfig().then(setConfig, (e) => setError(e.message));
  }, []);

  if (error) return <div className="status-error">{error}</div>;
  if (!config) return <div className="skeleton" style={{ height: 400 }} />;
  const { bands, power, divisor, contrast: c, soft_cap: cap, min_brightness: minV } = config;

  return (
    <>
      <h1>How sunset ranking works</h1>
      <p>Each sunset image is scored from 0-100 based on the colors detected in the sky portion of the image.</p>
      <hr />

      <section>
        <h3>Color detection &amp; multipliers</h3>
        <p>
          The algorithm analyzes the <strong>sky</strong> of each image (the top half, or above the horizon on cameras where it sits higher) and identifies pixels in
          specific hue ranges (OpenCV scale: hue 0-179, saturation and brightness 0-255). Pixels darker than {minV} are
          ignored: their color is noise.
        </p>
        <table className="info-table multiplier-table">
          <thead>
            <tr>
              <th>Color</th>
              <th>Hue</th>
              <th>Min saturation</th>
              <th>Min brightness</th>
              <th>Multiplier</th>
            </tr>
          </thead>
          <tbody>
            {COLOR_ROWS.map(({ color, label, swatch }) => (
              <tr key={color}>
                <td>
                  <span className="color-swatch" style={{ background: swatch }} /> {label}
                </td>
                <td>{`${bands[color].hue[0]}-${bands[color].hue[1]}`}</td>
                <td>{bands[color].sat_min}</td>
                <td>{bands[color].val_min}</td>
                <td>{bands[color].weight}x</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h3>Score calculation</h3>
        <p>For each color:</p>
        <div className="formula-box">
          <code>
            points = pixel_ratio × avg_saturation^{power} ÷ {divisor} × multiplier
          </code>
        </div>
        <ul>
          <li><strong>pixel_ratio</strong> = matching pixels / total pixels in image</li>
          <li><strong>avg_saturation</strong> = average saturation (0-255) of matching pixels</li>
        </ul>
        <p>
          The four colors' points are added up and multiplied by the <strong>cloud contrast</strong> factor:
        </p>
        <div className="formula-box">
          <code>
            ({c.hue_base} + {c.hue_slope} × hue spread) × ({c.lit_base} + {c.lit_slope} × lit contrast)
          </code>
        </div>
        <ul>
          <li><strong>hue spread</strong>: how many different hues the colored pixels cover (orange and pink together scores higher than one flat color)</li>
          <li><strong>lit contrast</strong>: how much brighter the colored pixels are than the rest of the sky (lit cloud against dark cloud)</li>
        </ul>
        <p>Then it is soft-capped, so big days spread out instead of all tying at 100:</p>
        <div className="formula-box">
          <code>score = 100 × (1 − e^(−total / {cap}))</code>
        </div>
        <p>
          A day&apos;s best shot is its highest score (plus the glass-lake bonus), leaving out thumbed-down shots
          (and shots with the same view as one); a thumbs up wins outright.
        </p>
        <p>
          The up and down arrows beside each day on Ranked images give feedback that the image is ranked too low (up)
          or too high (down). Anyone can vote without logging in. Votes don&apos;t change the score; they show where
          the color score is off, to guide tuning it.
        </p>
      </section>

      <hr />

      <section>
        <h3>Why these multipliers?</h3>
        <table className="info-table">
          <tbody>
            {[...COLOR_ROWS].sort((a, b) => bands[b.color].weight - bands[a.color].weight).map(({ color, label, why }) => (
              <tr key={color}>
                <td><strong>{`${label} (${bands[color].weight}x)`}</strong></td>
                <td>{why}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <hr />

      <section>
        <h3>Clouds toward the sun</h3>
        <p>
          The score only looks at the photo. The cloud readings saved with each capture don&apos;t change it; they
          are there to show why a sunset lit up or didn&apos;t. (The &quot;cloud contrast&quot; factor above is
          measured from the photo&apos;s own pixels, not from these readings.)
        </p>

        <h4>Where they come from</h4>
        <ul>
          <li>
            <strong>Satellite (preferred)</strong>: NOAA&apos;s GOES-East satellite scans the US every 5 minutes. For
            each capture the latest scan before it is read, and the share of cloudy pixels is worked out in three
            zones along the sun&apos;s direction (a wedge 30° either side of the sunset or sunrise bearing):
            <ul>
              <li><strong>Overhead</strong>: within about 6 mi of the camera</li>
              <li><strong>3–25 mi</strong>: the near sky toward the sun</li>
              <li><strong>50–190 mi</strong>: far toward the sun, the cloud that blocks or lets through the last light</li>
            </ul>
            Two more satellite products add how high the cloud tops are (only the top layer: low cloud under high
            cloud is missed) and how thick the cloud is. Thickness can only be measured while the sun is up, so
            shots near and after sunset carry the last daylight reading, marked &quot;thickness N min earlier&quot;.
          </li>
          <li>
            <strong>Forecast (fallback)</strong>: when there&apos;s no satellite reading, Open-Meteo&apos;s weather
            model gives low, mid and high cloud cover overhead and at 8, 25 and 50 mi along the sun&apos;s bearing.
            The map on the Cameras page shows where those points fall.
          </li>
          <li>
            <strong>Airport</strong>: the latest report from Burlington airport (KBTV) gives the observed sky and
            weather at capture time. It only reports cloud up to 12,000 ft.
          </li>
        </ul>
        <p>
          Cloud readings are filled in by the analysis service shortly after each capture, so a brand new photo may
          show none for a few minutes.
        </p>

        <h4>How they are displayed</h4>
        <ul>
          <li>
            <strong>Clouds toward the sun panel</strong> (beside each photo on Ranked images and on a day in the Sunset calendar): a
            side view from the camera out to the sun. Its title says <em>Satellite</em> or <em>Forecast</em>.
            <ul>
              <li>Satellite: one bar per zone, as tall as the cloudy share, with the cloud-top height underneath
                (e.g. &quot;31k ft&quot;) and thin / medium / thick. Thicker cloud draws a darker bar; thin cloud
                (the sun shines through) is faint, a solid deck is darkest.</li>
              <li>Forecast: a grid of high, mid and low cloud for overhead, 8, 25 and 50 mi.</li>
            </ul>
          </li>
          <li>
            <strong>Ranked images</strong> can sort by <em>Cloud toward the sun</em>: the cloudy share of the whole
            satellite wedge, 3–190 mi out, shown as &quot;N% overall&quot; in the panel title.
          </li>
          <li>
            <strong>Score tracker</strong> plots the score against any cloud reading and lists the readings per
            capture, to see which clouds go with good sunsets.
          </li>
          <li>
            The <strong>Sunset calendar</strong> week cards show the forecast&apos;s total cloud overhead.
          </li>
        </ul>
      </section>
    </>
  );
}
