import { useEffect, useState } from "react";

// Phones get a trimmed layout: same breakpoint as the CSS (max-width: 768px) and the sidebar.
const QUERY = "(max-width: 768px)";

/** True on phone-sized screens; follows rotation and window resizes. */
export default function useMobile() {
  const [mobile, setMobile] = useState(() => window.matchMedia(QUERY).matches);
  useEffect(() => {
    const mq = window.matchMedia(QUERY);
    const on = () => setMobile(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return mobile;
}
