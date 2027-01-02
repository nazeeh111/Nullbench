// Independent enumeration. No interval compression or Python scoring functions.
import assert from "node:assert/strict";
import fs from "node:fs";

const load = (n) =>
  JSON.parse(fs.readFileSync("output/field/" + n + ".json", "utf8"));
const series = load("episodes").series,
  calendar = load("report").calendar;
assert.equal(series.length, 15);
const ceiling = calendar.reference.orders;
const m = 5 + Math.max(...series.map((v) => v.margins.length));
const pop = new Uint8Array(1 << series.length);
for (let n = 1; n < pop.length; n++) pop[n] = pop[n >> 1] + (n & 1);
let enumerated = 0;
for (const test of calendar.deadlines) {
  const active = new Uint16Array(m),
    pass = new Uint16Array(m),
    fast = new Uint16Array(m);
  series.forEach(({ margins: rows }, i) => {
    const flag = 1 << i;
    const first = rows.findIndex(
      (p, k) => p[2] < 0 && rows[k + 1]?.[2] < 0 && rows[k + 2]?.[2] < 0,
    );
    for (let k = -1; k < rows.length; k++) {
      const at = k + 5;
      active[at] |= flag;
      const r = rows.slice(k + 1, k + 4);
      if (r.length !== 3 || r.some((q) => q[2] >= 0 || q[3] !== 1)) continue;
      pass[at] |= flag;
      if (k + 3 - first <= test.window) fast[at] |= flag;
    }
  });
  let best = 0,
    earliest = 0;
  const count = (seen, quick, paid) => {
    if (paid > ceiling) return;
    best = Math.max(best, pop[seen]);
    earliest = Math.max(earliest, pop[quick]);
    enumerated++;
  };
  for (let a = 4; a < m; a++) {
    const askA = pop[active[a]];
    count(pass[a], fast[a], askA);
    for (let b = a + 3; b < m; b++) {
      const askB = askA + pop[active[b] & ~pass[a]];
      if (askB > ceiling) continue;
      const seen = pass[a] | pass[b],
        quick = fast[a] | (fast[b] & ~pass[a]);
      count(seen, quick, askB);
      for (let c = b + 3; c < m; c++) {
        const askC = askB + pop[active[c] & ~seen];
        count(seen | pass[c], quick | (fast[c] & ~seen), askC);
      }
    }
  }
  assert.equal(best, calendar.shared.best.confirmed);
  assert.equal(earliest, test.fixed.timely);
  let seen = 0,
    quick = 0,
    paid = 0,
    last = -1;
  for (const j of test.fixed.visits) {
    assert.ok(j >= last + 3 && j >= 4 && j < m);
    last = j;
    paid += pop[active[j] & ~seen];
    quick |= fast[j] & ~seen;
    seen |= pass[j];
  }
  assert.equal(paid, test.fixed.orders);
  assert.equal(pop[seen], test.fixed.confirmed);
  assert.equal(pop[quick], earliest);
}
console.log(
  "Shared calendar verified",
  calendar.deadlines.length,
  "deadlines and",
  enumerated,
  "affordable appointment lists across those deadlines.",
);
