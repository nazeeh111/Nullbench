"use strict";
const byId = (id) => document.getElementById(id);
const lab = JSON.parse(byId("payload").textContent);
const report = lab.report,
  work = byId("work");
const state = {
  page: "link",
  scan: "0",
  extraByte: false,
  pattern: "plan",
  drop: "auto",
  envelope: 1,
  decoder: "original",
  erase: "none",
  guard: 1,
  mask: "1",
  unit: "CA2",
  rule: "fast",
  reveal: false,
  cell: "B0006",
  first: 127,
  at: 27,
  rig: "stream",
  position: 1,
  deadline: 5,
};
const mint = "#73e2c1",
  gold = "#ffc573",
  faint = "#b2cbc7",
  grid = "#305050",
  night = "#112d2e";
const fmt = (v, n = 0) =>
  Number(v).toLocaleString("en-US", {
    maximumFractionDigits: n,
    minimumFractionDigits: n,
  });
const mah = (v, n = 1) => fmt(v / 1000, n) + " mAh";
const hz = (mh) => (mh >= 1000000 ? mh / 1000000 + " kHz" : mh / 1000 + " Hz");
const time = (us) =>
  us >= 1e6 ? fmt(us / 1e6, 2) + " s" : fmt(us / 1000, 1) + " ms";
const amount = (q) => Number(q[0]) / Number(q[1]);
const esc = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const sign = (n) => (n > 0 ? "+" : "") + n;
const badge = (positive, label) =>
  `<b class="${positive ? "good" : "miss"}">${label}</b>`;
function heading(title, lead) {
  return `<div class="intro"><h1>${title}</h1><p>${lead}</p></div>`;
}
function button(key, text, kind = "", data = "") {
  return `<button id="${key}" class="${kind}" ${data}>${text}</button>`;
}
function select(label, key, options, current) {
  return `<div class="align"><label for="${key}">${label}</label><select id="${key}">${options.map(([k, x]) => `<option value="${esc(k)}"${k === current ? " selected" : ""}>${esc(x)}</option>`).join("")}</select></div>`;
}
function segment(label, name, options, active) {
  return `<div class="seg" role="group" aria-label="${label}">${options.map(([k, text]) => button(name + k, text, "", `data-field="${name}" data-value="${k}" aria-pressed="${k === active}"`)).join("")}</div>`;
}
const row = (label, v) =>
  `<div class="metric"><span>${label}</span><b>${v}</b></div>`;
function table(fields, rows, hot = -1) {
  return `<div class="scroll" tabindex="0" role="region" aria-label="${esc(fields[0])} table"><table><thead><tr>${fields.map((item) => `<th scope="col">${item}</th>`).join("")}</tr></thead><tbody>${rows.map((items, i) => `<tr class="${i === hot ? "selected" : ""}">${items.map((x) => `<td>${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function chart(title, memo, graph, hint, extra = "") {
  return `<figure class="board"><div class="tagline"><b>${title}</b><span>${memo}</span></div>${graph}${extra}<figcaption><p>${hint}</p></figcaption></figure>`;
}
function panel(bar, fig, info, foot = "") {
  return `<section class="panel">${bar ? `<div class="bar">${bar}</div>` : ""}<div class="split">${fig}<aside>${info}</aside></div>${foot ? `<div class="foot">${foot}</div>` : ""}</section>`;
}
function section(title, copy, html = "") {
  return `<section class="panel block separate"><h2>${title}</h2><p>${copy}</p>${html}</section>`;
}
function slider(key, title, max, value, caption) {
  return `<div class="track"><input id="${key}" type="range" min="0" max="${max}" value="${value}" aria-label="${title}" aria-valuetext="${esc(caption)}"><output for="${key}">${caption}</output></div>`;
}
function surface(title, body, width, height) {
  return `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(title)}" xmlns="http://www.w3.org/2000/svg"><title>${esc(title)}</title><rect width="${width}" height="${height}" fill="${night}"/>${body}</svg>`;
}
const line = (x1, y1, x2, y2, c = grid, w = 1, d = "") =>
  `<line x1="${x1}" x2="${x2}" y1="${y1}" y2="${y2}" stroke="${c}" stroke-width="${w}" ${d ? `stroke-dasharray="${d}"` : ""}/>`;
const text = (x, y, s, c = faint, anchor = "start", size = 14) =>
  `<text x="${x}" y="${y}" font-size="${size}" fill="${c}" text-anchor="${anchor}" font-family="Arial,sans-serif">${esc(s)}</text>`;
const circle = (x, y, c, r = 4) =>
  `<circle cx="${x}" cy="${y}" r="${r}" fill="${c}" stroke="${night}" stroke-width="1.6"/>`;
function plot({
  name,
  points,
  other,
  xtitle,
  lo,
  hi,
  threshold,
  label,
  mark,
  markText,
  focus = false,
  format = (v) => fmt(v, 1),
  bars = false,
}) {
  const narrow = window.innerWidth < 560;
  const w = narrow ? 432 : 744,
    h = narrow ? 310 : 318,
    L = 68,
    T = 36,
    B = h - 54,
    R = w - 20;
  const min = points[0][0],
    max = points[points.length - 1][0];
  const x = (v) => L + ((v - min) * (R - L)) / Math.max(1, max - min),
    y = (v) => B - ((v - lo) * (B - T)) / (hi - lo);
  let s = "";
  for (let i = 0; i <= 4; i++) {
    const f = lo + ((hi - lo) * i) / 4;
    s += line(L, y(f), R, y(f));
    if (threshold === undefined || Math.abs(y(f) - y(threshold)) > 15)
      s += text(L - 10, y(f) + 5, format(f), faint, "end");
  }
  let last = -Infinity;
  const intervals = narrow ? 4 : 6;
  for (let i = 0; i <= intervals; i++) {
    const t = Math.round(min + ((max - min) * i) / intervals);
    if (t === last) continue;
    last = t;
    s += text(x(t), B + 22, fmt(t), faint, "middle");
  }
  s += text((L + R) / 2, h - 6, xtitle, faint, "middle");
  if (threshold !== undefined) {
    s +=
      line(L, y(threshold), R, y(threshold), gold, 1.5, "5 5") +
      text(L - 10, y(threshold) + 5, format(threshold), gold, "end");
    if (label) s += text(L + 8, y(threshold) - 9, label, gold);
  }
  const curve = (a, c, stroke) =>
    `<polyline points="${a.map(([i, v]) => x(i).toFixed(2) + "," + y(v).toFixed(2)).join(" ")}" fill="none" stroke="${c}" stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round"/>`;
  if (other) s += curve(other, gold, 2.7);
  s += curve(points, mint, points.length > 520 ? 1.8 : 2.8);
  if (focus)
    for (const [i, v] of points.slice(-3))
      s += circle(x(i), y(v), gold, narrow ? 4.5 : 5);
  if (bars) for (const [i, v] of points) s += circle(x(i), y(v), mint, 4);
  if (mark !== undefined) {
    const [i, v] =
      points.find((p) => p[0] === mark) || points[points.length - 1];
    s +=
      line(x(i), T - 6, x(i), B, gold, 1.5, "4 4") +
      circle(x(i), y(v), gold, 6.5);
    const a = x(i) > (L + R) / 2;
    s += text(
      x(i) + (a ? -4 : 4),
      18,
      markText || fmt(mark),
      gold,
      a ? "end" : "start",
      15,
    );
  }
  return surface(name, s, w, h);
}
function deviceLabel(k) {
  if (k.startsWith("CA")) return k + " · room";
  return k.slice(4) + " · −" + k.slice(1, 3) + " °C";
}
function shortDecision(status) {
  return (
    {
      confirmed: "Confirmed",
      unconfirmed: "Early alert",
      "no-alert": "No alert",
      miss: "Miss",
      abstained: "Abstained",
      incomplete: "Incomplete",
      quiet: "Quiet",
    }[status] || status
  );
}
function priceCloud() {
  const data = lab.prices;
  const w = window.innerWidth < 560 ? 432 : 744,
    h = 282,
    L = 62,
    T = 32,
    B = h - 52,
    R = w - 16;
  const x = (v) => L + ((Math.log10(v) + 0.3) * (R - L)) / 4.1;
  const vals = data.map((a) => a[1]);
  const lo = Math.floor(Math.min(...vals) / 50) * 50 - 10;
  const hi = Math.ceil(Math.max(...vals) / 500) * 500;
  const sy = (v) => Math.sign(v) * Math.log10(1 + Math.abs(v) / 35);
  const y = (v) => B - ((sy(v) - sy(lo)) * (B - T)) / (sy(hi) - sy(lo));
  let s = "";
  for (const level of [-1000, -250, -50, 0, 100, 500, 2000])
    if (level >= lo && level <= hi) {
      s +=
        line(
          L,
          y(level),
          R,
          y(level),
          level === 0 ? gold : grid,
          1,
          level === 0 ? "4 4" : "",
        ) + text(L - 10, y(level) + 4, fmt(level), faint, "end");
    }
  for (const t of [1, 10, 100, 1000])
    s += text(x(t), B + 22, t < 1000 ? t + " ms" : "1 s", faint, "middle");
  for (const [ms, gap] of data)
    s += `<circle cx="${x(ms).toFixed(2)}" cy="${y(gap).toFixed(2)}" r="2.9" fill="${gap > 0 ? mint : "#7c9c99"}" opacity=".77"/>`;
  const pick = data.find((v) =>
    state.rule === "fast"
      ? v[2] === 0 && v[3] === 20
      : v[2] === 1 && v[3] === 32,
  );
  s +=
    line(x(pick[0]), T - 4, x(pick[0]), B, gold, 1.5, "5 4") +
    circle(x(pick[0]), y(pick[1]), gold, 7);
  s += text(
    x(pick[0]) - 4,
    16,
    state.rule === "fast" ? "Fastest" : "Largest gap",
    gold,
    "end",
    15,
  );
  s += text(
    (L + R) / 2,
    h - 6,
    "Exposure per visit · log scale",
    faint,
    "middle",
  );
  return surface(
    "All 528 frequency pairs on CA1, plotted by price and separation",
    s,
    w,
    h,
  );
}

function linkChart() {
  const trial = lab.link,
    corrected = state.decoder === "integer";
  const narrow = window.innerWidth < 560,
    w = narrow ? 432 : 744,
    h = narrow ? 308 : 322;
  const L = 52,
    T = 38,
    R = w - 20,
    B = h - 50;
  const lo = corrected ? -2.5 : -20,
    hi = corrected ? 2.5 : 5;
  const x = (k) => L + (k * (R - L)) / 255,
    y = (v) => T + ((hi - v) * (B - T)) / (hi - lo);
  const initial = trial.endpoint_error_centi.map((v) => v / 100),
    fixed = trial.fixed_error_q8.map((v) => v / 256);
  const error = corrected ? fixed : initial;
  const color = corrected ? mint : gold;
  let s = `<rect x="${L}" y="${y(2)}" width="${R - L}" height="${y(-2) - y(2)}" fill="#1b4842"/>`;
  for (const v of corrected ? [-2, -1, 0, 1, 2] : [-20, -15, -10, -5, 0, 5]) {
    s += text(L - 12, y(v) + 5, v > 0 ? "+" + v : v, faint, "end", 15);
    s += line(L, y(v), R, y(v), v === 0 ? "#678482" : grid, 1);
  }
  for (const v of [-2, 2]) s += line(L, y(v), R, y(v), mint, 1.4, "5 5");
  for (const k of [0, 64, 128, 192, 255])
    s += text(x(k), B + 22, k, faint, "middle");
  const path = (values, c, width) =>
    `<polyline points="${values.map((v, i) => x(i).toFixed(2) + "," + y(v).toFixed(2)).join(" ")}" stroke-width="${width}" stroke="${c}" fill="none" stroke-linejoin="round"/>`;
  if (!corrected) s += path(fixed, mint, 1.6);
  s += path(error, color, 2.6);
  for (const p of [0, 120, 238, 255]) {
    const c =
      state.erase === String(p)
        ? "#a3b5b3"
        : p === 0 || p === 255
          ? mint
          : color;
    const v = y(error[p]);
    s += circle(x(p), v, c, 6);
    if (p === 120 || p === 238) {
      s += line(x(p), v + 7, x(p), Math.min(B, v + 26), c, 1.2);
      s += text(
        x(p) + (p === 238 ? (corrected ? -3 : 2) : 0),
        Math.min(B, v + 42),
        p === 238 ? "238" : "120",
        c,
        p === 238 ? (corrected ? "end" : "start") : "middle",
        15,
      );
    }
  }
  s += text(
    L,
    18,
    corrected ? "Integer correction" : "Endpoint correction",
    color,
    "start",
    15,
  );
  s += text(
    R,
    18,
    corrected ? "Limit ±2" : "Integer correction",
    mint,
    "end",
    15,
  );
  s += text(
    (L + R) / 2,
    h - 6,
    "Command sent to the analog output",
    faint,
    "middle",
  );
  return surface(
    "Reconstruction errors for every command in the repeat sweep",
    s,
    w,
    h,
  );
}

function linkLab() {
  const first = lab.extension.converter;
  const corrected = state.decoder === "integer",
    challenge = first.settings;
  const lost = challenge.indexOf(Number(state.erase));
  const lower = lost < 0 ? Math.min(...first.loss) : first.loss[3 - lost];
  const r = first.guarded[state.guard];
  const verdict = corrected
    ? !r.misses.length
      ? "All commands pass"
      : "Outside the guard"
    : "Endpoints pass";
  const result = corrected
    ? 256 - r.misses.length
    : first.initial.direct_misses;
  const bar =
    `<h2>ESP32 analog loopback</h2>` +
    segment(
      "Select decoder",
      "decoder",
      [
        ["original", "Endpoint trim"],
        ["integer", "Integer repair"],
      ],
      state.decoder,
    );
  const figure = chart(
    "Signed error · command units",
    "Repeat sweep · 256 settings",
    linkChart(),
    corrected
      ? "The trace shows measured means. The side panel applies the selected uncertainty to those means before checking the limit."
      : "The shaded band is the allowed error. Both endpoints are inside. Two extra settings, 120 and 238, expose the bend.",
  );
  const info = corrected
    ? `<div><div class="side-title">${verdict}</div><div class="big">${result} <span>of 256 within limit</span></div></div>
    ${select(
      "Mean allowance",
      "guard",
      [
        [0, "As recorded"],
        [1, "±4 counts"],
        [2, "±9 counts"],
        [3, "±12 counts"],
      ],
      state.guard,
    )}
    <div>${row("Worst error", fmt(r.worst_q8 / 256, 3))}${row("Worst command", r.worst_index)}${row("Output reversals", "0 of 262,080 steps")}</div>
    <p class="tiny">${r.misses.length ? "First misses at " + r.misses.slice(0, 5).join(", ") + "." : "One change of slope at raw count 3,072. Every possible sum of 64 readings was checked."}</p>
    ${button("downloadCpp", "Save C++ decoder", "primary")}`
    : `<div><div class="side-title">${verdict}</div><div class="big">${result} <span>of 256 miss the limit</span></div></div>
    <p>Both endpoints agree within two commands. Inside the range, the same correction is off by as much as ${fmt(first.initial.max_direct_milli / 1000, 2)} commands.</p>
    <div>${row("Added checks", "120 and 238")}${row("Certain misses at ±4 counts", first.initial.certain_misses)}</div>
    ${button("useDecoder", "Try the integer repair", "primary")}
    <p class="tiny">The correction is specific to this board and its test setup.</p>`;
  const selectMissing = select(
    "Discard a reading",
    "erase",
    [
      ["none", "Keep all four"],
      ...challenge.map((n) => [String(n), "Discard " + n]),
    ],
    state.erase,
  );
  const reasoning =
    lost < 0
      ? "Each remaining triple has a different best possible line. The lower bound shown takes the weakest of the four tests."
      : "The selected measurement is ignored. The remaining three still rule out a single gain and offset.";
  const comparisons = challenge.map((n, i) => [
    n + (n === 0 || n === 255 ? " · original" : " · added"),
    i === lost ? "Discarded" : "Kept",
    sign(lab.link.endpoint_error_centi[n] / 100),
    fmt(lab.link.fixed_error_q8[n] / 256, 3),
  ]);
  const alias = first.collision;
  return (
    heading(
      "Two checks passed. The link lost accuracy.",
      "A board sends one of 256 commands through an analog output and reads it back. Fit gain and offset at the two ends, then test the same correction on a separate sweep.",
    ) +
    panel(
      bar,
      figure,
      info,
      "This study measures command recovery across the combined output and input. The two-command limit and endpoint screen are application choices. This is a replay of recorded hardware.",
    ) +
    `<section class="panel separate"><div class="bar"><h2>Can any straight line fix it?</h2>${selectMissing}</div>
      <div class="columns block"><div><div class="big">≥ ${fmt(lower / 1000, 3)} <span>commands of error</span></div><p>${reasoning}</p>
       <p>Each pair alone can pass. With only one extra setting, discarding that setting would leave just the original endpoints.</p>
       <div class="row">${button("saveRegression", "Save four-setting regression")}</div></div>
       ${table(["Command", "Proof", "Original error", "Repaired"], comparisons, lost)}</div></section>` +
    section(
      "A second board lost information at the input",
      `A multimeter indicated ${fmt(alias.target_uv[0] / 1e6, 3)} V and ${fmt(alias.target_uv[1] / 1e6, 3)} V. Both produced the identical mean code ${fmt(alias.code)} on the ESP32-C3 repeat. With ±2 mV reference error, a code-only lookup must miss at least one by ${fmt(alias.minimum_error_uv / 1000, 1)} mV. The project’s range coverage check passed. Accurate reconstruction is a separate requirement.`,
      `<div class="row">${button("seeAnalog", "Save converter evidence", "link")}</div>`,
    ) +
    section(
      "Try a different analog link",
      "For a compatible 8-bit output and 12-bit input, supply two sweeps with code and raw_mean columns. The first run writes a test plan. A verified second run can add the acceptance checks and a decoder.",
      `<pre>python3 -m tools.fieldcheck link fit build/link first.csv
python3 -m tools.fieldcheck link verify build/link first.csv repeat.csv</pre>
          <p>The first correction used two separate lines and passed all 256 recorded settings within ±4 counts. The monotone integer version was engineered after that evaluation and retested on the same sweep. Both are offline proposals.</p>`,
    )
  );
}
// The eight logical returns are observed simultaneously. The matrix compares
// the short packet with the full-frame classification at every setting.
function gateMap(scans, lanes, selected) {
  const slim = window.innerWidth < 560,
    w = slim ? 432 : 744,
    start = slim ? 57 : 86,
    column = (w - start) / 3,
    step = slim ? 36 : 38,
    h = 48 + 8 * step;
  let s = text(2, 24, "Lane", faint, "start", slim ? 16 : 15);
  const descriptions = [];
  for (const [i, scan] of scans.entries()) {
    const label = ["Before", "Extra scan", "Repaired"][i];
    descriptions.push(label);
    const x = start + i * column,
      center = x + column / 2,
      focus = i === selected;
    if (focus)
      s += `<rect x="${x + 1}" y="1" width="${column - 3}" height="${h - 2}" rx="9" fill="#1e4140" stroke="#719e94" />`;
    s += text(
      center,
      24,
      label,
      focus ? "white" : faint,
      "middle",
      slim ? 16 : 15,
    );
    for (const [j, lane] of lanes.entries()) {
      const y = 54 + j * step,
        level = scan.booked.returns[lane],
        count = scan.census[lane][level],
        switching = level === "switching",
        c = switching ? mint : gold;
      const word = switching ? "Live" : level === "high" ? "High" : "Low";
      if (!i) {
        s += text(4, y + 5, "R" + lane, "#e5f1ec", "start", slim ? 16 : 15);
        if (j % 2 === 0) s += line(0, y - step / 2, w, y - step / 2, grid);
      }
      // Shape and text both encode the observed state. No trace is implied.
      if (switching) s += circle(x + 16, y, c, 4.5);
      else
        s += line(
          x + 10,
          y + (level === "high" ? -4 : 4),
          x + 22,
          y + (level === "high" ? -4 : 4),
          c,
          3,
        );
      s += text(x + (slim ? 27 : 32), y + 5, word, c, "start", slim ? 16 : 15);
      s += text(
        x + column - (slim ? 10 : 20),
        y + 5,
        fmt(count),
        focus ? "white" : faint,
        "end",
        slim ? 15 : 16,
      );
      descriptions.push("R" + lane + " " + word + " in " + count + " captures");
    }
  }
  return surface(
    "Four-byte reading and number of matching full captures. " +
      descriptions.join(". "),
    s,
    w,
    h,
  );
}

// Enumerate 40-sample live signals. End runs can be clipped. Each possible
// trigger alignment appears once per distinct bit string.
function gateSignals(low, high) {
  const all = [];
  function grow(s, run) {
    if (s.length === 40) {
      all.push(s);
      return;
    }
    const bit = s.at(-1);
    if (run < high) grow(s + bit, run + 1);
    if (s.length === run || run >= low) grow(s + (bit === "1" ? "0" : "1"), 1);
  }
  grow("1", 1);
  grow("0", 1);
  return all;
}
function gateProbe(offsets, loss, mode) {
  const law = lab.gates.first.theorem.envelopes[mode];
  const entries = gateSignals(law.short, law.long);
  const removed = loss === "auto" ? offsets : [Number(loss)];
  let worst = null;
  for (const lost of removed) {
    const kept = offsets.filter((i) => i !== lost);
    const places = kept.flatMap((n) =>
      Array.from({ length: 8 }, (_, j) => 8 * n + j),
    );
    for (const bits of entries) {
      const ones = places.reduce((n, i) => n + Number(bits[i]), 0);
      const distance = Math.min(ones, places.length - ones);
      if (worst && worst.distance <= distance) continue;
      const stuck = ones * 2 > places.length ? "1" : "0";
      const flip = places.find((i) => bits[i] !== stuck) ?? -1;
      worst = {
        distance,
        lost,
        bits,
        kept,
        flip,
        stuck,
        trials: entries.length * removed.length,
      };
    }
  }
  return worst;
}

function gateSketch(trial) {
  const narrow = window.innerWidth < 560,
    w = narrow ? 432 : 744,
    col = w / 5,
    side = narrow ? 4 : 8,
    slot = (col - 2 * side) / 8;
  const inspected = (k) => trial.kept.includes(k);
  let s = "";
  for (let k = 0; k < 5; k++) {
    const left = k * col,
      paid = inspected(k),
      lost = k === trial.lost,
      c = paid ? mint : lost ? gold : faint;
    s += `<rect x="${left + 2}" y="6" width="${col - 4}" height="75" rx="6" fill="${paid ? "#1d4241" : night}" stroke="${paid ? "#527870" : c}" ${paid ? "" : 'stroke-dasharray="4 4"'}/>`;
    s += text(left + col / 2, 33, "Byte " + k, c, "middle", narrow ? 16 : 15);
    s += text(
      left + col / 2,
      60,
      paid ? "Kept" : lost ? "Lost" : "Skipped",
      c,
      "middle",
      narrow ? 15 : 14,
    );
    if (k) s += line(left, 94, left, 263, grid, 1, "4 4");
  }
  s += text(2, 108, "Live signal  ·  40 samples", faint, "start", 16);
  s += text(2, 207, "Received bits after up to one flip", faint, "start", 16);
  for (let i = 0; i < 40; i++) {
    const k = Math.floor(i / 8),
      x = k * col + ((i % 8) * col) / 8,
      paid = inspected(k),
      value = trial.bits[i],
      flip = i === trial.flip,
      y = value === "1" ? 128 : 163,
      ink = paid ? mint : "#7f9894";
    if (i && trial.bits[i - 1] !== value) s += line(x, 128, x, 163, ink, 3);
    s += line(x, y, x + col / 8, y, ink, 3);
    const cx = k * col + side + ((i % 8) + 0.5) * slot;
    if (paid) {
      const digit = flip ? trial.stuck : value;
      s += text(
        cx,
        241,
        digit,
        flip ? gold : digit === trial.stuck ? faint : mint,
        "middle",
        narrow ? 14 : 18,
      );
      if (flip || digit !== trial.stuck)
        s += circle(cx, 254, flip ? gold : mint, 3.25);
    } else if (i % 8 === 0)
      s += line(k * col + 12, 236, (k + 1) * col - 12, 236, grid, 2);
  }
  return surface(
    `Synthetic live signal ${trial.bits}. Byte ${trial.lost} lost. ${trial.distance} bits separate the retained signal from constant ${trial.stuck} before a bit error.`,
    s,
    w,
    268,
  );
}

function gateBudget() {
  const first = lab.gates.first;
  const offsets = {
    plan: first.plan.offsets,
    trimmed: [0, 1, 3],
    adjacent: [0, 1, 2, 3],
  }[state.pattern];
  const trial = gateProbe(offsets, state.drop, state.envelope);
  const robust = trial.distance >= 3;
  const remaining = Math.max(0, trial.distance - 1);
  const settings =
    select(
      "Lost byte",
      "drop",
      [
        ["auto", "Worst choice"],
        ...offsets.map((i) => [String(i), "Byte " + i]),
      ],
      state.drop,
    ) +
    select(
      "Run length",
      "envelope",
      first.theorem.envelopes.map((v, i) => [
        i,
        v.short + "–" + v.long + " samples",
      ]),
      state.envelope,
    );
  const bar =
    "<h2>What can one lost byte hide?</h2>" +
    segment(
      "Read positions",
      "pattern",
      [
        ["plan", "Four spaced"],
        ["trimmed", "Three spaced"],
        ["adjacent", "Four adjacent"],
      ],
      state.pattern,
    );
  const graphic = chart(
    "Synthetic stress test",
    "Worst of " + fmt(trial.trials) + " cases",
    gateSketch(trial),
    trial.flip < 0
      ? "Every retained bit already matches a constant level. No error is needed to hide activity."
      : "Gold marks the bit flipped toward a constant level. Teal dots mark any remaining differences. The trigger can start anywhere in a high or low run.",
  );
  const result = `<div aria-live="polite"><div class="side-title">${badge(robust, robust ? "Activity remains detectable" : "A live signal can look constant")}</div>
    <div class="big">${remaining} <span>${remaining === 1 ? "bit differs" : "bits differ"} from a constant ${trial.stuck}</span></div></div>
    <p>${robust ? "After a single bit error, at least two samples still contradict either constant level." : "This packet could also come from a constant " + (trial.stuck === "1" ? "high" : "low") + " return with at most one bit error."}</p>
    ${settings}
    <div>${row("Byte offsets", offsets.join(", "))}${row("Distance before error", trial.distance + " bits")}</div>`;
  return `<div class="separate">${panel(
    bar,
    graphic,
    result,
    "Each byte contains eight consecutive samples. A run is an unbroken stretch of highs or lows. We test every live 40-sample pattern, allowing shorter runs at the ends. Choose “Worst choice” to try every single-byte loss.",
  )}</div>`;
}

function motionChart(series, limit) {
  const compact = window.innerWidth < 560,
    w = compact ? 432 : 744,
    left = 72,
    right = w - 72,
    x = (k) => left + (k * (right - left)) / 24;
  let s = `<rect x="${left}" y="40" width="${x(limit) - left}" height="197" fill="#453e2b"/>`;
  for (const k of [0, limit, 10, 15, 20, 24]) {
    s += line(
      x(k),
      40,
      x(k),
      237,
      k === limit ? gold : grid,
      k === limit ? 2 : 1,
      k === limit ? "5 4" : "",
    );
    s += text(x(k), 264, k, k === limit ? gold : faint, "middle", 16);
  }
  s +=
    text(0, 23, "Bytes", faint, "start", 16) +
    text(x(limit), 23, "Limit", gold, "middle", 16) +
    text(w - 2, 23, "Range", faint, "end", 16);
  const labels = [];
  for (const [i, { cost, result }] of series.entries()) {
    const y = 62 + i * 51,
      ink = !result ? faint : result.minimum > limit ? mint : gold;
    s += text(5, y + 5, cost, ink, "start", 17);
    if (!result) {
      s += line(left, y, right, y, "#668281", 1, "4 6");
      s += text(w - 2, y + 5, "?", faint, "end", 17);
      continue;
    }
    const { minimum: a, maximum: b } = result;
    s +=
      line(x(a), y, x(b), y, ink, 5) +
      circle(x(a), y, ink, 6) +
      circle(x(b), y, ink, 6);
    s += text(w - 2, y + 5, a + "–" + b, ink, "end", 17);
    labels.push(`${cost} bytes, ${a} to ${b} samples`);
  }
  return surface(
    "Bounds on movement of return 15. " + labels.join(". "),
    s,
    w,
    276,
  );
}
function motionLab() {
  const { contrast, extension } = lab.gates,
    source = contrast.cases.repaired[6],
    policy = contrast.plan,
    run = extension.channels[6],
    { bytes, extra, follow } = run.first,
    { lane, offset, setting } = follow.queries[0],
    plan = follow.plans[0].proof;
  const series = source.report.steps.map((step) => ({
    cost: step.positions.length * policy.lanes.length * policy.settings,
    result: step.result.find((v) => v.lane === lane),
  }));
  const purchased = state.extraByte;
  series.push({
    cost: bytes + extra,
    result: purchased
      ? follow.decision.result.find((v) => v.lane === lane)
      : null,
  });
  const result = series.at(purchased ? -1 : -2).result;
  const [a, b] = source.competing[0].map((v) => v.target.movement);
  const fig = chart(
    "Pulse movement · samples",
    "Return " + lane,
    motionChart(series, policy.rise_change_limit),
    "Each line spans the smallest and largest movement consistent with the readings and the shared trigger shift. Motion must exceed five samples in every explanation.",
  );
  const body = `<div aria-live="polite"><div class="side-title">${badge(purchased, purchased ? "Motion confirmed under the model" : "Two explanations still fit")}</div>
    <div class="big">${result.minimum}–${result.maximum} <span>samples of movement</span></div></div>
    <p>${purchased ? `The new reading excludes both extremes. Even the smallest remaining change exceeds five samples. All ${run.outcomes.resolved} starting offsets also resolved on these same buffers.` : `At ${bytes} bytes, both ${a} and ${b} samples of movement fit. The first is inside the allowed band. The second exceeds it.`}</p>
    <div>${row(purchased ? "Read" : "Requested", "Lane " + lane + " · byte " + offset + " · setting " + setting)}${row("Total bytes read", bytes + (purchased ? extra : 0))}</div>
    ${button("buyByte", purchased ? "Reset to 96 bytes" : "Buy the 97th byte", purchased ? "" : "primary")}
    <p class="tiny">Guaranteeing the exact rising position at setting 0 can require ${plan.cost} more bytes. Here the motion decision ${purchased ? "needed just one." : "may stop earlier."}</p>`;
  return panel(
    "<h2>Does the pulse follow the command?</h2><span class='mini'>Channel 6 · settings 0 and 65,535</span>",
    fig,
    body,
    `<strong>Exact repetition matters.</strong> At each endpoint, all 682 complete periods on lane 15 repeated the same ${policy.period_bits} samples. Allow one sample of jitter on the next rising edge and either onset, 5 or 7, could shift to 6. Both explanations then survive. This checks only two endpoints.`,
  );
}

function gateLab() {
  const { first, second } = lab.gates,
    lanes = first.plan.logical_lanes;
  const all = [first.full, second.supplementary, second.repaired];
  const index = Number(state.scan),
    scan = all[index],
    count = scan.acquisition.points;
  const extra = index === 1;
  const counter = [first.counter, null, second.counter][index];
  const stopped = lanes.filter((k) => scan.booked.returns[k] !== "switching");
  const mode = lab.gates.control.control;
  const restored = mode.report.full.result.find((r) => r.lane === 9);
  const bar =
    "<h2>Gate returns</h2>" +
    segment(
      "Select acquisition",
      "scan",
      [
        ["0", "Before"],
        ["1", "Extra scan"],
        ["2", "Repaired"],
      ],
      state.scan,
    );
  const picture = chart(
    "Eight simultaneous returns",
    "Four bytes per lane",
    gateMap(all, lanes, index),
    "Live means switching. Each column starts with a 32-byte check across eight lanes. The numbers count full captures that agree with those readings.",
  );
  const evidence = `<div aria-live="polite"><div class="side-title">${extra ? "Extra scan before repair" : index ? "After fixture repair" : "Before fixture repair"}</div>
      <div class="big">${lanes.length - stopped.length} <span>of 8 returns switching</span></div></div>
      <p>${
        [
          "Returns 10 and 12 stayed high in every capture. Both gate partners, 11 and 13, switched. The separate event check passed.",
          "The extra scan broke the prediction. Return 9 also stayed low because gate B was disabled. Before repair, a separate check after restoring the mode found " +
            restored.minimum +
            "–" +
            restored.maximum +
            " samples of motion on return 9. Returns " +
            mode.static.join(" and ") +
            " stayed high.",
          "Both formerly high returns now switch. Each 64-byte command comparison also confirmed movement of at least eight samples on the corresponding return, 10 or 12.",
        ][index]
      }</p>
      <div>${row("Events received", counter ? fmt(counter.phase_events) + " of " + fmt(first.counter.phase_events) : "No paired count")}
      ${row("Gate captures", count)}${row("Minimum distance after one loss", scan.windows.minimum + " bits")}</div>
      ${button("saveGate", "Save four-byte plan", "primary")}`;
  return (
    heading(
      "Can one more byte settle the decision?",
      "Returns 10 and 12 responded after repair in 64 bytes per comparison. Lane 15 switched both before and after the repair. On this separate lane, can we tell whether the command moved the pulse?",
    ) +
    motionLab() +
    `<div class="separate">` +
    panel(
      bar,
      picture,
      evidence,
      `The timing board counted all ${fmt(first.counter.phase_events)} events before and after repair. The owner reported repairing shorts on physical channels 5 and 9, mapped to logical returns 10 and 12. A constant return alone cannot identify the cause.`,
    ) +
    `</div>` +
    gateBudget() +
    section(
      "Why four spaced bytes?",
      `With offsets 0, 1, 3 and 4, losing any byte leaves an intact pair three bytes apart. When runs last 19–29 samples, that pair contains at least three of each bit. The original search ruled out all ${first.proof.lower.reduce((n, r) => n + r.excluded, 0)} cheaper choices in the 12-byte menu. The shortest complete live run in the recordings was 21 samples and the longest observed span was 27. At least five bits distinguished every tested live window from a constant after any one lost byte.`,
      `<p>These are archived measurements of one repair. The return test checks activity only. The stress test uses generated signals and never changes the saved plan.</p><details><summary>Check your own recorded returns</summary><p>After qualifying the stimulus, mapping and run lengths, supply decimal bytes at offsets 0, 1, 3 and 4. Keep a row per offset. A blank field marks one known loss per lane. Compare two recordings from the same setup using the command below.</p><pre>offset,lane8,lane9,lane10,lane11,lane12,lane13,lane14,lane15</pre><pre>python3 -m tools.fieldcheck gate first.csv --compare repeat.csv</pre></details><div class="row">${button("saveGateStudy", "Save measurement evidence", "link")}</div>`,
    )
  );
}

function coupledMask() {
  const b = cellCurrent(),
    spec = lab.cells.find((v) => v.unit === state.cell);
  const offer = b.coupled[Number(state.mask)];
  if (offer.status !== "minimum") return;
  const settings = {
    limit_mah: spec.threshold,
    nominal_a: b.load,
    voltage_uv: 5000,
    current_ua: 20000,
    clock_ppm: 500,
    endpoint_uv: 2700000,
  };
  jsonFile("shared-" + spec.unit + "-" + b.first + ".json", {
    format: "nullbench-current-mask/1",
    armed: false,
    required_mah: spec.threshold,
    nominal_a: b.load,
    settings,
    requires_idle_record: offer.interlock,
    loss_budget: offer.dropped,
    offsets: offer.offsets,
    basis: "one-based offset after the last early-screen sample",
    scope: "known recordings only",
    lower_bound: offer.lower,
    history: [spec.unit, b.first],
    reference: lab.receipt,
  });
}
function retro(b) {
  const plan = b.coupled[Number(state.mask)],
    good = plan.status === "minimum";
  const menu = select(
    "Fixture model",
    "mask",
    [
      ["0", "Ordinary"],
      ["1", "One lost reading"],
      ["2", "Idle record"],
      ["3", "Idle record + one loss"],
    ],
    state.mask,
  );
  const reason = good
    ? `One list of ${plan.lower} extra readings covers all three known discharges. ${plan.lower ? "The best smaller budget on run " + plan.example[1] + " can only bound charge to " + fmt(plan.one_fewer_uah / 1e6, 6) + " Ah." : "The timer, screen and terminal voltage are sufficient under this model."}`
    : "Even all the available current readings fail to certify discharge " +
      plan.example[1] +
      " under this model.";
  return `<section class="panel separate"><div class="bar"><h2>Retrofit all three records</h2>${menu}</div><div class="block">
   <div class="big">${good ? plan.lower : "No solution"} <span>${good ? "extra readings" : "with this model"}</span></div><p>${reason}</p>
   <p>${plan.interlock ? "The stronger bound needs an independent record of idle current up to the last unloaded sample. That record is an assumption here." : "The original current ceiling applies from the first timestamp."} ${plan.dropped ? "Any one requested post-screen current may be missing." : "All scheduled readings must be present."}</p>
   ${good ? `<div class="row">${button("saveRetro", "Save shared sample list")}</div>` : ""}
   <p class="rule tiny">This comparison uses all three records for design. The frozen first-run replay above stays unchanged. On ${b.both} of these three runs both channels also met the stricter charge endpoint check.</p></div></section>`;
}

function spectralLab() {
  const c = report.impedance,
    unit = c.cases.find((s) => s.cell === state.unit),
    rule = state.rule,
    trial = unit.rules[rule],
    model = c.rules[rule];
  const has = trial.at !== null;
  const points = lab.spectra[state.unit]
    .slice(0, has ? trial.at - 4 : undefined)
    .map((r, i) => [i + 5, r[rule === "fast" ? 0 : 1] / 10]);
  const lo = Math.min(-2, Math.floor(Math.min(...points.map((p) => p[1])) - 1)),
    hi = Math.max(
      2,
      Math.ceil(Math.max(...points.map((p) => p[1])) + 1),
      Math.ceil(-lo * 0.32),
    );
  const bar =
    select(
      "Test series",
      "unit",
      c.cases.map((v) => [v.cell, deviceLabel(v.cell)]),
      state.unit,
    ) +
    segment(
      "Choose a pilot rule",
      "rule",
      [
        ["fast", "Fastest pair"],
        ["separation", "Largest pilot gap"],
      ],
      rule,
    );
  const course = plot({
    name: "Guarded change from the first five impedance measurements",
    points,
    xtitle: "Visit after charge",
    lo,
    hi,
    threshold: 0,
    label: "Alarm boundary",
    mark: has ? trial.at : undefined,
    markText: "Visit " + trial.at,
    focus: has,
  });
  const fig = chart(
    hz(model.high_millihz) + " + " + hz(model.low_millihz),
    time(amount(model.exposure_us)) + " per visit",
    course,
    "The line shows the margin in units of the error allowance. Three consecutive positive readings trigger a capacity check.",
  );
  const metric = `<div><div class="side-title">${deviceLabel(state.unit)} · first decision</div><div class="big">${has ? "Visit " + trial.at : "No alert"}</div></div>`;
  let aside = metric;
  if (!state.reveal) {
    aside += `<p>${has ? "The impedance readings crossed the alarm boundary. The next three discharge capacities are still hidden." : "The rule never crossed its boundary three times in a row. Check the withheld capacity history before drawing a conclusion."}</p>`;
    aside += button(
      "reveal",
      has ? "Reveal three discharges" : "Check the capacity history",
      "primary",
    );
    aside += `<p class="tiny rule">Only the initial cell, CA1, was used to choose the pair. Test capacities were retrieved after the decisions were recorded.</p>`;
  } else {
    let limit = 0.8 * (trial.reference_uah - 20000) - 20000;
    aside += `<div><h2>${badge(["confirmed", "no-alert"].includes(trial.status), shortDecision(trial.status))}</h2>`;
    if (has) {
      aside +=
        `<p class="tiny">All three must be below ${mah(limit)} after allowing for error.</p>` +
        trial.next_uah
          .map((v, i) =>
            row("Discharge " + (trial.at + 1 + i), badge(v < limit, mah(v))),
          )
          .join("");
    } else
      aside +=
        "<p>The retained capacity history has no three consecutive low readings. An absent alarm cannot certify a new unit.</p>";
    aside += "</div>" + button("reveal", "Hide results", "link");
  }
  const head = heading(
    "Can two tones spot a weak cell?",
    "Choose a cell and follow its impedance until the first alert. Then open the separately recorded discharges to see whether the cell delivered 80% of its initial capacity.",
  );
  const footer = `Model price assumes three periods per tone. The archive contains complete sweeps. Visit numbers count retained observations from zero.${state.reveal && has ? " The reference is " + mah(trial.reference_uah) + " with a 20 mAh allowance on each capacity." : ""}`;
  const direction = `<div><div class="side-title">Pilot search · 33 frequencies</div><div class="big">528 <span>pairs tested</span></div></div>
   <p>The search tried two components and both directions per pair. All 187 cheaper pairs failed the pilot conditions.</p>
   <div>${row("Full sweep", time(amount(c.full_us)))}${row("Fastest feasible", time(amount(c.rules.fast.exposure_us)))}${row("Largest separation", time(amount(c.rules.separation.exposure_us)))}</div>
   ${button("switchPair", rule === "fast" ? "Try the largest gap" : "Try the fastest pair")}`;
  return (
    head +
    panel(bar, fig, aside, footer) +
    `<div class="separate">${panel("<h2>Which pair earns its price?</h2>", chart("Best clearance · µΩ", "CA1 calibration", priceCloud(), "Each point is one pair. Teal points cleared both guards within the pilot window. The vertical scale compresses large margins."), direction, "An unknown contact resistance can shift the real part. Lead inductance can shift quadrature. Two paired readings cancel these effects when contacts stay fixed during the visit.")}</div>` +
    section(
      "What transferred",
      "At room temperature the faster rule confirmed four of six first alerts on seven test cells. In the cold series it confirmed one of eight. The slower rule confirmed none across either group. A trigger is a reason to measure capacity.",
      `<div class="row">${button("tryCold", "Inspect a cold run")}${button("seeAgent", "Explore follow-up policies", "link")}</div>`,
    )
  );
}

function chooseBlock(unit, first) {
  const item = lab.cells.find((v) => v.unit === unit),
    confirmed = item.trials.filter((t) => t.readings);
  const trial = confirmed.find((x) => x.first === first) || confirmed[0];
  state.cell = unit;
  state.first = trial ? trial.first : null;
  state.at = trial
    ? (trial.readings[0].minimum ?? trial.readings[0].available)
    : 0;
}
function budgetDetails(b, limit) {
  const data = b.curve.map((y, i) => [i, y / 1000]);
  const values = data.map((p) => p[1]);
  const low = Math.min(...values, limit),
    high = Math.max(...values, limit),
    pad = Math.max(1, 0.12 * (high - low));
  const now = state.at,
    upper = b.curve[now],
    plan = b.readings[0],
    min = plan.minimum;
  const below = upper < 1000 * limit;
  let graph = plot({
    name: "Least possible optimistic charge bound by extra current-sample count",
    points: data,
    xtitle: "Extra current readings",
    lo: low - pad,
    hi: high + pad,
    threshold: limit,
    format: (v) => fmt(v),
    mark: now,
    markText: fmt(now) + " readings",
  });
  const fig = chart(
    "Optimistic bound · mAh",
    fmt(b.load) + " A · " + b.ambient + " °C",
    graph,
    "This curve assumes access to the best sample choices for this discharge. Missing readings are charged at the fixture ceiling.",
    slider(
      "purchase",
      "Number of extra current samples",
      b.curve.length - 1,
      now,
      fmt(now) + " of " + fmt(b.curve.length - 1),
    ),
  );
  const aside = `<div><div class="side-title">Discharge ${b.first} · charge upper bound</div><div class="big">${fmt(upper / 1000000, 6)} <span>Ah</span></div></div>
 <h2>${badge(below, below ? "Shortfall established" : "Inconclusive")}</h2>
 <p>${below ? "Even this optimistic bound is " + fmt((limit * 1000 - upper) / 1000, 3) + " mAh below the limit." : "This bound still reaches the limit. These readings cannot justify rejection."}</p>
 <div>${row("Study limit", fmt(limit / 1000, 3) + " Ah")}${row("Minimum extra readings", min === null ? "No solution" : fmt(min))}</div>
 <div class="row">${min !== null ? button("minimum", "Use minimum", "primary") : ""}${min !== null && min > 0 ? button("shorter", "One fewer") : ""}${button("allSamples", "Use all", "link")}</div>`;
  return [fig, aside];
}
function chargeLab() {
  const c = lab.cells.find((v) => v.unit === state.cell),
    available = c.trials.filter((x) => x.readings),
    b = available.find((v) => v.first === state.first);
  const info = report.cells.cases.find((v) => v.cell === state.cell);
  const header = heading(
    "How many readings prove a shortfall?",
    "These cells passed a study screen after charging, including 30 seconds under load. At the first guarded low voltage, even the most generous charge estimate can fall short.",
  );
  const bar =
    select(
      "Cell",
      "cell",
      lab.cells.map((v) => [v.unit, v.unit]),
      state.cell,
    ) +
    (b
      ? select(
          "First run",
          "block",
          available.map((v) => [v.first, "Discharge " + v.first]),
          state.first,
        )
      : "<b>No verified failure block</b>");
  let body = "";
  if (b) {
    const [fig, aside] = budgetDetails(b, c.threshold);
    const footer = `The selected first run reached ${fmt(b.readings[0].terminal / 1e6, 3)} V at ${fmt(b.readings[0].ms / 1000, 1)} s. The bound assumes an enforced current ceiling of 105% and linear interpolation between samples. Values are calculated bounds, not instrument precision. The slider changes this record only. Use a saved plan with the charge command on another CSV.`;
    body = panel(bar, fig, aside, footer);
    const rows = b.readings.map((v, i) => [
      v.sequence + (i ? " · repeat" : " · design"),
      fmt(v.pulse / 1000000, 3) + " V",
      mah(v.archive),
      mah(v.load_uah),
      fmt(v.planned.samples),
      badge(v.planned.reject, v.planned.reject ? "Reject" : "Hold"),
    ]);
    body += section(
      "Did the same test work twice more?",
      "Freeze the minimum sample list from the first discharge. Replay on the next two records at the same nominal load and ambient temperature after separate charges. The full-trace verdict was checked against a second current channel.",
      table(
        [
          "Discharge",
          "Early voltage",
          "Archive",
          "Load integral",
          "Extra readings",
          "Fixed list",
        ],
        rows,
      ) +
        `<div class="row">${button("getMask", b.readings[0].minimum === null ? "Save inconclusive result" : "Save minimum plan")}<span class="mini">${b.baseline ? "Earlier passing block from discharge " + b.baseline : "No earlier passing block at this operating point"}</span></div>`,
    );
    body += retro(b);
  } else
    body = `<section class="panel"><div class="bar">${bar}</div><div class="block"><h2>Hold the claim</h2><p>${info.alerts} candidate blocks out of ${info.blocks}. None met all the conditions for a repeated failure. No sample list is issued.</p></div></section>`;
  const n = report.cells.totals;
  return (
    header +
    body +
    section(
      "Does it transfer to new cells?",
      "On eight additional NASA cells, 10 of 14 initial alerts repeated after two recharges. All 10 were on two cold units and could also be caught by a timer under the assumed load bound. None cleared the stricter two-channel charge screen. These are application tests on a separate cohort.",
      table(
        [
          "New cell",
          "Maximum slots",
          "First alerts",
          "Repeated",
          "Timer also works",
        ],
        lab.extension.transfer.cells.map((s) => [
          s.cell,
          s.settings,
          s.flags,
          s.confirmed,
          s.timer_only,
        ]),
      ),
    ) +
    section(
      "Across the 21 test cells",
      `Of ${n.fail} initial failure signals, ${n.repeated_fail} repeated across all three discharges. The fixed sample lists retained 244 of those blocks. The early screen is a study proxy. The original capacity limits come from the laboratory series notes. Requiring direct 20 mA charge-end evidence on both channels leaves six blocks on four cells.`,
      table(
        ["Cell", "Alerts", "Repeated", "Earlier pass", "Later passing block"],
        report.cells.cases.map((v) => [
          button("pick" + v.cell, v.cell, "link", `data-cell="${v.cell}"`),
          v.alerts,
          v.confirmed,
          v.transition ? "Yes" : "—",
          v.later_same
            ? "Same conditions"
            : v.later_different
              ? "Changed conditions"
              : "—",
        ]),
        report.cells.cases.indexOf(info),
      ),
    )
  );
}

function windowChart(plan) {
  const w = window.innerWidth < 560 ? 432 : 744,
    h = 300,
    l = 100,
    r = w - 88;
  const denom = plan.stage === "twin" ? 40000 : 200000;
  const vals = plan.windows.map((x) => x.best / denom);
  const lo = Math.min(0, ...vals),
    hi = Math.max(12, ...vals),
    scale = (x) => l + ((x - lo) * (r - l)) / (hi - lo);
  const data = [320, 640, 1280, 2560, 5120, 10240, 20480];
  let s =
    text(scale(0), 16, "Boundary", faint, "middle", 13) +
    line(scale(0), 24, scale(0), 284, grid, 1.8);
  data.forEach((n, i) => {
    const y = 46 + 38 * i,
      v = vals[i];
    const c = v > 0 ? mint : gold;
    s += text(l - 16, y + 4, (n * 1000) / 20480 + " ms", faint, "end", 14);
    if (v === undefined) {
      s += text(r + 8, y + 4, "Unused", faint, "start", 13);
      return;
    }
    s += line(scale(0), y, scale(v), y, c, 9) + circle(scale(v), y, c, 5);
    s += text(r + 8, y + 5, (v > 0 ? "+" : "") + fmt(v, 1) + "%", c);
  });
  return surface(
    "Worst amplitude clearance over all placements of each exposure",
    s,
    w,
    h,
  );
}
function shaftLab() {
  const sub = segment(
    "Test stand",
    "rig",
    [
      ["stream", "First alert"],
      ["axes", "Second sensor"],
      ["motor", "Change speed"],
    ],
    state.rig,
  );
  const details = report.ims;
  if (state.rig === "stream") {
    const probe = details.watch.confirmation,
      t = lab.witness;
    const last = details.watch.comparison + 32;
    const points = lab.trend.filter((v) => v[0] <= last);
    const yMax = Math.max(1.75, ...points.map((r) => r[1])) * 1.1;
    const g = plot({
      points,
      name: "Vibration level up to and beyond the simple level alarm",
      xtitle: "Cincinnati set 2 · recording index",
      lo: 0.65,
      hi: yMax,
      threshold: 1.5,
      label: "Comparison alarm",
      mark: probe.index,
      markText: "Confirmed at " + probe.index,
      format: (x) => fmt(x, 2) + "×",
    });
    const info = `<div><div class="side-title">Ahead of the level alarm</div><div class="big">27 h 10 min</div></div><p>Repeated impacts pointed to the outer race of bearing 1. The lab reported the same location and surface.</p><div>${row("Impact frequency", fmt(probe.frequency_millihz / 1000, 3) + " Hz")}${row("Follow-up aperture", probe.exposure_ms + " ms")}${row("Passed follow-ups", "2 of 3")}</div>${button("axesShortcut", "Try the second sensor", "primary")}`;
    const proof = t.checks.map((r, i) => [
      r.index,
      ...r.counts,
      badge(i !== 1, i === 1 ? "Miss" : "Match"),
    ]);
    return (
      heading(
        "A quieter signal gave the first warning.",
        "The detector looked for repeating impacts. A simpler comparison waited for the vibration level to reach 1.5 times its starting value on two of three recordings.",
      ) +
      panel(
        sub,
        chart(
          "Bearing 1 · relative level",
          "879 unseen records",
          g,
          "The gold marker is the impact confirmation. The line is the separate vibration-level comparison, shown through record " +
            last +
            ".",
        ),
        info,
        "A replay on unused waveforms of a known history. The interval to the final timestamp was 73 h 50 min. Neither interval predicts remaining life on another machine.",
      ) +
      section(
        "Why 250 milliseconds?",
        "On the preceding three records, the 125 ms prefix failed. The next length passed. Each new capture needed four strong impact lines on bearing 1, at least two more than every other sensor.",
        table(["Recording", "Bearing 1", "2", "3", "4", "Result"], proof),
      ) +
      section(
        "Where the rule missed",
        "The same settings yielded no confirmed surface diagnosis in Cincinnati set 1. Set 3 had no decision inside the lab’s 4,448-record interval. The longer mirror produced a later call at position 4, outside the interval and unsupported by the next three checks. It receives no credit.",
      )
    );
  }
  if (state.rig === "axes") {
    const a = details.locations[state.position],
      proof = lab.axes[state.position],
      reserved = a.stage === "reserve";
    const duration = a.samples / 20.48;
    const controls = select(
      "Experiment",
      "position",
      [
        [1, "Bearing 3"],
        [0, "Bearing 4 · initial"],
        [2, "Bearing 4 · retry"],
      ],
      state.position,
    );
    const aside = `<div><div class="side-title">Shortest eligible exposure</div><div class="big">${duration} <span>ms</span></div></div>
     <h2>${badge(a.verified, a.verified ? "Both sensors agree" : "Sensor disagreement")}</h2>
     <p>${reserved ? "After the first miss the search required the target to tolerate an additional 20% loss in amplitude. Only one retry was allowed." : a.verified ? "Every shorter setting had at least one admissible placement that spoiled a required comparison." : "The original axis supported the candidate on three fresh measurements. The perpendicular axis failed on all three."}</p>
     <div>${row("Discovery ends", "Record " + fmt(a.at))}${row("First orientation", a.axes[0] + " / 3")}${row("Perpendicular", a.axes[1] + " / 3")}</div>${button("swapAxes", state.position === 0 ? "See the single retry" : "See the disagreement")}`;
    const scores = proof.trials.map((r) => [
      r.index,
      ...r.clearance.map((v) =>
        badge(v > 0, (v > 0 ? "+" : "") + fmt(v / 40000, 2) + "%"),
      ),
      r.agrees ? "Match" : "Miss",
    ]);
    return (
      heading(
        "Would another sensor agree?",
        "On Cincinnati set 1 the first method missed the reported surfaces. This follow-up asks only where to inspect. A second accelerometer, mounted at right angles, must agree on the next recordings.",
      ) +
      panel(
        sub + controls,
        chart(
          "Worst clearance",
          "All trigger offsets",
          windowChart(a),
          "For each exposure, keep the best pair of control positions. The bar measures the worst remaining clearance as a share of the baseline. Positive is sufficient.",
        ),
        aside,
        "Recorded comparison against positions 1 and 2. The calculation tests every integer offset separately per sensor on three design records. Longer settings after the first success were left unused.",
      ) +
      section(
        "Fresh captures at bearing " + a.position,
        "Both sensors must pass on the same two of three records. Each percentage is the smaller remaining margin after both the absolute and neighboring-sensor tests. A separate native reader recomputed these values.",
        table(
          ["Recording", "First orientation", "Perpendicular", "Joint"],
          scores,
        ),
      ) +
      section(
        "Location and surface are different claims",
        "The source report describes an inner-race defect at position 3 and a rolling-element defect at position 4. The amplitude test can corroborate a position only. The retry was designed after the first disagreement.",
      )
    );
  }
  const s = report.surfaces;
  const gridrows = s.cases.map((c) => [
    c.unit,
    c.mode,
    c.expected.join(" + ") || "None",
    c.proposed.join(" + ") || "—",
    ...["N09_M07_F10", "N15_M07_F04", "N15_M01_F10"].map(
      (k) => c.verified[k].join(" + ") || "—",
    ),
  ]);
  return (
    heading(
      "Does the impact rate follow the shaft?",
      "Paderborn’s bearings were measured at four operating points. Determine the number of impacts per turn at 1,500 rpm, then check that ratio first at 900 rpm.",
    ) +
    `<section class="panel"><div class="bar">${sub}</div><div class="block"><h2>3 of 5 pitted surfaces matched at lower speed</h2><p>The two misses belong to one bearing, KB23. Both surfaces reappeared under lower torque. Neither counts toward the primary test.</p>${table(["Bearing", "Condition", "Lab report", "Proposed", "900 rpm", "Lower force", "Lower torque"], gridrows, 3)}</div><div class="foot">A dash means no qualifying transfer. Supplementary checks can include unsupported surfaces. Both machined defects were detected. K001 was the reference and had no call.</div></section>` +
    section(
      "Interrupted signals stayed in the denominator",
      "Two supplementary captures had timestamp gaps above one millisecond. They contributed zero votes. Each condition still required three votes out of five plus a separate time-domain check.",
    ) +
    section(
      "Source and reuse",
      "Christian Lessmeier and colleagues, Chair of Design and Drive Technology, Paderborn University. KAt Bearing DataCenter, CC BY-NC 4.0. The experiment plans include source links. Use the data under the authors’ noncommercial terms.",
    )
  );
}

function gameLab() {
  const g = report.calendar,
    v = g.deadlines[state.deadline],
    h = report.agent.feedback;
  const curve = plot({
    name: "Failures confirmed by the deadline under two ordering strategies",
    points: g.deadlines.map((d) => [d.window, d.feedback]),
    other: g.deadlines.map((d) => [d.window, d.fixed.timely]),
    xtitle: "Deadline in retained visits",
    format: (x) => fmt(x),
    lo: 0,
    hi: 16,
    mark: v.window,
    markText: v.window + " visits",
    bars: true,
  });
  const fig = chart(
    "Timely confirmations",
    "14 histories with low capacity",
    curve,
    "Teal uses the last purchased result. Gold is the best shared calendar for each deadline, chosen with full hindsight.",
    slider(
      "limit",
      "Deadline for confirmation",
      g.deadlines.length - 1,
      state.deadline,
      v.window + " visits",
    ),
  );
  const hint = `<div><div class="side-title">With up to 22 follow-up orders</div><div class="big">${v.feedback} <span>feedback</span> · ${v.fixed.timely} <span>fixed</span></div></div>
 <p>The clock starts at the first low reading in a sustained block. Confirmation needs the next three discharges after an order.</p>
 <div>${row("Calendar orders", v.fixed.orders)}${row("Order after visit", v.fixed.visits.join(", "))}${row("Feedback tone time", fmt(amount(h.summary.exposure_us) / 1e6, 1) + " s")}</div>
 <p class="tiny">The calendar pays for no impedance readings. Total bench time is unknown.</p>`;
  const cases = h.cases.map((c, i) => [
    button("go" + i, deviceLabel(c.cell), "link", `data-unit="${c.cell}"`),
    c.first_low ?? "—",
    c.tests.map((t) => t.at).join(", ") || "—",
    shortDecision(c.outcome),
    c.delay ?? "—",
    c.delay === null ? "—" : c.delay <= v.window ? "In time" : "Later",
  ]);
  const d = report.drive;
  const rates = ["operator", "media", "both", "prior"].map((key, i) => {
    const a = d.alert.counts[key],
      b = d.control.counts[key];
    return [
      [
        "Operator-recorded failure",
        "New media counter",
        "Both by failure day",
        "Counter strictly earlier",
      ][i],
      a.yes,
      b.yes,
      a.unknown + b.unknown,
      d.differences[key].map(sign).join(" to "),
    ];
  });
  return (
    heading(
      "When should the agent ask again?",
      "An impedance alarm can arrive early. Give the agent up to three follow-up orders per series and let the results change its next decision.",
    ) +
    panel(
      button("exportGame", "Save benchmark results", "link") +
        "<span class='mini'>15 histories · 4,339 visits after calibration</span>",
      fig,
      hint,
      "On these known records the feedback policy confirmed 12 failures overall. The best common calendar confirmed 13. A deadline changes the ranking. This comparison was designed after seeing the data.",
    ) +
    section(
      "Every order, including the misses",
      "The initial fast rule confirmed five series on its first order. The feedback policy used 22 orders. Its ten unconfirmed orders count against that total. Each case below opens the original first alarm.",
      table(
        [
          "History",
          "First low",
          "Order visits",
          "Final result",
          "Delay",
          "Deadline",
        ],
        cases,
      ),
    ) +
    section(
      "A separate field check on 65,133 working drives",
      "In Backblaze’s May 2016 records, 195 drives passed a simple screen but had pending sectors. Each was matched to an unflagged drive of the same model and capacity with a similar service age. The following month stayed hidden until the selections were fixed.",
      table(
        ["June event", "Flagged", "Controls", "Unresolved", "Possible excess"],
        rates,
      ) +
        `<p class="separate">The 47 unresolved operator outcomes could reverse the comparison. Backblaze can use these counters to guide replacement. None of these records count as independently inspected defects.</p>`,
    )
  );
}

function localLab() {
  return (
    heading(
      "Check your own two-tone readings.",
      "Use the fast rule on a matched, post-charge impedance export. Keep the fixture and operating conditions fixed. This screen was unreliable on cold runs. It cannot authorize use of a cell.",
    ) +
    `<div class="columns">
 <section class="panel local">
    <h2>1. Read two frequencies</h2>
    <p>One unit, two lines per visit. Use 10,000 and 31.6 Hz, and the <strong>negative</strong> imaginary impedance in ohms. Number visits from zero. The first five form the baseline.</p>
    <div class="row"><input id="signalFile" type="file" accept=".csv,text/csv" aria-label="Select an impedance CSV"></div>
    <label class="mini" for="signal">Impedance CSV</label>
    <textarea id="signal" spellcheck="false" autocomplete="off" placeholder="unit,visit,hz,neg_imag_ohm"></textarea>
    <div class="row">${button("analyze", "Find first alert", "primary")}${button("try", "Use synthetic example", "link")}</div>
    <div id="prediction" role="status"></div>
    <div class="row">${button("getSettings", "Save test settings")}${button("getInput", "Save example CSV", "link")}</div>
 </section>
 <section class="panel local">
   <h2>2. Check later discharges</h2>
   <p>Supply exactly five baseline results and the next three measured capacities after the alert. Give every discharge a different identifier.</p>
   <div class="row"><input id="assayFile" type="file" accept=".csv,text/csv" aria-label="Select a capacity CSV"></div>
   <label class="mini" for="assay">Capacity CSV</label>
   <textarea id="assay" spellcheck="false" autocomplete="off" placeholder="unit,visit,discharge_id,capacity_mah"></textarea>
   <div class="row">${button("confirm", "Check discharges", "primary")}${button("getAssay", "Save example results", "link")}</div>
   <div id="grade" role="status"></div>
   <p class="tiny rule">Files stay in this tab. No uploads, instrument commands or saved browser state. The example is synthetic. Use the command line to keep a permanent record.</p>
 </section></div>` +
    section(
      "Save a regression",
      "Run the following commands from a checkout using your two CSV files. If a shortfall is established, the second record includes the fixed acceptance rule for later runs on that same unit.",
      `<pre>python3 -m tools.fieldcheck predict signal.csv build/my-cell
python3 -m tools.fieldcheck confirm assay.csv build/my-cell
python3 -m tools.fieldcheck history build/my-cell</pre><p>Use plain CSV with the exact headers shown, one unit code and no quoted fields in this viewer. Keep the visit identifier in the capacity table aligned with the impedance table. The viewer checks consistency and cannot authenticate the files or calibrate an instrument.</p>`,
    )
  );
}

function check(test, message) {
  if (!test) throw new Error(message);
}
function scale(value, digits, exact = false) {
  check(value.length > 0 && value.length <= 38, "Invalid number");
  const parts =
    /^([+-]?)([0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE]([+-]?[0-9]{1,2}))?$/.exec(
      value,
    );
  check(
    parts &&
      Number.isFinite(Number(value)) &&
      Math.abs(Number(value)) <= 100000,
    "Expected a finite decimal",
  );
  const bits = parts[2].split("."),
    power = Number(parts[3] || 0) + digits - (bits[1] || "").length;
  let k = BigInt(bits.join(""));
  if (power >= 0) k *= 10n ** BigInt(power);
  else {
    const d = 10n ** BigInt(-power),
      r = k % d;
    check(!exact || r === 0n, "Different frequency");
    k = k / d;
    if (2n * r > d || (2n * r === d && k % 2n === 1n)) k++;
  }
  return parts[1] === "-" ? -k : k;
}
function parse(text, header) {
  check(
    text.length > 0 && text.length <= 8 * 1024 * 1024 && text.indexOf("\0") < 0,
    "Select a small, plain CSV",
  );
  const lines = text.replace(/^\uFEFF/, "").split(/\r\n|\n|\r/);
  if (lines[lines.length - 1] === "") lines.pop();
  check(lines.shift() === header, "Expected " + header);
  check(lines.length > 0 && lines.length <= 50000, "Wrong row count");
  let unit = "";
  const rows = lines.map((line) => {
    const r = line.split(",");
    check(
      r.length === 4 &&
        /^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$/.test(r[0]) &&
        /^(0|[1-9][0-9]{0,7})$/.test(r[1]),
      "Check the unit code, visit number and four fields",
    );
    if (!unit) unit = r[0];
    check(unit === r[0], "Use one unit at a time");
    return [Number(r[1]), r[2], r[3]];
  });
  return { unit, rows };
}
function predictCsv(text) {
  const { unit, rows } = parse(text, "unit,visit,hz,neg_imag_ohm"),
    byVisit = new Map();
  const config = lab.tests.impedance,
    [hi, lo] = config.frequencies_millihz;
  for (const [j, f, q] of rows) {
    const h = Number(scale(f, 3, true)),
      z = scale(q, 9);
    check(h === hi || h === lo, "Expected 10,000 and 31.6 Hz");
    check(z >= -1000000000n && z <= 1000000000n, "Use ohms, within ±1 Ω");
    if (!byVisit.has(j)) byVisit.set(j, new Map());
    const item = byVisit.get(j);
    check(!item.has(h), "Repeated tone at one visit");
    item.set(h, z);
  }
  check(byVisit.size >= 8, "At least eight complete visits are needed");
  const curve = [];
  for (let i = 0; i < byVisit.size; i++) {
    const m = byVisit.get(i);
    check(
      m && m.size === 2,
      "Every visit needs both frequencies, starting at zero",
    );
    curve.push(m.get(lo) * BigInt(hi) - m.get(hi) * BigInt(lo));
  }
  const base = curve
    .slice(0, 5)
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0))[2];
  const t = base + BigInt(config.rule.threshold) + BigInt(config.rule.guard);
  let count = 0;
  for (let i = 5; i < curve.length; i++) {
    count = curve[i] > t ? count + 1 : 0;
    if (count === 3)
      return { unit, at: i, visits: [0, 1, 2, 3, 4, i + 1, i + 2, i + 3] };
  }
  return { unit, at: null, visits: [] };
}
function judgeCsv(p, text) {
  check(p.at !== null, "No discharge request was issued");
  const { unit, rows } = parse(text, "unit,visit,discharge_id,capacity_mah");
  check(
    p.unit === unit && rows.length === 8,
    "Supply exactly eight results for the same unit",
  );
  const ids = new Set(),
    data = new Map();
  for (const [j, name, c] of rows) {
    check(
      /^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$/.test(name) &&
        !ids.has(name) &&
        !data.has(j) &&
        p.visits.includes(j),
      "Use the requested visits with distinct discharge IDs",
    );
    const x = Number(scale(c, 3));
    check(x > 0 && x <= 10000000, "Expected a positive capacity in mAh");
    ids.add(name);
    data.set(j, x);
  }
  const values = p.visits.map((j) => data.get(j)),
    ref = values.slice(0, 5).sort((a, b) => a - b)[2],
    after = values.slice(5);
  check(ref > 20000, "Starting capacity too small");
  const status = after.every((v) => 5 * (v + 20000) < 4 * (ref - 20000))
    ? "shortfall"
    : after.every((v) => 5 * (v - 20000) >= 4 * (ref + 20000))
      ? "above"
      : "hold";
  return { status, ref, after };
}
function notice(id, s, bad = false) {
  const e = byId(id);
  e.textContent = s;
  e.className = s ? "notice" + (bad ? " bad" : "") : "";
}
function evaluateLocal(include) {
  notice("grade", "");
  notice("prediction", "");
  let p;
  try {
    p = predictCsv(byId("signal").value);
    notice(
      "prediction",
      p.at === null
        ? "No alert. A quiet signal cannot certify capacity."
        : "First alert at visit " +
            p.at +
            ". Supply discharges " +
            p.visits.join(", ") +
            ".",
    );
  } catch (error) {
    notice("prediction", error.message, true);
    return;
  }
  if (include) {
    try {
      const grade = judgeCsv(p, byId("assay").value);
      const what = {
        above: "All three are above the guarded threshold.",
        shortfall: "All three show a shortfall.",
        hold: "Hold. The measurements overlap the limit or disagree.",
      };
      notice(
        "grade",
        what[grade.status] +
          " Baseline " +
          mah(grade.ref) +
          ". Results " +
          grade.after.map((v) => mah(v)).join(", ") +
          ".",
        grade.status !== "above",
      );
    } catch (error) {
      notice("grade", error.message, true);
    }
  }
}

function download(name, raw) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([raw], {
      type: name.endsWith("csv")
        ? "text/csv;charset=utf-8"
        : name.endsWith("cpp")
          ? "text/plain;charset=utf-8"
          : "application/json",
    }),
  );
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  byId("message").textContent = "Prepared " + name;
}
function jsonFile(name, obj) {
  download(name, JSON.stringify(obj, null, 2) + "\n");
}
function saveMask() {
  const c = lab.cells.find((v) => v.unit === state.cell),
    trial = c.trials.find((t) => t.first === state.first),
    receipt = trial.readings[0];
  jsonFile(c.unit + "-" + trial.first + ".json", {
    format: "nullbench-discharge-plan/1",
    armed: false,
    study: lab.receipt,
    source: c.unit,
    run: trial.first,
    settings: {
      limit_mah: c.threshold,
      nominal_a: trial.load,
      endpoint_uv: 2700000,
      voltage_uv: 5000,
      current_ua: 20000,
      clock_ppm: 500,
    },
    required_mah: c.threshold,
    nominal_a: trial.load,
    ambient_c: trial.ambient,
    assumptions: lab.tests.voltage,
    earliest_event_ms: receipt.ms,
    minimum: receipt.minimum,
    one_fewer_uah: receipt.shorter,
    minimum_proved: receipt.minimum !== null,
    indices: trial.mask,
    rechecks: trial.readings.slice(1).map((t) => t.planned),
  });
}

function render() {
  const focus = document.activeElement?.id;
  for (const id of [
    "link",
    "gate",
    "two",
    "charge",
    "shaft",
    "game",
    "local",
  ]) {
    const tab = byId(id);
    if (id === state.page) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  work.innerHTML = {
    link: linkLab,
    gate: gateLab,
    two: spectralLab,
    charge: chargeLab,
    shaft: shaftLab,
    game: gameLab,
    local: localLab,
  }[state.page]();
  if (focus && byId(focus)) byId(focus).focus({ preventScroll: true });
}
function go(page) {
  if (state.page === "local" && page === "local") return;
  state.page = page;
  render();
  work.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}
function cellCurrent() {
  return lab.cells
    .find((x) => x.unit === state.cell)
    .trials.find((v) => v.first === state.first);
}
function moveRange(id, v) {
  const slider = byId(id);
  const board = slider.closest("figure");
  if (id === "purchase") state.at = v;
  else state.deadline = v;
  // Keep the original range node while dragging. Replacing it loses pointer capture.
  const temp = document.createElement("div");
  temp.innerHTML = id === "purchase" ? chargeLab() : gameLab();
  const next = temp.querySelector("figure");
  board.querySelector("svg").replaceWith(next.querySelector("svg"));
  board.querySelector("output").textContent =
    next.querySelector("output").textContent;
  slider.setAttribute(
    "aria-valuetext",
    next.querySelector("output").textContent,
  );
  work.querySelector("aside").innerHTML = temp.querySelector("aside").innerHTML;
  if (id === "limit")
    work.querySelector(".scroll").innerHTML =
      temp.querySelector(".scroll").innerHTML;
}
const action = {
  buyByte() {
    state.extraByte = !state.extraByte;
    byId("message").textContent = state.extraByte
      ? "97 bytes. All explanations exceed five samples."
      : "96 bytes. Motion is unresolved.";
  },
  useDecoder() {
    state.decoder = "integer";
    state.guard = 1;
  },
  reveal() {
    state.reveal = !state.reveal;
  },
  switchPair() {
    state.rule = state.rule === "fast" ? "separation" : "fast";
    state.reveal = false;
    window.scrollTo(0, 0);
  },
  tryCold() {
    state.unit = "N10_CB1";
    state.rule = "fast";
    state.reveal = false;
    window.scrollTo(0, 0);
  },
  minimum() {
    state.at = cellCurrent().readings[0].minimum;
  },
  shorter() {
    state.at = cellCurrent().readings[0].minimum - 1;
  },
  allSamples() {
    state.at = cellCurrent().readings[0].available;
  },
  axesShortcut() {
    state.rig = "axes";
    state.position = 1;
  },
  swapAxes() {
    state.position = state.position === 0 ? 2 : 0;
  },
};
const immediate = {
  saveGate() {
    jsonFile("gate-plan.json", lab.gates.first.plan);
  },
  saveGateStudy() {
    jsonFile("gate-evidence.json", lab.gates);
  },
  downloadCpp() {
    download("field_decoder.cpp", lab.decoder);
  },
  saveRegression() {
    jsonFile("acceptance.json", lab.link.review.regression);
  },
  seeAnalog() {
    jsonFile("analog-results.json", {
      format: "nullbench-analog-study/1",
      converter: lab.extension.converter,
      repeat: lab.analog,
    });
  },
  saveRetro: coupledMask,
  seeAgent() {
    go("game");
  },
  getMask: saveMask,
  getSettings() {
    jsonFile("two-tone.json", lab.tests.impedance);
  },
  getInput() {
    download("signal.csv", lab.fixture["signal.csv"]);
  },
  getAssay() {
    download("assay.csv", lab.fixture["assay.csv"]);
  },
  exportGame() {
    jsonFile("agent-results.json", {
      format: "nullbench-agent-results/1",
      receipt: lab.receipt,
      agents: report.agent,
      calendar: report.calendar,
    });
  },
  analyze() {
    evaluateLocal(false);
  },
  confirm() {
    evaluateLocal(true);
  },
  try() {
    byId("signal").value = lab.fixture["signal.csv"];
    byId("assay").value = lab.fixture["assay.csv"];
    evaluateLocal(false);
  },
};
byId("navigation").addEventListener("click", (e) => {
  const item = e.target.closest("button");
  if (item) go(item.dataset.view);
});
work.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.unit) {
    state.unit = b.dataset.unit;
    state.rule = "fast";
    state.reveal = true;
    go("two");
    return;
  }
  if (b.dataset.cell) {
    chooseBlock(b.dataset.cell);
    render();
    window.scrollTo(0, 0);
    return;
  }
  if (b.dataset.field) {
    state[b.dataset.field] = b.dataset.value;
    if (b.dataset.field === "pattern") state.drop = "auto";
    state.reveal = false;
    render();
    return;
  }
  if (immediate[b.id]) immediate[b.id]();
  else if (action[b.id]) {
    action[b.id]();
    render();
  }
});
work.addEventListener("input", (e) => {
  const k = e.target.id;
  if (k === "purchase" || k === "limit") moveRange(k, Number(e.target.value));
  if (k === "signal" || k === "assay") {
    notice("grade", "");
    if (k === "signal") notice("prediction", "");
  }
});
work.addEventListener("change", async (e) => {
  const k = e.target.id,
    v = e.target.value;
  if (k === "unit") {
    state.unit = v;
    state.reveal = false;
  } else if (k === "guard") state.guard = Number(v);
  else if (k === "erase") state.erase = v;
  else if (k === "drop") state.drop = v;
  else if (k === "envelope") state.envelope = Number(v);
  else if (k === "mask") state.mask = v;
  else if (k === "cell") chooseBlock(v);
  else if (k === "block") chooseBlock(state.cell, Number(v));
  else if (k === "position") state.position = Number(v);
  else if (k === "signalFile" || k === "assayFile") {
    const file = e.target.files[0];
    if (!file) return;
    const dest = k === "signalFile" ? "signal" : "assay",
      target = byId(dest),
      note = dest === "signal" ? "prediction" : "grade";
    target.value = "";
    notice("grade", "");
    notice(note, "");
    try {
      check(file.size <= 8 * 1024 * 1024, "Choose a CSV under 8 MiB");
      const text = await file.text();
      if (byId(dest) === target && e.target.files[0] === file)
        target.value = text;
    } catch (error) {
      if (byId(dest) === target) notice(note, error.message, true);
    }
    return;
  } else return;
  render();
});
byId("details").addEventListener("click", () =>
  jsonFile("replication.json", lab.extension),
);
byId("plans").addEventListener("click", () =>
  jsonFile("experiments.json", lab.tests),
);
byId("evidence").addEventListener("click", () =>
  download("field-report.json", lab.report_text),
);
let compact = window.innerWidth < 560;
window.addEventListener("resize", () => {
  const now = window.innerWidth < 560;
  if (now !== compact && state.page !== "local") render();
  compact = now;
});
render();
