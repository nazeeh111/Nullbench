"use strict";
(() => {
  const el = (id) => document.getElementById(id);
  const lab = JSON.parse(el("payload").textContent);
  const local = !!lab.labs.local;
  const put = (id, value) => {
    el(id).textContent = value;
  };
  const html = (id, value) => {
    el(id).innerHTML = value;
  };
  const show = (id, visible) => {
    el(id).hidden = !visible;
  };
  const active = (id, v) => el(id).setAttribute("aria-pressed", String(!!v));
  const click = (id, fn) => el(id).addEventListener("click", fn);
  const safe = (s) =>
    String(s)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  const n = (x) => Number(x).toLocaleString("en-US");
  const ms = (x) => (x / 1000).toFixed(3) + " ms";
  const pct = (v, d = 2) => (100 * v).toFixed(d) + "%";
  const useful = (x) => x === "proved" || x === "pass";
  const save = (name, record) => {
    if (!record) return;
    const anchor = document.createElement("a");
    anchor.download = name + ".json";
    anchor.href = URL.createObjectURL(
      new Blob([JSON.stringify(record, null, 2) + "\n"], { type: "application/json" }),
    );
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
  };
  const row = (items) => "<tr>" + items.map((item) => "<td>" + safe(item) + "</td>").join("") + "</tr>";
  const table = (columns, rows) =>
    "<table><thead><tr>" +
    columns.map((c) => "<th>" + safe(c) + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows.map(row).join("") +
    "</tbody></table>";
  const ink = "#1c2625",
    grey = "#65706e",
    teal = "#006e63",
    fail = "#a53221",
    rule = "#dde3e1";
  const text = (x, y, v, anchor = "start", color = grey, extra = "") =>
    '<text x="' +
    x +
    '" y="' +
    y +
    '" fill="' +
    color +
    '" text-anchor="' +
    anchor +
    '" ' +
    extra +
    ">" +
    safe(v) +
    "</text>";
  const line = (a, b, c, d, color = rule, w = 1, extra = "") =>
    '<path d="M' +
    a +
    " " +
    b +
    "L" +
    c +
    " " +
    d +
    '" fill="none" stroke="' +
    color +
    '" stroke-width="' +
    w +
    '" ' +
    extra +
    "/>";
  const rect = (x, y, w, h, color, r = 1) =>
    '<rect x="' +
    x +
    '" y="' +
    y +
    '" width="' +
    Math.max(0, w) +
    '" height="' +
    h +
    '" fill="' +
    color +
    '" rx="' +
    r +
    '"/>';
  const dot = (x, y, c, r = 4) =>
    '<circle cx="' +
    x +
    '" cy="' +
    y +
    '" r="' +
    r +
    '" fill="' +
    c +
    '" stroke="white" stroke-width="1.5"/>';
  const svg = (w, h, label, body) =>
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' +
    w +
    " " +
    h +
    '" width="' +
    w +
    '" height="' +
    h +
    '" role="img" aria-label="' +
    safe(label) +
    '" style="font:12px monospace">' +
    body +
    "</svg>";
  const width = (id) => Math.max(260, Math.floor(el(id).getBoundingClientRect().width || 720));
  const xmap = (a, b, left, right) => (x) => left + ((right - left) * (x - a)) / (b - a || 1);
  const poly = (p, c, weight) =>
    '<polyline points="' +
    p.map((t) => t.map((v) => v.toFixed(2)).join(",")).join(" ") +
    '" fill="none" stroke="' +
    c +
    '" stroke-linejoin="round" stroke-width="' +
    weight +
    '"/>';
  const mix = (a, b, k) => a + (b - a) * k;
  function plot(
    id,
    { low, high, minimum, max = 1, min = 0.6, ticks, format, curves, cursors, band, label },
  ) {
    const w = width(id),
      small = w < 450,
      h = small ? 232 : 259;
    const l = small ? 39 : 49,
      r = w - (small ? 13 : 23),
      top = 31,
      base = h - 28;
    const x = xmap(low, high, l, r),
      y = xmap(min, max, base, top);
    let s = "";
    if (band) s += rect(x(band[0]), top, x(band[1]) - x(band[0]), base - top, "#ddf1eb");
    for (let j = 0; j <= 4; j++) {
      const v = mix(min, max, j / 4);
      s += line(l, y(v), r, y(v)) + text(l - 7, y(v) + 4, pct(v, 0), "end");
    }
    let last = -Infinity;
    for (const t of ticks) {
      if (x(t) - last < (small ? 44 : 62)) continue;
      last = x(t);
      s += text(x(t), base + 20, format(t), x(t) < l + 20 ? "start" : x(t) > r - 20 ? "end" : "middle");
    }
    s += line(l, y(minimum), r, y(minimum), fail, 1.25, 'stroke-dasharray="5 5"');
    for (const curve of curves) {
      const points = Array.from({ length: 501 }, (_, i) => {
        const a = mix(low, high, i / 500);
        return [x(a), y(curve.at(a))];
      });
      s += poly(points, curve.color, curve.color === teal ? 2.6 : 1.8);
    }
    const aligned = cursors.map((v) => Math.max(l + 25, Math.min(r - 25, x(v.at))));
    if (aligned.length === 2 && aligned[1] - aligned[0] < 70) {
      const mid = (aligned[0] + aligned[1]) / 2;
      aligned[0] = mid - 34;
      aligned[1] = mid + 34;
    }
    cursors.forEach((v, i) => {
      const here = x(v.at);
      s += line(here, top - 6, here, base, ink, 1, 'stroke-dasharray="2 4"');
      s += text(aligned[i], 15, v.label, "middle", ink);
      s += dot(here, y(v.gain), v.color || teal, 5);
      if (v.control != null) s += dot(here, y(v.control), grey, 3.5);
    });
    html(id, svg(w, h, label, s));
  }
  let tab = "",
    multiple = false,
    leaking = false,
    chosen = local ? "local" : "resonance",
    mode = 0;
  const win = (local ? lab.labs.local : lab.labs.divider).window;
  const canLoad = win.intervals.length > 0;
  const names = {
    divider: "Resistive divider",
    resonance: "Hidden resonance",
    double: "Two resonances",
    unstable: "Fixture drift",
    local: lab.labs.local?.unit,
  };
  function go(where, back = true) {
    tab = where;
    for (const k of ["IQ", "Drift", "Load", "RF", "Bench"]) {
      show((k === "RF" ? "rf" : k.toLowerCase()) + "View", k === where);
      active("tab" + k, k === where);
    }
    if (back) window.scrollTo(0, 0);
    render();
  }
  function render() {
    if (tab === "IQ") balance();
    else if (tab === "Drift") drift();
    else if (tab === "Load") load();
    else if (tab === "RF") rf();
    else record();
  }
  function bench(key) {
    chosen = key;
    el("cases").value = chosen;
    go("Bench");
  }
  const measurement = (s, f, r, factor) => {
    const w = (2 * Math.PI * f) / factor,
      g = 1 / s.R,
      t = w * s.C - 1 / (w * s.L),
      den = g * g + t * t;
    const re = s.Zc + g / den,
      im = -t / den;
    return r / Math.hypot(r + re, im);
  };
  function drift() {
    const model = lab.sensor,
      delta = Number(el("delta").value) / 10000,
      factor = 1 + delta;
    const index = multiple ? "drift" : "direct";
    const schedule = model[index],
      tests = schedule.tests;
    const limit = model.spec.minimum_ppm / 1e6,
      error = model.spec.ppm / 1e6;
    const z = tests.map((t) => {
      const r = t.ohm * (1 + error),
        rc = t.ohm * (1 - error);
      const gain = Math.max(...[-0.05, 0.05].map((x) => measurement(model, t.hz + x, r, factor)));
      return {
        ...t,
        gain,
        ref: rc / (rc + model.Zc),
        guard: model.spec.recipes.find((v) => v.id === t.recipe).guard_ppm / 1e6,
      };
    });
    const weakest = z.reduce((a, b) => (a.gain < b.gain ? a : b));
    const passed = z.every((v) => v.ref > limit + 2 * v.guard);
    const rejects = z.some((v) => v.gain < limit - 2 * v.guard) && passed;
    const protectedHere = z.some((t) => t.left <= factor && t.right >= factor);
    put(
      "deltaRead",
      (delta > 0 ? "+" : "") + pct(delta) + "  ·  " + n(Math.round(model.peak * factor)) + " Hz",
    );
    put(
      "moveDrift",
      delta === 0.04 ? (multiple ? "Compare one setting" : "Cover the shift") : "Shift resonance +4%",
    );
    active("single", !multiple);
    active("multiple", multiple);
    put("minimum", pct(weakest.gain));
    put("time", ms(schedule.cost_us));
    put("status", protectedHere ? "Proved rejection" : rejects ? "Example rejects" : "Can escape");
    el("status").className = protectedHere ? "success" : rejects ? "neutral" : "caution";
    put(
      "explain",
      protectedHere
        ? "At least one setting rejects every model in the stated range. The control clears the guard."
        : rejects
          ? "This circuit still fails at the selected setting. The model no longer guarantees it."
          : weakest.gain >= limit
            ? "The shifted circuit passes this load check. It still fails closer to resonance."
            : "The reading is below 86%, but its margin is too small for guaranteed rejection.",
    );
    html(
      "measures",
      z.map((v) => row([n(v.hz) + " Hz", n(v.ohm) + " Ω", pct(v.ref, 1), pct(v.gain, 1)])).join(""),
    );
    const spotlight = z[0];
    const selected = multiple ? weakest : spotlight;
    const activeR = selected.ohm * (1 + error);
    const others = z.filter((t) => t !== selected);
    const curves = [
      { at: () => selected.ref, color: grey },
      ...others.map((t) => ({
        at: (f) => measurement(model, f, t.ohm * (1 + error), factor),
        color: "#91b8b0",
      })),
      { at: (f) => measurement(model, f, activeR, factor), color: teal },
    ];
    plot("response", {
      low: 12150,
      high: 16150,
      ticks: [12500, 13000, 13500, 14000, 14500, 15000, 15500, 16000],
      format: (h) => (h / 1000).toFixed(1) + "k",
      curves,
      minimum: limit,
      cursors: z.map((v) => ({
        at: v.hz,
        label: n(v.hz),
        gain: v.gain,
        color: v === selected ? teal : "#598e85",
      })),
      label: "Simulated voltage retention versus hertz. Lowest tested retention " + pct(weakest.gain),
    });
    drawBands(z, delta);
    const sweep = model.sweep[index];
    put(
      "sweep",
      n(sweep.protected) +
        " of " +
        n(sweep.tested) +
        " simulated shifts clear the guard. " +
        (multiple
          ? "Each line covers shifts where that setting alone guarantees rejection. The darker curve above is the stronger rejection at this shift."
          : "One setting covers only part of the allowed shift. Drag the slider or compare the pair.") +
        " Readings include adverse resistor and source errors.",
    );
    put(
      "pilots",
      "All four frequencies still meet the 86% requirement under the heaviest load. The old suite also passed both units at open circuit and two light loads.",
    );
    html(
      "oldTones",
      row(model.spec.hz.map((h) => n(h) + " Hz")) + row(model.spec.hz.map((h) => pct(model.measured[h]))),
    );
    put(
      "qualify",
      "The forecast assumes one parallel RLC section in series with a passive output. It protects " +
        n(model.certified) +
        " of " +
        n(model.total) +
        " untested combinations before drift. The pair costs " +
        ms(model.drift.cost_us) +
        " and covers a continuous ±4% range. A second search checked " +
        n(lab.cover.enumerated) +
        " candidate intervals.",
    );
  }
  function drawBands(z, delta) {
    const w = width("coverage"),
      small = w < 490,
      l = small ? 77 : 100,
      r = w - 18;
    const x = xmap(-0.04, 0.04, l, r),
      bottom = 32 * z.length + 11;
    let s = "";
    for (const k of [-4, -2, 0, 2, 4]) {
      s +=
        line(x(k / 100), 3, x(k / 100), bottom) +
        text(x(k / 100), bottom + 17, (k > 0 ? "+" : "") + k + "%", "middle");
    }
    z.forEach((v, i) => {
      const y = i * 32 + 19;
      const lo = x(Math.max(-0.04, v.left - 1)),
        hi = x(Math.min(0.04, v.right - 1));
      s +=
        text(0, y + 4, n(v.hz) + " Hz", "start", ink) +
        rect(l, y - 5, r - l, 10, "#ebefed", 2) +
        rect(lo, y - 5, hi - lo, 10, teal, 2);
    });
    s += line(x(delta), 1, x(delta), bottom, ink, 1.5) + dot(x(delta), 4, ink, 4);
    html("coverage", svg(w, bottom + 23, "Coverage across common resonance shift", s));
  }
  function load() {
    if (!canLoad) return;
    const entry = win.intervals[mode],
      spec = win.spec,
      d = win.diagnostics.filter((v) => v.hz === entry.hz);
    const nominal = Number(el("resistance").value);
    const band = entry.band;
    const T = (r, role) => {
      const [a, b] = d.find((v) => v.role === role).z_ohm;
      return r / Math.hypot(r + a, b);
    };
    const lo = spec.low_ohm,
      hi = spec.high_ohm;
    const v = Math.min(T(lo, "dut"), T(lo, "control"), spec.minimum_ppm / 1e6);
    let minimum = Math.max(0, Math.floor((v - 0.04) * 5) / 5);
    const high = hi === lo ? hi + 1 : hi;
    plot("loadPlot", {
      low: lo,
      high,
      ticks: Array.from({ length: 5 }, (_, i) => Math.round(mix(lo, hi, i / 4))),
      format: (r) => n(r),
      min: minimum,
      minimum: spec.minimum_ppm / 1e6,
      band,
      curves: [
        { at: (r) => T(r, "control"), color: grey },
        { at: (r) => T(r, "dut"), color: teal },
      ],
      cursors: [
        {
          at: nominal,
          label: n(nominal) + " Ω",
          gain: T(nominal, "dut"),
          control: T(nominal, "control"),
        },
      ],
      label: "Estimated paired response across loads in ohms",
    });
    put(
      "windowIntro",
      "A heavier load reveals more loss. Too much load can reject the control. The shaded band includes measurement uncertainty and ±" +
        pct(spec.ppm / 1e6) +
        " resistor tolerance.",
    );
    put("rval", n(nominal) + " Ω");
    put("rlo", n(lo) + " Ω");
    put("rhi", n(hi) + " Ω");
    put("rband", band ? n(band[0]) + " – " + n(band[1]) + " Ω" : "No proved interval");
    const role = band && nominal < band[0] ? "control" : "dut",
      inside = band && nominal >= band[0] && nominal <= band[1];
    const w = entry.proof[role];
    const blocked = !!(!inside && band && w);
    put(
      "rjudgment",
      inside
        ? "Guaranteed separation"
        : blocked
          ? role === "control"
            ? "Control margin can be lost"
            : "Rejection margin can be lost"
          : "No guarantee here",
    );
    el("rjudgment").className = "judge " + (inside ? "success" : blocked ? "caution" : "neutral");
    el("edge").disabled = !band;
    el("miss").disabled = !band || band[1] === hi;
    el("best").disabled = !win.action;
    if (inside) {
      put(
        "witness",
        "The suspect falls below the limit and the control stays above it even with both error margins. Center estimates are " +
          pct(T(nominal, "dut")) +
          " and " +
          pct(T(nominal, "control")) +
          ".",
      );
      put(
        "reconcile",
        band[1] === hi
          ? "The upper end reaches the supplied domain limit."
          : entry.proof.dut
            ? "Move one ohm beyond the right edge to inspect a circuit that fits all four measurements."
            : "This interval is sufficient. The next ohm has no complete counterexample.",
      );
    } else if (blocked) {
      const a = w.z_ohm;
      put(
        "witness",
        "At " +
          n(w.ohm) +
          " Ω, an admissible " +
          (role === "dut" ? "suspect" : "control") +
          " with impedance " +
          a[0].toFixed(3) +
          (a[1] < 0 ? " − j" : " + j") +
          Math.abs(a[1]).toFixed(3) +
          " Ω retains " +
          pct(w.retention, 3) +
          ". The required bound is strictly " +
          (role === "dut" ? "below " : "above ") +
          pct(w.limit, 3) +
          ".",
      );
      put(
        "reconcile",
        "All four readings fit. The largest correction uses " +
          pct(Math.max(...w.relative_error), 3) +
          " of its error allowance. This example also rules out every " +
          (role === "dut" ? "lighter" : "heavier") +
          " load.",
      );
    } else {
      put(
        "witness",
        "The available proof does not settle this resistance. A capture with a smaller error radius may help.",
      );
      put("reconcile", "An unresolved setting is never counted as a pass.");
    }
    const buy = win.prices.filter((r) => r.hz === entry.hz);
    const selected = win.action;
    put(
      "priceText",
      selected
        ? (selected.minimum_proved ? "Minimum proved" : "Best certified setting") +
            " at " +
            n(selected.hz) +
            " Hz, " +
            n(selected.ohm) +
            " Ω, " +
            selected.recipe +
            " mode. " +
            ms(selected.cost_us) +
            " for the paired acquisition. Rows below use the displayed frequency."
        : "No priced setting proved separation. Review each proposal at this frequency.",
    );
    html(
      "offers",
      buy
        .map((r) => {
          const index = win.intervals.findIndex((v) => v.hz === r.hz && v.recipe === r.recipe);
          return (
            '<tr><td><button class="text" data-row="' +
            index +
            '" data-r="' +
            r.ohm +
            '">' +
            n(r.ohm) +
            " Ω</button></td><td>" +
            safe(r.recipe) +
            "</td><td>" +
            ms(r.cost_us) +
            "</td><td" +
            (useful(r.status) ? " data-mark" : "") +
            ">" +
            safe(r.status) +
            "</td></tr>"
          );
        })
        .join(""),
    );
    const drifted = !local && leaking;
    const diag = drifted ? lab.labs.unstable.window.diagnostics : d;
    const result = diag.find((v) => v.role === "dut");
    put(
      "whyFour",
      "Three complex readings can fit an unknown scale, offset and output impedance. A fourth tests whether the same fixture can explain them together.",
    );
    put(
      "closure",
      result.status === "incompatible"
        ? "Fixture hold. No joint fit."
        : result.status === "compatible"
          ? "A joint fit was found."
          : "Fixture fit unresolved.",
    );
    el("closure").className = result.status === "compatible" ? "success" : "caution";
    put("inject", drifted ? "Restore stable readings" : "Inject a change in leakage →");
    if (drifted)
      put(
        "whyFour",
        "Separate stress test. The old readings stay fixed. Adding 0.004 to the imaginary part of the check reading makes the fixture model inconsistent. The original plan above is suspended in this test.",
      );
  }
  function chooseMode(i, r) {
    mode = i;
    el("recipe").value = String(i);
    const input = el("resistance");
    input.min = String(win.spec.low_ohm);
    input.max = String(win.spec.high_ohm);
    input.value = String(r ?? win.intervals[i].band?.[1] ?? win.spec.low_ohm);
    load();
  }
  function best() {
    const a = win.action;
    const i = a ? win.intervals.findIndex((r) => r.hz === a.hz && r.recipe === a.recipe) : 0;
    chooseMode(Math.max(0, i), a?.ohm);
  }
  function rf() {
    const data = lab.rf,
      selected = el("rfLimit").value;
    const r = data.injection_on_measurements[selected],
      missed = r.trials - r.largest_residual_correct;
    const cases = [
      ["Remove one standard", r.identified, r.ambiguous, r.wrong],
      ["Largest residual", r.largest_residual_correct, 0, missed],
    ];
    put("rfTrials", n(r.trials) + " injected trials");
    put("rfSuccess", n(r.identified) + " of " + n(r.trials));
    put(
      "rfStory",
      "Removing the changed reading gave the only provable fit in " +
        n(r.identified) +
        " trials. " +
        n(r.ambiguous) +
        " were unresolved and " +
        n(r.wrong) +
        " named the wrong standard.",
    );
    put(
      "rfMore",
      "At a wider tolerance more than one explanation can fit. A trial is included only if all five standards had a joint fit before the artificial change.",
    );
    const w = width("rfMatrix"),
      cols = w > 480 ? 41 : 25,
      size = (w - 1) / cols;
    html(
      "rfMatrix",
      cases
        .map(([title, yes, unknown, no]) => {
          let s = "";
          for (let k = 0; k < r.trials; k++)
            s += rect(
              (k % cols) * size,
              Math.floor(k / cols) * size,
              size - 2,
              size - 2,
              k < yes ? teal : k < yes + unknown ? "#c9d0cd" : fail,
              1.7,
            );
          return (
            '<div class="line"><b>' +
            title +
            "</b><span>" +
            yes +
            " correct · " +
            no +
            " incorrect</span></div>" +
            svg(w, Math.ceil(r.trials / cols) * size, title + ", " + yes + " correct", s)
          );
        })
        .join(""),
    );
    const t = data.plane2.same_target;
    put(
      "accuracy",
      "For each of " +
        n(t.fixed.count) +
        " targets, three other ideal standards were chosen before seeing the target reading. Smaller absolute reflection error is better.",
    );
    html(
      "targets",
      table(
        ["Selection", "Median", "95th percentile"],
        [
          ["First three", t.fixed],
          ["By geometry", t.selected],
        ].map(([k, v]) => [k, (v.median / 1e6).toFixed(6), (v.p95 / 1e6).toFixed(6)]),
      ),
    );
    const groups = data.plane2.all_standards;
    const level = groups.levels[selected];
    put(
      "consistency",
      "At this radius " +
        level.compatible +
        " of 401 unmodified frequencies admit a shared model, " +
        level.incompatible +
        " exclude it and " +
        level.open +
        " remain unresolved. The line shows the upper bound on the median required radius in each frequency group.",
    );
    const W = width("rfFit"),
      H = 138,
      x = xmap(0, 19, 52, W - 15),
      y = xmap(0, 6000, H - 26, 12);
    let s = "";
    for (const v of [0, 2000, 4000, 6000])
      s += line(x(0), y(v), x(19), y(v)) + text(44, y(v) + 4, (v / 1e6).toFixed(3), "end");
    s +=
      poly(
        groups.groups20.map((v, i) => [x(i), y(v.median_upper)]),
        teal,
        2.3,
      ) +
      text(x(0), H - 4, "500 GHz") +
      text(x(19), H - 4, "750 GHz", "end");
    html("rfFit", svg(W, H, "Required radius by frequency group", s));
  }
  function record() {
    const c = lab.labs[chosen],
      p = c.program,
      old = c.legacy,
      r = c.record;
    const pres = c.evidence.request,
      results = r?.simulation || r,
      grades = results?.grades;
    const passed = old.filter((v) => v.decision === "pass").length;
    const why = {
      "legacy-hold": "An old reading failed or needs more precision.",
      "fixture-hold": "The check reading disagrees with the fixture model.",
      unresolved: "No separation has been proved.",
      "no-separation": "Every priced setting at the old tones has a counterexample.",
    };
    put(
      "caseNote",
      c.external
        ? "Local measurements · Source and calibration unverified"
        : "Circuit simulation · No physical confirmation",
    );
    put("recordState", passed + " of " + old.length + " old checks pass");
    put(
      "recordTitle",
      p
        ? n(p.setting.hz) + " Hz  ·  " + n(p.route[1].ohm) + " Ω  ·  " + p.recipe.id
        : "Withhold the experiment",
    );
    let explanation = p
      ? {
          "conditional-resonance":
            "Conditional forecast using one hidden resonator. Validate it on fresh observations before adding a test.",
          "four-readings":
            "A fresh paired measurement can distinguish every admissible port in the measured model.",
          "measured-follow-up":
            "The initial fit suggested a new frequency. Four new readings per device then established separation there.",
        }[p.basis]
      : why[c.status];
    if (pres && !p) explanation += " Request four readings per device at " + n(pres.hz) + " Hz.";
    put("recordText", explanation);
    show("replayed", false);
    if (grades) {
      const result = (x) => (x.retention != null ? pct(x.retention, 3) + " · " + x.status : x.status);
      html(
        "recordTable",
        table(
          ["Capture", "Control", "Suspect"],
          grades.map((g, i) => ["Run " + (i + 1), result(g.results.control), result(g.results.dut)]),
        ),
      );
      put(
        "fresh",
        results.promoted
          ? "Two paired rejections support an appended " +
              (c.external ? "locally reported" : "simulated") +
              " regression. Independent laboratory provenance is unverified."
          : "The repeat criteria were not met. Keep the current suite.",
      );
    } else {
      const rows = c.window.diagnostics.map((v) => [n(v.hz) + " Hz", v.role, v.why || v.status]);
      html("recordTable", table(["Tone", "Unit", "Fixture model"], rows));
      put(
        "fresh",
        p
          ? "Two separately calibrated capture sets are required for a suite change."
          : "No regression was added.",
      );
    }
    show("replay", !!r?.replay);
    const fields = p
      ? [
          ["Frequency", n(p.setting.hz) + " Hz"],
          ["Load", n(p.route[1].ohm) + " Ω ±" + pct(p.tolerance_ppm / 1e6)],
          ["Source", n(1000 * p.setting.peak_v) + " mV peak"],
          ["Per state", p.setting.records + " × " + n(p.setting.samples) + " samples"],
          ["Sequence", "Open, load, open"],
          ["Time model", ms(p.price.cost_us)],
        ]
      : [["Next step", pres ? "Measure requested tone" : "Review readings"]];
    html(
      "instructions",
      fields.map(([k, v]) => "<div><dt>" + safe(k) + "</dt><dd>" + safe(v) + "</dd></div>").join(""),
    );
    el("savePlan").disabled = el("saveIndex").disabled = !p;
    const cover = c.schedule || (chosen === "resonance" ? lab.cover : null);
    show("driftKit", !!cover);
    if (cover) {
      const cert = cover.certificate;
      put(
        "scheduleText",
        cert.status === "complete"
          ? cert.tests.map((t) => n(t.hz) + " Hz at " + n(t.ohm) + " Ω").join(" · ") +
              " for ±" +
              pct(cert.ppm / 1e6) +
              " common shift. Total " +
              ms(cert.cost_us) +
              ". Each setting is a separate disarmed program."
          : "No complete schedule for this range.",
      );
    }
    put(
      "evidenceNote",
      "The uncertainty model treats the fixed complex offset and gain as unknown during the pilot readings. A separate calibrated ratio is required for each confirmation. Modeled times exclude diagnostic readings and operator delays.",
    );
    put("hashes", "Case   " + c.case + (p ? "\nPlan   " + p.id : ""));
  }

  let source = "repeat",
    correction = 0;
  let phaseFree = false;
  function balance() {
    const pack = lab.iq,
      band = pack.bands.sources[source].input,
      trim = band.schedule;
    const tested = pack[source].study,
      stats = tested.profiles["2000"].input;
    const tone = tested.setting_mhz,
      selected = Number(el("readMHz").value),
      repeat = source === "repeat";
    const [a, b] = tested.grid_mhz,
      measurements = band.upper_ppm,
      high = measurements[selected - a][correction];
    const fixed = correction === 0,
      smooth = correction === 1,
      switched = correction === 2;
    put("receiverName", repeat ? "NanoVNA · Independent replay" : "Manufacturer · Selection data");
    put("compareSources", repeat ? "Compare manufacturer data" : "Return to NanoVNA");
    put(
      "balanceLabel",
      ["Fixed upper bound", "Three-point upper bound", "Switched upper bound"][correction],
    );
    show("origLegend", !fixed);
    put("iqReadout", n(selected) + " MHz · ≤ " + pct(high / 1e6, 4));
    const upper = (values) => pct(values / 1e6, 4);
    const pass = measurements.filter((row) => row[correction] <= tested.limit_ppm).length;
    const protectedAll = pass === measurements.length;
    const max = Math.max(...measurements.map((row) => row[correction]));
    const probeLow = stats.probe_lower_ppm;
    const verdict = fixed ? "Fail" : protectedAll ? "Grid passes" : "Check full band";
    put("iqState", verdict);
    el("iqState").className = "judge " + (protectedAll ? "success" : "caution");
    put("iqCaption", fixed ? "Lower bound at " + n(tone) + " MHz" : "Largest upper bound on the grid");
    put("iqNumber", (fixed ? "≥ " : "≤ ") + upper(fixed ? probeLow : max));
    put(
      "iqExplain",
      fixed
        ? "The two old readings are within 1%. The added one rules out every fixed balance setting, even if you readjust both channels."
        : smooth
          ? "The complex correction passes through the three measured ratios. The other 598 frequencies test how well that curve transfers."
          : "Each frequency uses the signed digital settings for its band. The full grid was used to choose these settings.",
    );
    html(
      "iqTests",
      table(
        ["Frequency", "Bound", "Result"],
        [a, b, tone].map((v, i) => [
          n(v) + " MHz",
          fixed && i === 2 ? "≥ " + upper(probeLow) : "≤ " + upper(measurements[v - a][correction]),
          measurements[v - a][correction] <= tested.limit_ppm
            ? "Pass"
            : fixed && i === 2
              ? "Fail"
              : "Open",
        ]),
      ),
    );
    for (const [index, name] of ["fixed", "curve", "digital"].entries())
      active(name, index === correction);
    put("repairScore", n(pass) + " of " + n(measurements.length) + " frequencies clear the limit");
    put("trimProof", switched ? trim.bands.length + " bands required" : "1 MHz grid");
    put(
      "repairNote",
      fixed
        ? "One complex adjustment balances both edges. The measured response bends away from it in the middle."
        : smooth
          ? n(stats.repaired.counts.fail) +
            " fail and " +
            n(stats.repaired.counts.open) +
            " remain unresolved. The three calibration frequencies were chosen before the NanoVNA replay."
          : "Minimum on this recorded grid with signed 10-bit coefficients. This is a retrospective fit. Response between samples and performance on new units remain unknown.",
    );
    show("getTrim", switched);
    put(
      "floor",
      "Whichever fixed setting is chosen, at least one reading exceeds " +
        upper(stats.static_floor_ppm) +
        ". Even the outer ranges fail to overlap.",
    );
    const w = width("iqPlot"),
      mobile = w < 460,
      l = mobile ? 33 : 42,
      r = w - (mobile ? 14 : 24),
      top = 36,
      H = mobile ? 243 : 273,
      base = H - 30;
    const x = xmap(a, b, l, r),
      y = xmap(0, 40000, base, top);
    let s = "";
    for (let k = 0; k <= 4; k++) {
      const level = y(k * 10000);
      s +=
        line(l, level, r, level, k === 1 ? fail : rule, 1, k === 1 ? 'stroke-dasharray="5 5"' : "") +
        text(l - 7, level + 4, k + "%", "end", k === 1 ? fail : grey);
    }
    if (switched)
      for (const job of trim.bands.slice(1)) {
        s += line(x(job.first_mhz), top, x(job.first_mhz), base, "#9da7a3", 1, 'stroke-dasharray="2 4"');
      }
    for (let h = a; h <= b; h += mobile ? 200 : 100) {
      s += text(x(h), base + 20, n(h), h === a ? "start" : h === b ? "end" : "middle");
    }
    const values = (i) => measurements.map((row, j) => [x(a + j), y(row[i])]);
    if (!fixed) s += poly(values(0), "#acb7b3", 1.2);
    s += poly(values(correction), teal, repeat ? 1.5 : 2.4);
    for (const h of [a, tone, b]) {
      const X = x(h),
        a1 = h === a ? "start" : h === b ? "end" : "middle";
      s +=
        text(X, 16, h === tone ? "New test" : "Old test", a1, ink) +
        line(X, 24, X, base, "#778581", 1, 'stroke-dasharray="3 4"');
      s += dot(X, y(measurements[h - a][correction]), fixed && h === tone ? fail : ink, 4.8);
    }
    if (![a, tone, b].includes(selected))
      s += line(x(selected), top, x(selected), base, ink) + dot(x(selected), y(high), ink, 5);
    html(
      "iqPlot",
      svg(w, H, "Upper bounds on unwanted image amplitude at 601 measured frequencies in megahertz", s),
    );
    show("powerControls", phaseFree);
    active("complex", !phaseFree);
    active("anyPhase", phaseFree);
    const pair = lab.iq.power.sources[source].input.same_pair;
    const ppm = Number(el("powerError").value),
      edge = pair.largest_excluding_error_ppm;
    const decisive = ppm <= edge;
    put(
      "projectionNote",
      phaseFree
        ? "Allow a different phase at every frequency. Only the gain must stay fixed. These ranges use the two measured output powers at each of two frequencies."
        : "Each bar contains every possible adjustment at that frequency, projected onto one axis. A single setting would need to lie inside all three.",
    );
    if (phaseFree) {
      put(
        "floor",
        "At the original ±0.2% assumption the image must exceed " +
          upper(pair.lower_image_ppm) +
          " somewhere in this pair. This follow-up reuses network analyzer data.",
      );
      put("powerRadius", "±" + upper(ppm));
      put(
        "powerDecision",
        decisive
          ? "No fixed gain works. The exact test remains decisive through ±" + upper(edge) + "."
          : "Inconclusive at this error allowance. The power readings alone no longer rule out a fixed gain.",
      );
      el("powerDecision").className = decisive ? "success" : "neutral";
    }
    const W = width("projection"),
      spans = phaseFree
        ? pair.normalized_intervals.map((v) => ({
            ...v,
            lo: (v.lo * (1e6 - ppm)) / (1e6 - pair.amplitude_error_ppm),
            hi: (v.hi * (1e6 + ppm)) / (1e6 + pair.amplitude_error_ppm),
          }))
        : band.projections,
      start = W < 430 ? 79 : 101;
    const position = xmap(
      Math.min(...spans.map((t) => t.lo)),
      Math.max(...spans.map((t) => t.hi)),
      start,
      W - 5,
    );
    let g = "";
    spans.forEach((bar, i) => {
      const Y = 18 + 29 * i;
      g += text(0, Y + 4, n(bar.mhz) + " MHz", "start", ink);
      g += rect(start, Y - 5, W - start - 5, 10, "#edf1f0");
      g += rect(
        position(bar.lo),
        Y - 5,
        position(bar.hi) - position(bar.lo),
        10,
        bar.mhz === tone ? teal : "#687674",
        2,
      );
    });
    html(
      "projection",
      svg(
        W,
        phaseFree ? 62 : 90,
        phaseFree
          ? "Admissible fixed gain ranges from paired powers"
          : "The admissible range for the new setting is disjoint from both earlier ranges",
        g,
      ),
    );
  }
  for (const [i, id] of ["fixed", "curve", "digital"].entries())
    click(id, () => {
      correction = i;
      balance();
    });
  click("compareSources", () => {
    source = source === "repeat" ? "reference" : "repeat";
    balance();
  });
  for (const [id, f] of [
    ["minMHz", 1200],
    ["chosenMHz", 1512],
    ["maxMHz", 1800],
  ])
    click(id, () => {
      el("readMHz").value = String(f);
      balance();
    });
  el("readMHz").addEventListener("input", balance);
  click("getIQ", () => save("iq-suite", lab.iq.plan));
  click("getTrim", () => save("iq-bands-" + source, lab.iq.bands.sources[source].input.schedule));
  click("iqExport", () => save("iq-transfer", lab.iq));
  click("complex", () => {
    phaseFree = false;
    balance();
  });
  click("anyPhase", () => {
    phaseFree = true;
    balance();
  });
  el("powerError").addEventListener("input", balance);
  click("powerBoundary", () => {
    el("powerError").value = String(
      lab.iq.power.sources[source].input.same_pair.largest_excluding_error_ppm,
    );
    balance();
  });
  click("powerSave", () => save("power-test", lab.iq.power.test));
  show("tabIQ", !local);
  for (const k of ["IQ", "Drift", "Load", "RF", "Bench"]) click("tab" + k, () => go(k));
  show("tabDrift", !local);
  show("tabRF", !local);
  show("tabLoad", canLoad);
  show("inject", !local);
  if (local)
    put(
      "source",
      lab.labs.local.external
        ? "Local measurements · No live connection"
        : "Circuit simulation · No live connection",
    );
  click("multiple", () => {
    multiple = true;
    drift();
  });
  click("single", () => {
    multiple = false;
    drift();
  });
  click("moveDrift", () => {
    if (Number(el("delta").value) === 400) multiple = !multiple;
    else el("delta").value = "400";
    drift();
  });
  click("zero", () => {
    el("delta").value = "0";
    drift();
  });
  el("delta").addEventListener("input", drift);
  click("showProof", () => bench("resonance"));
  click("jumpDouble", () => bench("double"));
  click("inject", () => {
    leaking = !leaking;
    load();
  });
  click("downloadProof", () => save("load-proof", (local ? lab.labs.local : lab.labs.divider).evidence));
  click("best", best);
  click("edge", () => chooseMode(mode, win.intervals[mode].band[1]));
  click("miss", () => chooseMode(mode, win.intervals[mode].band[1] + 1));
  el("resistance").addEventListener("input", load);
  el("recipe").addEventListener("change", () => chooseMode(Number(el("recipe").value)));
  el("offers").addEventListener("click", (e) => {
    const v = e.target.dataset;
    if (v?.row != null) chooseMode(Number(v.row), Number(v.r));
  });
  el("rfLimit").addEventListener("change", rf);
  click("rfDownload", () => save("calibration", lab.rf));
  html(
    "cases",
    Object.keys(lab.labs)
      .map((k) => '<option value="' + k + '">' + safe(names[k]) + "</option>")
      .join(""),
  );
  el("cases").value = chosen;
  el("cases").addEventListener("change", () => {
    chosen = el("cases").value;
    record();
  });
  click("exportRecord", () => save("load-record", lab.labs[chosen]));
  click("savePlan", () => save("load-program", lab.labs[chosen].program));
  click("saveIndex", () => save("index", lab.labs[chosen].blank));
  click("schedule", () => save("drift-schedule", lab.labs[chosen].schedule || lab.cover));
  click("replay", () => {
    const d = lab.labs[chosen].record,
      q = d.replay;
    put(
      "replayed",
      d.preserved +
        " original settings preserved per unit. " +
        q.control.checks +
        " checks after the addition. Control " +
        q.control.outcome +
        " · Suspect " +
        q.dut.outcome +
        ". " +
        d.frames +
        " synthetic two-channel records across three runs.",
    );
    show("replayed", true);
  });
  if (canLoad) {
    html(
      "recipe",
      win.intervals
        .map((v, i) => '<option value="' + i + '">' + n(v.hz) + " Hz · " + safe(v.recipe) + "</option>")
        .join(""),
    );
    best();
  }
  window.addEventListener("resize", render);
  go(local ? (canLoad && win.action ? "Load" : "Bench") : "IQ", false);
})();
