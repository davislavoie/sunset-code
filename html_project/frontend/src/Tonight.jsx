// The next sunset (or sunrise) at a glance: is the line toward the sun clear, from the live cloud forecast
// (/api/tonight, ai_analysis/tonight.py), and for sunsets a weather-only call (poor / maybe / good chance) made
// before the camera's 2-hours-before photo exists. It's a rough call, so it's worded as odds.
import { useEffect, useState } from "react";
import { CloudSun } from "lucide-react";
import { getJson } from "./api.js";

const CALL = {
  good: "Good chance of a nice sunset",
  maybe: "Maybe a nice sunset",
  poor: "Poor chance of a nice sunset",
};

const TONE = {
  "Clear toward the sun": "good",
  "Some gaps toward the sun": "maybe",
  "Clouded over toward the sun": "poor",
};

export default function TonightCard({ camera }) {
  const [f, setF] = useState(null);
  useEffect(() => {
    let live = true;
    setF(null);
    getJson(`/api/tonight?camera=${encodeURIComponent(camera)}`).then((r) => live && setF(r), () => {});
    return () => {
      live = false;
    };
  }, [camera]);
  if (!f?.verdict) return null;
  return (
    <div className={`detail tonight-card ${f.call ?? TONE[f.verdict] ?? ""}`}>
      <CloudSun size={22} className="tonight-icon" />
      <div>
        <div className="metric-label">{`${f.when} · ${f.event} ${f.time}`}</div>
        <div className="tonight-verdict">{CALL[f.call] ?? f.verdict}</div>
        {f.call && <div className="tonight-layers">{f.verdict}</div>}
        <div className="tonight-layers">{`Cloud forecast: low ${f.low}% · mid ${f.mid}% · high ${f.high}%`}</div>
      </div>
    </div>
  );
}
