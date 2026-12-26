// The kind of sunset a day was (its sky type, read on the best shot): "Cirrus", coloured by its bucket.
import { BUCKET_TONE, bucketName, skyTypeName } from "./forecast.js";
import Tip from "./Tip.jsx";

export default function SkyTypePill({ sky, className = "" }) {
  if (!sky?.type) return null;
  return (
    <Tip label={`Sunset type · ${bucketName(sky.bucket)} bucket${sky.model === "claude-tags" ? " · hand-checked" : ""}`}>
      <span className={`bubble ${BUCKET_TONE[sky.bucket] ?? ""} ${className}`.trim()}>{skyTypeName(sky.type)}</span>
    </Tip>
  );
}
