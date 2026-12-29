import { test } from "node:test";
import assert from "node:assert/strict";
import { autoScores, queueOrder, step, withAuto, withRollingAverage } from "./myRank.js";

test("arrows step to the next half point, within 0-100", () => {
  assert.equal(step(61.23, -1), 61.5);
  assert.equal(step(61.23, 1), 61);
  assert.equal(step(61.5, -1), 62);
  assert.equal(step(61.5, 1), 61);
  assert.equal(step(99.8, -1), 100);
  assert.equal(step(0.2, 1), 0);
});

test("days without your pick fall back to the auto best frame", () => {
  const frames = { "2026-08-01": [{ ts: "a", Label: "07_sunset", Image: "s.jpg" }, { ts: "b", Label: "05_30m_pre", Image: "p.jpg" }],
    "2026-08-02": [{ ts: "c", Label: "07_sunset", Image: "t.jpg" }] };
  const ranked = [{ Date: "2026-08-01", "Raw Image": "p.jpg", Score: 61.234 }, { Date: "2026-08-02", "Raw Image": "t.jpg", Score: 40, Excluded: "dark" }];
  const rows = withAuto([{ date: "2026-08-02", ts: "c", score: 77 }], frames, ranked);
  assert.deepEqual(rows[0], { date: "2026-08-01", ts: "b", label: "05_30m_pre", url: "p.jpg", score: 61.23, auto: true });
  assert.equal(rows[1].score, 77);
  assert.equal(withAuto([], frames, ranked)[1].score, 0); // ruled-out days start at 0
});

test("the algorithm's score per day is its best shot, 0 when that shot is ruled out", () => {
  const ranked = [{ Date: "2026-08-01", Score: 30 }, { Date: "2026-08-01", Score: 61.234 }, { Date: "2026-08-02", Score: 40, Excluded: "dark" }];
  assert.deepEqual(autoScores(ranked), { "2026-08-01": 61.23, "2026-08-02": 0 });
});

test("the quick-rate queue is a stable shuffle of every date", () => {
  const dates = ["2026-01-01", "2026-01-02", "2026-06-01", "2025-07-04"];
  const q = queueOrder(dates);
  assert.deepEqual([...q].sort(), [...dates].sort());
  assert.deepEqual(queueOrder([...dates].reverse()), q);
});

test("rolling average covers the 7 days up to each point", () => {
  const d = (n) => new Date(2026, 0, n);
  const out = withRollingAverage([1, 2, 3, 9].map((n, i) => ({ date: d(n), value: [0, 10, 20, 100][i] })));
  assert.deepEqual(out.map((p) => p.avg), [0, 5, 10, 60]); // Jan 9 keeps Jan 3 and 9 only
});
