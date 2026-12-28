// The kind of sunset a day was: "Cirrus", coloured by its bucket. Hand-checked tags on history; on new days the
// combined call from satellite, airport, photo colour and texture (ai_analysis/skyfuse.py), with how sure it is.
import { BUCKET_TONE, bucketName, skyTypeName } from "./forecast.js";
import Tip from "./Tip.jsx";

function tip(sky) {
  const parts = [`Sunset type · ${bucketName(sky.bucket)} bucket`];
  if (sky.model === "claude-tags") parts.push("hand-checked");
  else if (sky.model === "skyfuse") {
    if (sky.chance != null) parts.push(`${Math.round(100 * sky.chance)}% sure`);
    parts.push("from satellite, airport, photo colour and texture");
    if (sky.vision && sky.vision !== sky.type) parts.push(`vision model alone said ${skyTypeName(sky.vision)}`);
  }
  return parts.join(" · ");
}

export default function SkyTypePill({ sky, className = "" }) {
  if (!sky?.type) return null;
  return (
    <Tip label={tip(sky)}>
      <span className={`bubble ${BUCKET_TONE[sky.bucket] ?? ""} ${className}`.trim()}>{skyTypeName(sky.type)}</span>
    </Tip>
  );
}
