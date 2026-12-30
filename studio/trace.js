"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const app = JSON.parse($("payload").textContent);
  const el = (tag, inside, cls = "") => `<${tag} class="${cls}">${inside}</${tag}>`;
  const esc = (v) =>
    String(v).replace(
      /[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
    );
  const qty = (n) => n.toLocaleString("en-US");
  const g = (x) => (x == null ? "—" : x.toFixed(4));
  const price = (u) => (u == null ? "—" : (u / 1000).toFixed(3) + " ms");
  const icon = (id) => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
  const show = (id, visible) => {
    $(id).hidden = !visible;
  };
  const put = (id, text) => {
    $(id).textContent = text;
  };
  const html = (id, value) => {
    $(id).innerHTML = value;
  };
  const pressed = (btn, v) => btn.setAttribute("aria-pressed", String(v));
  const site = (id) =>
    id === "reference"
      ? "Reference"
      : id.startsWith("link:")
        ? "Across " + id.slice(5).replace(",", " and ")
        : "In series with " + id.slice(7);
  const inBand = (f) => data.spec.bands.find((q) => q.lo <= f && f <= q.hi);
  const ready = () => board.simulation?.actions[step];
  const simulation = () => board.simulation?.actions.slice(0, step) || [];
  const referenceColor = "#d5e5e2",
    colors = ["#6ee6d2", "#ffc56e"];
  let board,
    data,
    proof,
    d,
    plot,
    fixed,
    current,
    archive,
    section = "reason",
    step = 0;
  let cursor,
    zoom = true,
    metric,
    submitted = null,
    traceInput = null,
    confirmed = false;
  const input = $("input");

  function choose(p, index = -1, zip = null) {
    board = p;
    current = index;
    archive = zip;
    data = JSON.parse(p.files["trace.json"]);
    proof = JSON.parse(p.files["proof.json"]);
    d = JSON.parse(p.files["dispatch.json"]);
    if (d.repeat?.tests.length) {
      const probes = d.repeat.tests;
      d.commands = probes.map(({ hz, recipe }) => ({ hz, recipe }));
      d.price_us = d.repeat.cost_us;
    }
    plot = p.plot;
    fixed = proof.fixed || {};
    step = 0;
    cursor = plot.center;
    zoom = true;
    confirmed = false;
    show("precision", index >= 0 && app.demo);
    show("reset", index < 0 && app.demo);
    for (const btn of document.querySelectorAll("[data-pick]"))
      pressed(btn, Number(btn.dataset.pick) === index);
    put("device", app.live ? "Local solver · Disconnected" : "Disconnected");
    put("fingerprint", d.input_id.slice(0, 12));
    put(
      "state",
      board.simulation || board.repair
        ? "Simulation · No instrument connected"
        : "Recorded inputs · No field confirmation",
    );
    put(
      "case",
      data.spec.title +
        "  /  " +
        (board.simulation || board.repair ? "Simulation" : "Measurement analysis"),
    );
    put("nreads", data.readings.length);
    const state = proof.status;
    const pass = proof.grades.slice(0, proof.installed).filter((v) => v === "pass").length;
    const prefix = qty(pass) + " of " + qty(proof.installed) + " installed checks passed. ";
    let title = "",
      subtitle = "";
    if (fixed.tests) {
      title =
        fixed.tests.length === 1
          ? "One probe covers every fit."
          : fixed.tests.length === 2
            ? "Two probes cover every fit."
            : qty(fixed.tests.length) + " probes cover every fit.";
      subtitle =
        proof.status === "no_single"
          ? "No single setting catches every circuit that fits these readings."
          : "The proposed set catches every compatible fault in the stated model.";
    } else if (d.purpose === "exploration") {
      title = proof.nominal_compatible ? "A healthy circuit still fits." : "One more reading can help.";
      subtitle =
        proof.pair && proof.separation?.tone
          ? "The next measurement can distinguish two possible explanations."
          : "This measurement tests one compatible circuit. The other possibilities remain open.";
    } else if (d.purpose === "confirmation") {
      title = d.repeat?.original_may_escape
        ? "A failing test can miss on repeat."
        : "A new reading fails the limit.";
      subtitle = d.repeat?.tests.length
        ? "The proposed repeat protects the control and covers the stated measurement error."
        : "Repeatability is unresolved. Check the original failure independently.";
    } else {
      title =
        {
          installed_blocked: "Resolve the original checks first.",
          inconsistent: "These readings conflict with the model.",
          control_blocked: "The reference also needs attention.",
          reference_possible: "The reference still fits.",
          no_control: "No usable control setting remains.",
        }[state] || "The search is inconclusive.";
      subtitle =
        state === "inconsistent"
          ? "Check the calibration, topology and error radius. No data were dropped."
          : "No new test has been authorized by this analysis.";
    }
    put("headline", title);
    put("subtitle", prefix + subtitle);
    put(
      "caption",
      plot.examples.length > 1
        ? "Both examples fit every recorded reading. The shaded strip is the specified gain range."
        : plot.examples.length
          ? "The example fits the recorded readings. Shading marks the specified gain range."
          : "The dashed curve shows the healthy reference. Shading marks the specified gain range.",
    );
    setSection(d.repeat ? "repeats" : "reason");
    sheet();
    draw();
  }

  function ticks(a, b, target) {
    if (a === b) return [a];
    const n = (b - a) / target,
      pow = 10 ** Math.floor(Math.log10(n));
    const step = ([1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((q) => q * pow >= n) || 10) * pow;
    const items = [];
    for (let i = Math.ceil(a / step); i <= Math.floor(b / step) && items.length < 20; i++)
      items.push(i * step);
    return items;
  }

  function geometry(width) {
    const a = plot.axis;
    let [lo, hi] = zoom ? plot.zoom : [a[0], a[a.length - 1]];
    const ids = a.flatMap((x, i) => (x >= lo && x <= hi ? [i] : []));
    if (lo === hi) {
      lo -= 0.5;
      hi += 0.5;
    }
    const left = width < 500 ? 43 : 54,
      right = width - 14,
      top = 31,
      height = width < 500 ? 258 : Math.min(342, Math.max(265, width * 0.415)),
      bottom = height - 33;
    const bands = data.spec.bands.filter((b) => b.hi >= lo && b.lo <= hi);
    const curves = [plot.reference, ...plot.examples.map((w) => w.curve)];
    const values = ids.flatMap((i) => curves.map((c) => c[i])).filter(Number.isFinite);
    for (const b of bands) values.push(b.maximum, b.minimum);
    for (const r of [...data.readings, ...simulation()])
      if (r.hz >= lo && r.hz <= hi) values.push(Math.hypot(r.real, r.imag));
    const min = Math.min(...values),
      max = Math.max(...values);
    const gap = Math.max(max - min, 0.01);
    const floor = Math.max(0, min - gap * 0.1),
      ceiling = max + gap * 0.12;
    const log = !zoom && hi / lo > 8;
    const xf = (h) => (log ? Math.log(h) : h);
    const x = (h) => left + ((right - left) * (xf(h) - xf(lo))) / (xf(hi) - xf(lo));
    const y = (v) => bottom - ((bottom - top) * (v - floor)) / (ceiling - floor);
    const at = (pos) =>
      ids.reduce((i, j) => (Math.abs(x(a[j]) - pos) < Math.abs(x(a[i]) - pos) ? j : i));
    return {
      width,
      height,
      lo,
      hi,
      left,
      right,
      top,
      bottom,
      bands,
      ids,
      curves,
      floor,
      ceiling,
      x,
      y,
      at,
      log,
    };
  }

  function draw() {
    const W = Math.max(244, Math.round($("chart").getBoundingClientRect().width) || 740);
    const m = geometry(W);
    metric = m;
    const {
      height: H,
      lo,
      hi,
      left: L,
      right: R,
      top: T,
      bottom: B,
      bands,
      ids,
      curves,
      floor,
      ceiling,
      x,
      y,
      at,
      log,
    } = m;
    const a = plot.axis;
    const idx = at(x(cursor));
    cursor = a[idx];
    const fmt = (n) => Number(n.toFixed(2));
    const path = (s, c, width = 1, extra = "") =>
      `<path d="${s}" fill="none" stroke="${c}" stroke-width="${width}" ${extra}/>`;
    const line = (x1, y1, x2, y2, c, extra = "") =>
      path(`M${fmt(x1)} ${fmt(y1)}L${fmt(x2)} ${fmt(y2)}`, c, 1, extra);
    const label = (xx, yy, v, c = "#b9d0cf", anchor = "middle", size = 11) =>
      `<text x="${fmt(xx)}" y="${fmt(yy)}" fill="${c}" text-anchor="${anchor}" font-family="Menlo,Consolas,monospace" font-size="${size}">${esc(v)}</text>`;
    let svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" aria-hidden="true"><rect width="${W}" height="${H}" fill="#10272b"/>`;
    for (const b of bands) {
      const x1 = x(Math.max(lo, b.lo)),
        x2 = x(Math.min(hi, b.hi));
      svg += `<rect x="${fmt(x1)}" width="${Math.max(1, fmt(x2 - x1))}" y="${fmt(y(b.maximum))}" height="${fmt(y(b.minimum) - y(b.maximum))}" fill="#1b4141"/>`;
    }
    for (const v of ticks(floor, ceiling, 5)) {
      svg += line(L, y(v), R, y(v), "#315055");
      svg += label(
        L - 8,
        y(v) + 4,
        v.toFixed(ceiling - floor < 0.05 ? 3 : 2),
        "#b7cece",
        "end",
        W < 500 ? 10 : 11,
      );
    }
    const xticks = log
      ? [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000].filter(
          (h) => h >= lo && h <= hi,
        )
      : ticks(lo, hi, Math.max(2, Math.floor((R - L) / 85))).filter(Number.isInteger);
    const unit = hi > 3000 && hi - lo >= 100 ? "kHz" : "Hz";
    let prev = -1000;
    for (const h of xticks) {
      const xx = x(h);
      if (xx - prev < 53 || xx > R - 39) continue;
      prev = xx;
      svg += line(xx, T, xx, B, "#294449");
      svg += label(xx, B + 21, unit === "Hz" ? String(h) : String(+(h / 1000).toFixed(3)));
    }
    svg += label(R, B + 21, unit, "#b7cece", "end");
    for (const b of bands) {
      const x1 = x(Math.max(lo, b.lo)),
        x2 = x(Math.min(hi, b.hi));
      for (const v of [b.minimum, b.maximum])
        svg += line(x1, y(v), x2, y(v), "#5b8785", 'stroke-dasharray="3 4"');
    }
    curves.forEach((vals, n) => {
      let last = undefined,
        shape = "";
      for (const i of ids) {
        const band = inBand(a[i]);
        if (vals[i] == null || !band) {
          last = undefined;
          continue;
        }
        shape += (last === band ? "L" : "M") + fmt(x(a[i])) + " " + fmt(y(vals[i]));
        last = band;
      }
      if (shape)
        svg += path(
          shape,
          n ? colors[n - 1] : referenceColor,
          n ? 2.25 : 1.4,
          n ? 'stroke-linejoin="round"' : 'stroke-dasharray="6 5"',
        );
    });
    data.readings.forEach((q, i) => {
      if (q.hz < lo || q.hz > hi) return;
      const xx = fmt(x(q.hz)),
        yy = fmt(y(Math.hypot(q.real, q.imag)));
      const col =
        proof.grades[i] === "fail" ? "#ff8d74" : proof.grades[i] === "pass" ? "#edf8f6" : "#f5c673";
      svg += `<circle cx="${xx}" cy="${yy}" r="3.4" stroke="#10272b" stroke-width="1.5" fill="${col}"/>`;
    });
    const occupied = [];
    d.commands.forEach((q, i) => {
      if (q.hz < lo || q.hz > hi) return;
      const xx = x(q.hz);
      svg += line(xx, T - 3, xx, B, "#8cafaa", 'stroke-dasharray="2 4"');
      if (!occupied.some((o) => Math.abs(xx - o) < 26)) {
        occupied.push(xx);
        svg += `<circle cx="${fmt(xx)}" cy="14" r="10" fill="${cursor === q.hz ? "#d9f5ea" : "#294848"}" stroke="#739792"/>`;
        svg += label(xx, 18, i + 1, cursor === q.hz ? "#0e3234" : "#d9f5ea");
      }
    });
    const xx = x(cursor);
    svg += line(xx, T - 3, xx, B, "#a2bfbd");
    curves.forEach((vals, i) => {
      if (vals[idx] != null)
        svg += `<circle cx="${fmt(xx)}" cy="${fmt(y(vals[idx]))}" r="4.1" fill="${i ? colors[i - 1] : referenceColor}" stroke="#10272b" stroke-width="1.6"/>`;
    });
    for (const q of simulation()) {
      if (q.hz < lo || q.hz > hi) continue;
      const xx = x(q.hz),
        yy = y(q.gain);
      const shade = q.grade === "fail" ? "#ff977e" : q.grade === "uncertain" ? "#ffdc98" : "#c4fcdd";
      svg += line(xx, y(q.gain + q.guard), xx, y(q.gain - q.guard), shade);
      svg += path(`M${fmt(xx)} ${fmt(yy - 6)}l6 6-6 6-6-6Z`, shade, 2, 'stroke-linejoin="round"');
    }
    html("chart", svg + "</svg>");
    let tick = `<span class="value">${qty(cursor)} Hz</span>`;
    curves.forEach((v, i) => {
      tick += `<span class="legend ${i ? "" : "ref"}" style="--swatch:${i ? colors[i - 1] : referenceColor}">${i ? "Fit " + String.fromCharCode(64 + i) : "Control"} <span class="value">${g(v[idx])}</span></span>`;
    });
    html("readout", tick);
    put("window", qty(Math.ceil(lo)) + " – " + qty(Math.floor(hi)) + " Hz" + (log ? " · log" : ""));
    for (const [name, value] of Object.entries({
      min: Math.ceil(lo),
      max: Math.floor(hi),
      now: cursor,
      text: qty(cursor) + " Hz. " + curves.map((c) => g(c[idx])).join(", ") + " V/V",
    }))
      $("chart").setAttribute("aria-value" + name, value);
    pressed($("zoom"), zoom);
    pressed($("wide"), !zoom);
    for (const btn of document.querySelectorAll("[data-hz]")) pressed(btn, +btn.dataset.hz === cursor);
  }

  function sheet() {
    const isDemo = !!board.simulation;
    const fixedTests = !!fixed.tests;
    const played = simulation();
    const failed = played.find((q) => q.grade === "fail");
    const tag =
      fixed.status === "optimal"
        ? "Minimum proved"
        : fixedTests
          ? "Cost bounded"
          : d.purpose === "confirmation"
            ? "Retest required"
            : d.commands.length
              ? "Exploratory"
              : "On hold";
    put("grade", tag);
    put(
      "plantitle",
      d.repeat?.tests.length
        ? "Stronger repeat"
        : fixedTests
          ? "Test plan"
          : d.commands.length
            ? "Next measurement"
            : "Review",
    );
    const checks = d.commands
      .map((q, i) => {
        const b = inBand(q.hz);
        const item = played[i];
        const spec = data.spec.recipes.find((x) => x.name === q.recipe);
        const cost =
          item?.cost_us ||
          d.repeat?.tests[i]?.cost_us ||
          fixed.tests?.[i].cost_us ||
          proof.action.cost_us;
        const text = item
          ? `<small class="${item.grade}">${item.grade === "uncertain" ? "Uncertain" : item.grade === "fail" ? "Failed" : "Passed"} · ${g(item.gain)} ± ${item.guard}</small>`
          : `<small>${esc(q.recipe)} · ${spec.records} record${spec.records === 1 ? "" : "s"} · ±${spec.guard}</small>`;
        return `<div class="probe"><button aria-label="Inspect ${q.hz} Hz" data-hz="${q.hz}">${i + 1}</button><div>
        <span class="freq">${qty(q.hz)} Hz</span>${text}</div><span class="amount">${price(cost)}</span></div>`;
      })
      .join("");
    const brief = d.commands.length
      ? checks + `<div class="totals"><span>Added time</span><strong>${price(d.price_us)}</strong></div>`
      : `<div class="probe"><div>${proof.status === "inconsistent" ? "No compatible circuit found" : "No new instrument plan"}</div></div>`;
    html("plan", brief);
    const additional = proof.readings - proof.installed;
    const marks = proof.grades.slice(proof.installed);
    let outcome = "";
    const next = ready();
    if (failed) {
      const b = inBand(failed.hz),
        side = failed.gain > b.maximum ? "above " + b.maximum : "below " + b.minimum;
      outcome = `<b class="fail">Simulated failure at ${qty(failed.hz)} Hz.</b> The entire error interval is ${side} V/V. The healthy control passes at ${g(failed.reference)} V/V.`;
      if (confirmed)
        outcome = `<b class="pass">Regression replayed.</b> The simulated unit passes the original ${proof.installed} checks and fails the added one. The control passes all ${proof.installed + 1}.`;
    } else if (played.length) {
      const item = played[played.length - 1];
      const b = inBand(item.hz);
      outcome =
        item.grade === "uncertain"
          ? `<b class="uncertain">The reading overlaps the limit.</b> Its range is ${g(item.gain - item.guard)} to ${g(item.gain + item.guard)} V/V. The allowed band is ${b.minimum} to ${b.maximum}.`
          : `<b class="pass">This simulated reading passes.</b> The circuit could still fail elsewhere.`;
    } else if (d.purpose === "confirmation") {
      outcome = d.repeat?.tests.length
        ? "The reading at " +
          qty(d.repeat.observed.hz) +
          " Hz failed. " +
          (d.repeat.original_may_escape ? "That setting can miss on another run. " : "") +
          "Retest the proposed settings and all installed checks on the unit and control."
        : "The original checks passed. An additional reading failed. A separate confirmation is required.";
    } else if (d.purpose === "exploration") {
      outcome = proof.nominal_compatible
        ? "The original control fits within the recorded error. A guaranteed rejection is impossible while that explanation remains."
        : "This setting tests a possible circuit. Measure it and update the analysis before drawing a conclusion.";
    } else if (!fixedTests) {
      outcome = d.check_again.length
        ? "Recheck " +
          d.check_again.map((v) => qty(v.hz) + " Hz").join(", ") +
          ". Leaving out any one of these readings permits a concrete fit. No readings have been removed."
        : "Review the installation, measurement errors and reference before adding a test.";
    } else {
      const needed =
        proof.status === "no_single"
          ? "Every compatible circuit must fail at least one of these settings."
          : "Every compatible circuit must fail the proposed test set.";
      outcome =
        needed + " The healthy control must pass. This depends on the stated model and error bounds.";
    }
    if (!isDemo && additional > 0 && marks.includes("uncertain"))
      outcome += " An earlier extra reading was uncertain.";
    html("verdict", outcome);
    show("rewind", step > 0);
    let label = "";
    if (isDemo) {
      label = failed
        ? confirmed
          ? "Save regression"
          : "Replay strengthened suite"
        : next
          ? "Simulate " + qty(next.hz) + " Hz"
          : "Review evidence";
    } else {
      label = archive
        ? "Save verified files"
        : d.commands.length
          ? "View bench files"
          : "Review readings";
    }
    html("run", esc(label) + icon(confirmed || archive ? "save" : "arrow"));
    put(
      "run-note",
      isDemo
        ? step
          ? "Simulated readings only. The installed suite stays unchanged."
          : "The simulated unit was hidden during planning."
        : d.hardware_limit
          ? "The plan exceeds the instrument profile."
          : "No instrument connection or field promotion.",
    );
  }

  function table(head, rows, numeric = []) {
    const line = (row, tag) =>
      "<tr>" +
      row.map((v, i) => el(tag, esc(v), numeric.includes(i) ? "numeric" : "")).join("") +
      "</tr>";
    return `<div class="scroller"><table><thead>${line(head, "th")}</thead><tbody>${rows.map((v) => line(v, "td")).join("")}</tbody></table></div>`;
  }
  const split = (a, b) => `<div class="split"><div>${a}</div><div>${b}</div></div>`;
  const details = (title, body) => `<details><summary>${esc(title)}</summary>${body}</details>`;
  const job = (id, title) => `<button data-job="${id}">${esc(title)}</button>`;
  const fileButton = (name, label) =>
    `<button data-file="${esc(name)}">${icon("save")}${esc(label)}</button>`;
  const summarize = (v) => Number(v.toPrecision(4)).toString();
  const range = (x) => x.map(summarize).join(" – ");
  const intervals = (spans) =>
    spans.length ? spans.map(([a, b]) => (a === b ? qty(a) : qty(a) + "–" + qty(b))).join(", ") : "None";
  function reason() {
    const cuts = proof.cuts || [],
      fits = proof.remaining || [],
      single = proof.status === "no_single";
    let a = "",
      b = "";
    if (fixed.tests) {
      a +=
        "<h3>" +
        (d.disjoint.length
          ? "Two fits need different probes"
          : fixed.status === "optimal"
            ? "How the price was proved"
            : "How the cost was bounded") +
        "</h3>";
      if (d.disjoint.length)
        a +=
          "<p>The examples in the plot both match the recorded readings. Their guaranteed rejection ranges share no unused setting. Measuring only one of them can miss the other.</p>";
      a += `<p>Any fixed set covering the ${cuts.length} explicit example${cuts.length === 1 ? "" : "s"} must cost at least <strong>${price(fixed.lower_us)}</strong>. The solver then checked the proposed set against the full continuous component ranges. ${fixed.status === "optimal" ? "The two costs agree." : "The remaining gap is " + price(fixed.cost_us - fixed.lower_us) + "."}</p>`;
    } else if (d.purpose === "exploration") {
      a += `<h3>${proof.nominal_compatible ? "The control is still possible" : "The remaining ambiguity"}</h3>`;
      if (fixed.status === "impossible")
        a +=
          "<p>At least one compatible circuit has no unused setting that guarantees a rejection while preserving the control. A longer fixed sequence cannot fix this.</p>";
      if (proof.separation?.tone)
        a +=
          "<p>The next probe separates the possible complex readings of two explicit circuits. It may expose one circuit while the other passes.</p>";
      else
        a +=
          "<p>This is a search lead. A passing result at one candidate frequency leaves other explanations open.</p>";
    } else if (d.purpose === "confirmation") {
      a =
        "<h3>Keep the original and the repair separate</h3><p>The trace schedule reproduces the least expensive observed failure. When a stronger setting is available, the repeat schedule tests it. Both preserve every installed check.</p>";
    } else {
      a =
        "<h3>Why the search stopped</h3><p>" +
        esc($("subtitle").textContent) +
        " A failed prerequisite stays in the evidence.</p>";
      if (d.check_again.length)
        b +=
          "<h3>Recheck these readings</h3>" +
          table(
            ["Row", "Frequency", "Model", "Residual ÷ radius"],
            d.check_again.map((x) => [
              x.index + 1,
              qty(x.hz) + " Hz",
              site(x.site),
              summarize(x.error_radii),
            ]),
            [0, 1, 3],
          );
    }
    a += `<p>Price covers new settings on the declared integer grid. Repeating the installed checks costs ${price(d.installed_cost_us)} before any batch repeats.</p>`;
    if (d.spent_us) a += "<p>Additional readings already supplied cost " + price(d.spent_us) + ".</p>";
    if (d.aliases.length)
      a +=
        "<p><strong>These locations have identical transfer for the same component values.</strong> " +
        d.aliases.map((line) => line.map((v) => esc(site(v))).join(" = ")).join(". ") +
        ". Another transfer measurement alone cannot tell them apart.</p>";
    if (cuts.length) {
      b += "<h3>Guaranteed rejection ranges</h3>";
      let ids = [
        ...new Set([
          ...plot.examples.map((c) => c.index),
          ...(proof.pair || []),
          ...cuts.map((_, i) => i),
        ]),
      ];
      const headings = data.spec.recipes.map((r) => r.name + " (Hz)");
      const names = (i) => {
        const k = plot.examples.findIndex((e) => e.index === i);
        return cuts[i].site === "reference"
          ? "Control"
          : k < 0
            ? "Fit #" + (i + 1)
            : "Fit " + String.fromCharCode(65 + k);
      };
      const row = (i) => [
        names(i),
        ...data.spec.recipes.map((r) => intervals(cuts[i].forced[r.name] || [])),
      ];
      const n = Math.min(2, ids.length);
      b += table(["Example", ...headings], ids.slice(0, n).map(row));
      if (ids.length > n)
        b += details(
          "Show " + (ids.length - n) + " other price witnesses",
          table(["Example", ...headings], ids.slice(n).map(row)),
        );
      b +=
        "<p>Ranges include the reference check and a full allowance for both measurement error and the grading guard. Already measured settings are excluded from new purchases.</p>";
    } else if (!b) {
      b +=
        "<h3>Specification</h3>" +
        table(
          ["Band", "Frequency (Hz)", "Allowed V/V"],
          data.spec.bands.map((v) => [
            v.label,
            qty(v.lo) + "–" + qty(v.hi),
            v.minimum + "–" + v.maximum,
          ]),
          [1, 2],
        );
    }
    const mode =
      data.mode === "either"
        ? "A series RLC branch across two nodes, or a parallel RLC network inserted in series with one component."
        : data.mode === "series"
          ? "A parallel RLC network inserted in series with one component."
          : "A series RLC branch across two nodes.";
    const bounds = ["r", "l", "c"]
      .map((k, i) => range(data.domain[k]) + " " + ["Ω", "H", "F"][i])
      .join(", ");
    const assumptions = `<p>${mode} The healthy network is treated as known. The search allows one added resonator with values in ${esc(bounds)}.</p><p>Recorded frequencies are treated as exact. Future source error is bounded by ±${data.source_hz} Hz. Future complex measurement error must stay within the recipe guard. Correlated fixture effects, multiple faults and drift beyond those bounds can invalidate the guarantee.</p>`;
    let more = "";
    if (fits.length)
      more += details(
        qty(fits.length) +
          " possible placement" +
          (fits.length === 1 ? "" : "s") +
          " · " +
          qty(d.excluded) +
          " ruled out",
        "<p>These are outer bounds. An unexcluded location can still be impossible. The price witnesses above are explicit fits.</p>" +
          table(
            ["Location", "Resonance (Hz)", "R (Ω)", "L (H)", "C (F)"],
            fits.map((r) => [
              site(r.site),
              range(r.resonance_hz),
              ...["r", "l", "c"].map((k) => range(r.bounds[k])),
            ]),
            [1, 2, 3, 4],
          ),
      );
    return split(a, b) + details("Model and uncertainty assumptions", assumptions) + more;
  }

  function measurements() {
    const n = proof.installed;
    const rows = data.readings.map((r, i) => [
      i < n ? "Installed" : "Added",
      qty(r.hz),
      r.recipe,
      g(r.real),
      g(r.imag),
      g(Math.hypot(r.real, r.imag)),
      r.radius,
      proof.grades[i],
    ]);
    simulation().forEach((r) =>
      rows.push(["Simulated", qty(r.hz), r.recipe, g(r.real), g(r.imag), g(r.gain), r.guard, r.grade]),
    );
    const actions = [fileButton("trace.json", "Save input")];
    if (!board.simulation && d.commands.length && d.purpose !== "confirmation")
      actions.push(job("append", "Add next reading"));
    return (
      `<h3>Acquisition order</h3><p>A pass requires the entire guarded gain interval to lie inside the band. Overlap is uncertain. Gain is the magnitude of the complex transfer ratio.</p>` +
      table(
        ["Source", "Hz", "Recipe", "Real", "Imaginary", "Gain", "Radius", "Grade"],
        rows,
        [1, 3, 4, 5, 6],
      ) +
      el("div", actions.join(""), "actions") +
      details("Loaded reference", el("pre", esc(data.reference.map((row) => row.join(" ")).join("\n"))))
    );
  }
  function files() {
    const desc = {
      "trace.json": "Original input",
      "prior.json": "Installed suite",
      "proof.json": "Decision and price witnesses",
      "case.json": "Reference and circuit examples",
      "dispatch.json": "Costs and exclusions",
      "candidate.suite.json": "Candidate checks",
      "repeat.json": "Proof for the repeat",
      "repeat.suite.json": "Stronger repeat suite",
      "repeat-batches.json": "Stronger repeat schedule",
      "collection.suite.json": "Reacquire earlier exploratory readings",
      "trace-batches.json": "Complete schedule",
    };
    let a = "<h3>Disarmed handoff</h3>";
    if (d.batch_us !== null)
      a += `<p>Full replay costs <strong>${price(d.batch_us)}</strong> for ${d.records} records across ${d.plan_ids.length} plan${d.plan_ids.length === 1 ? "" : "s"}. Include every part. The target is ${esc(d.target)}.</p>`;
    if (d.hardware_limit) a += "<p>" + esc(d.hardware_limit) + "</p>";
    a +=
      "<p>Hold the installed suite unchanged until the same new failure repeats on the unit and the controls pass in two independent setups. Synthetic readings cannot qualify.</p>";
    if (d.purpose === "exploration")
      a +=
        "<p><strong>This plan collects information.</strong> Do not treat an exploratory proposal as a confirmed regression.</p>";
    if (d.repeat?.tests.length)
      a +=
        "<p>The original confirmation is in the trace files. The stronger alternative is in the repeat files. Keep the two schedules separate.</p>";
    if (d.remeasured?.length)
      a +=
        "<p>The collection also reacquires " +
        d.remeasured.length +
        " earlier exploratory settings. Those are kept out of the proposed regression.</p>";
    if (archive) a += el("div", job("archive", "Save checked bundle"), "actions");
    if (board.simulation && confirmed)
      a +=
        "<h3>Simulated regression</h3><p>Replay the single failed setting together with the original checks.</p>" +
        el("div", job("sim-case", "Save example case") + job("suite", "Save regression"), "actions");
    const items = Object.keys(board.files)
      .sort()
      .map(
        (k) =>
          `<div class="file-row"><div>${esc(desc[k] || "Acquisition plan")}<small>${esc(k)}</small></div>${fileButton(k, "Save")}</div>`,
      )
      .join("");
    return split(a, items);
  }

  function repeatPanel() {
    const r = d.repeat,
      demo = board.repair;
    const x = app.study.repeat;
    const options = app.demo
      ? el(
          "div",
          job("single", "Inspect a marginal failure") + job("sequence", "Inspect a three-probe repair"),
          "actions",
        )
      : "";
    if (!r) {
      const a =
        "<h3>Will a failure come back?</h3><p>A measurement can clear its guard once and overlap the limit on the next run. A repeatable test needs enough margin for the next measurement error and its grading guard.</p>" +
        options;
      const b =
        "<h3>Twenty-four deliberately marginal failures</h3><p>Repeating the original settings allowed an uncertain result in all " +
        x.boundary_cases +
        " simulations. A single replacement was certified in " +
        x.robust +
        " cases. The remaining circuit required a set of three.</p><p>Among those " +
        x.robust +
        " single replacements, the modeled time fell from " +
        price(x.initial_us) +
        " to " +
        price(x.revised_us) +
        ". These prices exclude the original checks.</p>";
      return split(a, b);
    }
    const o = r.observed;
    const old = data.readings.find((row) => row.hz === o.hz && row.recipe === o.recipe);
    const measurement = Math.hypot(old.real, old.imag);
    let a = `<h3>Original failure at ${qty(o.hz)} Hz</h3><p>The observed gain was <strong>${g(measurement)} V/V</strong>. The allowed band is ${o.minimum} to ${o.maximum} with a ±${o.guard} recipe guard.</p>`;
    if (demo)
      a += `<p>Revealing the simulated unit gives ${g(demo.observed_gain)} V/V at that frequency. These voltages were withheld from the planner.</p>`;
    if (r.original_may_escape && r.tests.length)
      a +=
        "<p>An explicit compatible circuit can escape a repeat of this test. Fit A shows that possibility.</p>";
    if (r.status === "impossible")
      a += "<p>No single repeat can guarantee rejection across the remaining explanations.</p>";
    a += options;
    let b =
      "<h3>" +
      (r.tests.length === 1
        ? "One repeat setting"
        : r.tests.length
          ? "A repeatable sequence"
          : "No certified alternative") +
      "</h3>";
    if (r.tests.length) {
      const rows = r.tests.map((v, i) => [
        qty(v.hz),
        v.recipe,
        price(v.cost_us),
        ...(demo ? [g(demo.response[i]), g(demo.reference[i])] : []),
      ]);
      b += table(
        ["Hz", "Recipe", "Price", ...(demo ? ["Unit V/V", "Control V/V"] : [])],
        rows,
        [0, 2, 3, 4],
      );
      if (r.direct) b += "<p>The recorded error disk alone suffices at this calibrated frequency.</p>";
      else
        b +=
          "<p>The full set covers the continuous model. " +
          (r.status === "optimal" || r.set_status === "optimal"
            ? "A lower bound proves minimum cost."
            : "A price gap remains.") +
          "</p>";
      if (r.batch_us !== null)
        b +=
          "<p>Total replay " +
          price(r.batch_us) +
          ". Repeat every installed check. Use fresh evidence for any permanent change.</p>";
      if (r.hardware_limit) b += "<p>" + esc(r.hardware_limit) + "</p>";
      b += el(
        "div",
        fileButton("repeat.json", "Save proof") + fileButton("repeat.suite.json", "Save suite"),
        "actions",
      );
    } else
      b +=
        "<p>A repeat needs independent checking. The original failure has been kept in the record.</p>";
    return split(a, b);
  }
  function calibrationPanel() {
    const hint = "<h3>What would make one probe enough?</h3>";
    let copy =
      "<p>Study the value of tighter calibration on the original readings. Keep every center fixed. Minimize the number of rows needing better evidence, then the cost of a single decisive measurement.</p>";
    const item = board.calibration;
    const detail = item ? JSON.parse(item.receipt) : null;
    const error =
      detail?.target ??
      Math.max(1e-12, Number((Math.min(...data.readings.map((v) => v.radius)) / 2).toPrecision(6)));
    let b = "";
    if (detail?.best) {
      const goal = detail.best,
        rows = goal.indices.map((i) => [
          i + 1,
          qty(data.readings[i].hz),
          data.readings[i].radius,
          error,
        ]);
      const text =
        goal.count === 1
          ? "One tighter reading"
          : goal.count === 0
            ? "No tighter readings"
            : goal.count + " tighter readings";
      const gap = fixed.cost_us - goal.cost_us;
      b += "<h3>" + text + " · " + price(goal.cost_us) + "</h3>";
      if (rows.length) b += table(["Row", "Hz", "Current radius", "Target"], rows, [0, 1, 2, 3]);
      b += `<p>If these bounds can be justified at the original centers, test <strong>${qty(goal.tone.hz)} Hz</strong> with the ${esc(goal.tone.recipe)} recipe. ${detail.status === "optimal" ? "Both the calibration count and probe cost are minimal." : "This is a verified option. A cheaper solution may exist."}</p>`;
      if (gap > 0)
        b += `<p>It saves <strong>${price(gap)}</strong> in new probes. Recalibration would need to cost less than this to save time overall.</p>`;
      if (item.audit.exhaustive)
        b += `<p>A separate subset enumeration checked the lower bound from ${item.audit.witnesses} explicit fits.</p>`;
    } else if (detail) {
      b +=
        "<h3>" +
        (detail.status === "impossible" ? "One probe remains impossible" : "Still unresolved") +
        "</h3><p>No verified single probe at this target radius. Keep the original plan.</p>";
    } else if (fixed.tests?.length === 1) {
      b = "<h3>One probe already works</h3><p>No tighter error bounds are necessary for this plan.</p>";
    } else {
      b =
        "<h3>Study these readings locally</h3><p>Run the command from the project folder against the saved trace. Choose a radius you can verify.</p>" +
        el("code", "python3 -m tools.precision trace.json --radius " + error);
    }
    copy +=
      "<p><strong>No calibration is changed.</strong> Check your calibration records first. If remeasurement changes any center, run a new analysis. A narrower number alone is never evidence.</p>";
    if (app.live && !board.simulation && d.purpose !== "hold" && d.purpose !== "confirmation")
      copy += `<label for="goal">Target radius in V/V</label><div class="actions"><input id="goal" type="number" step="any" min="1e-12" max="0.2" value="${error}">${job("calibrate", "Compare subsets")}</div><p role="alert" id="cal-error"></p>`;
    if (item) b += el("div", job("save-cal", "Save calibration proof"), "actions");
    return split(hint + copy, b);
  }
  let caseIndex = 19,
    policyKey = "rational",
    turn = 0;
  function recorded() {
    const pool = app.study.archived;
    const card = pool[caseIndex],
      track = card.series[policyKey],
      shown = track.slice(0, turn);
    const opt = (id, label, value) =>
      `<option value="${id}"${id === value ? " selected" : ""}>${esc(label)}</option>`;
    let a =
      "<h3>Replay the measured data</h3><p>Each step reveals an impedance estimate from previously recorded voltage and current. The solver saw only the four installed checks and its own purchases.</p>";
    a += `<label for="unit">Recording group</label><select id="unit">${pool.map((p, i) => opt(i, i + 1 + " / " + pool.length + " · " + p.device + " · " + p.group, caseIndex)).join("")}</select>`;
    a += `<label for="method">Search policy</label><select id="method">${[
      ["rational", "Rational fit"],
      ["adaptive", "Mixed models"],
      ["gaps", "Log gaps"],
    ]
      .map(([id, name]) => opt(id, name, policyKey))
      .join("")}</select>`;
    a += `<p>Retrospective limit <strong>${card.limit.toFixed(3)} Ω</strong> with a ±${card.guard.toFixed(3)} Ω guard. Coherence below 0.95 blocks a grade. Multiple groups can come from the same device.</p>`;
    const purchase = track[turn];
    let operations = purchase ? job("reveal", "Reveal " + qty(purchase.hz) + " Hz") : "";
    if (turn) operations += job("begin", "Start again");
    a += el("div", operations, "actions");
    a += `<p>${turn} of 8 possible purchases · ${price(shown.reduce((s, x) => s + x.cost_us, 0))} modeled time.</p>`;
    const describe = (v, i) => [
      i < 4 ? "Installed" : "Probe " + (i - 3),
      qty(v.hz),
      v.z.toFixed(3),
      v.coherence.toFixed(3),
      v.grade,
    ];
    let b =
      "<h3>Impedance measurements</h3>" +
      table(
        ["Step", "Hz", "Magnitude (Ω)", "Coherence", "Grade"],
        [...card.original, ...shown].map(describe),
        [1, 2, 3],
      );
    const last = shown.at(-1);
    if (last?.repeat) {
      const reps = Object.entries(last.repeat);
      b += `<p><strong>Guarded failure at ${qty(last.hz)} Hz.</strong> Recheck the same frequency on two other excitations.</p>`;
      b += table(
        ["Excitation", "Old checks", "Magnitude (Ω)", "New grade"],
        reps.map(([key, x]) => [
          key === "sweep" ? "Swept tone" : "Other noise seed",
          x.before,
          x.after.z.toFixed(3),
          x.before === "pass" ? x.after.grade : "blocked",
        ]),
        [2],
      );
      const n = reps.filter(([k, x]) => x.before === "pass" && x.after.grade === "fail").length;
      b +=
        "<p>" +
        n +
        " of " +
        reps.length +
        " repeats met both requirements. Each is a recording from the same device.</p>";
    } else if (!purchase)
      b +=
        "<p>The search reached its budget without a decisive failure. Compliance has not been proved.</p>";
    else
      b +=
        "<p>All 35 eligible groups are available, including missed failures and groups with no observed violation.</p>";
    return split(a, b);
  }
  async function computeCal(button) {
    const previous = board;
    button.disabled = true;
    button.textContent = "Checking subsets…";
    try {
      const response = await fetch("/solve", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Nullbench": "trace" },
        body: JSON.stringify({ trace: previous.files["trace.json"], radius: $("goal").value }),
        credentials: "omit",
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not evaluate calibration.");
      previous.calibration = result;
      if (previous === board && section === "calibration") setSection(section);
    } catch (e) {
      if (previous === board && $("cal-error")) put("cal-error", e.message);
    } finally {
      button.disabled = false;
      button.textContent = "Compare subsets";
    }
  }

  function studies() {
    const c = app.study.circuit,
      imp = app.study.drivers,
      n = app.study.first;
    const steps = (v) => v.detection_by_purchase.map((h) => h + "/" + c.standard.eligible);
    const a =
      "<h3>Unseen passive topologies</h3>" +
      table(
        ["Policy", "1 probe", "2", "3", "4"],
        [
          ["Trace", ...steps(c.standard.methods.inverse)],
          ["Rational", ...steps(c.standard.methods.rational)],
          ["Edges", ...steps(c.standard.methods.edges)],
        ],
        [1, 2, 3, 4],
      ) +
      `<p>Each column counts simulated failures found by that purchase. Twelve held-out networks contribute two engineered faults and one healthy control each. Radius 0.012 V/V. Trace also sees the healthy netlist. Trace control alarms were ${c.standard.methods.inverse.alarms} of ${c.standard.controls}.</p>
      <p>With 0.0003 V/V calibration, Trace and the rational baseline found all 24 on the first purchase. The fixed price was proved for ${c.calibrated.first_fixed.optimal} cases.</p>`;
    const rows = ["rational", "adaptive", "gaps"].map((key, i) => {
      const v = imp.methods[key];
      return [
        ["Rational", "Mixed", "Log gaps"][i],
        v.hits + "/" + imp.counts.positive,
        v.both || 0,
        (v.cost_us / 1e6).toFixed(2) + " s",
      ];
    });
    const b =
      "<h3>Recorded loudspeaker impedance</h3>" +
      table(["Policy", "Hits", "Both repeats", "All searches"], rows, [1, 2, 3]) +
      `<p>The first model found ${n.methods.inverse.fail} of ${imp.counts.positive} violations in archived DTU data. The follow-up compared three policies on the same ${imp.counts.eligible} eligible operating groups. Up to eight new frequencies were allowed. Time is modeled across successful and unsuccessful searches.</p>
      <p>Both repeats means the original four checks passed and the new frequency failed under two other excitations on the same device. These are retrospective screens on four devices. No new laboratory test or manufacturer defect is claimed.</p>`;
    const nBench = app.study.protocol,
      bridge = app.study.bridge;
    const extras =
      details(
        "Calibration test on eight bridge networks",
        "<p>Trace found a decisive probe for " +
          bridge.modified.verified +
          " of " +
          bridge.modified.cases +
          " hidden modifications, including " +
          bridge.modified.status.optimal +
          " proofs of minimum calibration count and price. No healthy bridge was flagged. The simulated centers were fixed before the tighter bounds were exposed.</p>",
      ) +
      details(
        "Rehearsal from sampled waveforms",
        "<p>The protocol emulator generated " +
          nBench.frames +
          " pairs of digitized records with quantization and noise. After the original eight checks passed, the solver bought " +
          nBench.unique_added +
          " additional frequencies. A fresh nine-check replay isolated " +
          qty(nBench.confirmation.added.hz) +
          " Hz. This is separate from the example at the top of the page.</p>",
      );
    const run = app.study.controller;
    const c1 = run.unit,
      c2 = run.control;
    const lines = (x) =>
      x.steps
        .flatMap((v) => v.settings.map((t) => qty(t.hz)))
        .slice(0, x.calls)
        .join(" / ");
    const controller = details(
      "Autonomous controller with generated voltage samples",
      table(
        ["Device", "Extra purchases", "Added time", "Signal pairs", "Outcome"],
        [
          ["Modified", c1.calls, price(c1.additional_us), c1.records, c1.outcome],
          ["Control", c2.calls, price(c2.additional_us), c2.records, "Budget reached"],
        ],
        [1, 2, 3],
      ) +
        "<p>New probes on the modified unit in Hz · " +
        lines(c1) +
        ". The controller selected each setting after processing the last waveform. The stronger repeat at " +
        qty(run.confirmation.added) +
        " Hz failed on fresh simulated samples. The control passed all nine checks.</p>",
    );
    const longer = app.study.long_records,
      near = longer.near_peak;
    const replication = details(
      "Separate 60-second recordings",
      "<p>Across " +
        longer.counts.groups +
        " groups of the same devices, " +
        longer.counts.primary_pass +
        " passed the initial screen. None of those six showed a later violation under the fixed threshold. One group lacked adequate coherence.</p>" +
        table(
          ["Peak location", "First record", "Other seed", "Windowed estimate"],
          [
            ["Rational", near.rational.primary[8], near.rational.repeat[8], near.rational.pooled[8]],
            ["Mixed", near.adaptive.primary[8], near.adaptive.repeat[8], near.adaptive.pooled[8]],
            ["Log gaps", near.gaps.primary[8], near.gaps.repeat[8], near.gaps.pooled[8]],
          ],
          [1, 2, 3],
        ) +
        "<p>Counts out of seven. After eight purchases, the selected frequency had to reach 95% of that recording’s largest usable impedance. Location transfer was weak. The windowed estimate reuses the other seed.</p>",
    );
    return split(a, b) + replication + controller + extras;
  }
  function setSection(id) {
    section = id;
    for (const btn of document.querySelectorAll("[data-section]"))
      pressed(btn, btn.dataset.section === id);
    html(
      "detail",
      {
        reason,
        repeats: repeatPanel,
        measurements,
        files,
        calibration: calibrationPanel,
        archive: recorded,
        results: studies,
      }[id](),
    );
  }

  function save(name, contents, mime = "application/json") {
    const a = document.createElement("a"),
      url = URL.createObjectURL(new Blob([contents], { type: mime }));
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function saveBundle() {
    if (!archive) return;
    const raw = atob(archive);
    save(
      "trace-" + d.input_id.slice(0, 12) + ".zip",
      Uint8Array.from(raw, (c) => c.charCodeAt(0)),
      "application/zip",
    );
  }
  function selectHz(h) {
    if (h < metric.lo || h > metric.hi) zoom = false;
    cursor = h;
    draw();
  }
  function inspect(event) {
    const rect = $("chart").getBoundingClientRect();
    const idx = metric.at(((event.clientX - rect.left) * metric.width) / Math.max(1, rect.width));
    if (cursor !== plot.axis[idx]) selectHz(plot.axis[idx]);
  }
  $("chart").addEventListener("pointermove", (e) => {
    if (e.pointerType !== "touch") inspect(e);
  });
  $("chart").addEventListener("click", inspect);
  $("chart").addEventListener("keydown", (event) => {
    const steps = {
      ArrowRight: 1,
      ArrowUp: 1,
      ArrowLeft: -1,
      ArrowDown: -1,
      Home: -Infinity,
      End: Infinity,
    };
    if (!Object.prototype.hasOwnProperty.call(steps, event.key)) return;
    event.preventDefault();
    const ids = metric.ids;
    const j = ids.indexOf(plot.axis.indexOf(cursor)) + steps[event.key] * (event.shiftKey ? 10 : 1);
    selectHz(plot.axis[ids[Math.max(0, Math.min(ids.length - 1, j))]]);
  });
  $("zoom").onclick = () => {
    zoom = true;
    cursor = plot.center;
    draw();
  };
  $("wide").onclick = () => {
    zoom = false;
    draw();
  };
  $("plan").onclick = (e) => {
    const b = e.target.closest("[data-hz]");
    if (b) selectHz(+b.dataset.hz);
  };
  $("run").onclick = () => {
    if (!board.simulation) {
      if (archive) return saveBundle();
      setSection(d.commands.length ? "files" : "measurements");
      $("sections").scrollIntoView({ block: "start" });
      return;
    }
    if (confirmed) {
      save("simulated.suite.json", board.simulation.regression);
      return;
    }
    if (simulation().some((r) => r.grade === "fail")) {
      confirmed = true;
      setSection("files");
      sheet();
      return;
    }
    if (ready()) {
      const pos = ready().hz;
      step++;
      sheet();
      selectHz(pos);
      if (section === "measurements") setSection(section);
      return;
    }
    setSection("measurements");
    $("sections").scrollIntoView({ block: "start" });
  };
  $("rewind").onclick = () => {
    step = 0;
    confirmed = false;
    sheet();
    selectHz(plot.center);
    setSection("reason");
  };
  for (const btn of document.querySelectorAll("[data-pick]")) {
    btn.onclick = () => choose(app.boards[+btn.dataset.pick], +btn.dataset.pick);
  }
  for (const btn of document.querySelectorAll("[data-section]")) {
    btn.onclick = () => setSection(btn.dataset.section);
  }
  function sample() {
    traceInput = null;
    $("deck").value = app.template["reference.cir"];
    $("csv").value = app.template["readings.csv"];
    $("upload").value = "";
    put("error", "");
    show("entry", true);
    show("save-deck", !submitted);
    show("save-csv", true);
  }
  function openInput(append = false) {
    submitted = append;
    put("input-title", append ? "Add a measurement" : "Start a new trace");
    put("error", "");
    show("entry", !append);
    show("update", append);
    show("picker", !append);
    show("sample", !append);
    show("localtip", !app.live);
    show("submit", app.live);
    show("save-deck", !append);
    show("save-csv", true);
    put("submit", append ? "Recompute plan" : "Solve trace");
    if (append) {
      $("more").value =
        "hz,recipe,real,imag,radius\n" + d.commands[0].hz + "," + d.commands[0].recipe + ",,,\n";
      put(
        "input-help",
        app.live
          ? "Fill in real, imaginary and calibrated radius. The prior observations are retained."
          : "Save this as next.csv. Run python3 -m tools.locate RESULT_FOLDER --append next.csv to create a new result.",
      );
    } else {
      sample();
      put(
        "input-help",
        app.live
          ? "Paste or load your circuit and readings. This local session has no instrument access. Save the result to keep it."
          : "Edit the example and save both files together. Run python3 -m tools.locate FOLDER from the project to solve them offline.",
      );
      document.querySelector("label[for=upload]").textContent = app.live
        ? "Load .cir and .csv files or a complete trace.json"
        : "Load .cir and .csv files to edit";
      $("upload").accept = app.live ? ".cir,.csv,.json" : ".cir,.csv";
    }
    input.showModal();
  }
  $("start").onclick = () => openInput(false);
  $("dismiss").onclick = () => input.close();
  $("reset").onclick = () => choose(app.boards[1], 1);
  $("sample").onclick = sample;
  $("upload").onchange = async () => {
    put("error", "");
    try {
      const chosen = Array.from($("upload").files);
      if (!chosen.length) return;
      if (chosen.length > 2 || chosen.some((f) => f.size > 256000))
        throw Error("Use a single trace or a deck and CSV, under 256 KB each.");
      const kinds = chosen.map((f) => f.name.split(".").pop().toLowerCase());
      if (kinds.includes("json")) {
        if (!app.live || chosen.length !== 1) throw Error("Use one trace.json with the local solver.");
        traceInput = await chosen[0].text();
        show("entry", false);
        show("save-deck", false);
        show("save-csv", false);
        return;
      }
      if (kinds.length !== 2 || !kinds.includes("cir") || !kinds.includes("csv"))
        throw Error("Select both files together to avoid mixing circuits.");
      const texts = await Promise.all(chosen.map((file) => file.text()));
      if (texts.some((t) => t.length > 64000))
        throw Error("The deck and CSV must each fit within 64 KB.");
      traceInput = null;
      $("deck").value = texts[kinds.indexOf("cir")];
      $("csv").value = texts[kinds.indexOf("csv")];
      show("entry", true);
      show("save-deck", true);
      show("save-csv", true);
    } catch (err) {
      put("error", err.message);
    }
  };
  $("save-deck").onclick = () => save("reference.cir", $("deck").value, "text/plain");
  $("save-csv").onclick = () =>
    save(submitted ? "next.csv" : "readings.csv", $(submitted ? "more" : "csv").value, "text/csv");
  $("submit").onclick = async () => {
    if (!app.live || $("submit").disabled) return;
    const payload = submitted
      ? { trace: board.files["trace.json"], more: $("more").value }
      : traceInput !== null
        ? { trace: traceInput }
        : { deck: $("deck").value, csv: $("csv").value };
    $("submit").disabled = true;
    $("dismiss").disabled = true;
    put("submit", "Solving…");
    put("error", "");
    try {
      const response = await fetch("/solve", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Nullbench": "trace" },
        body: JSON.stringify(payload),
        credentials: "omit",
      });
      const raw = await response.text();
      if (!response.ok) throw Error(response.status === 422 ? JSON.parse(raw).error : raw);
      const result = JSON.parse(raw);
      choose(result.board, -1, result.archive);
      input.close();
      $("headline").scrollIntoView({ block: "center" });
    } catch (e) {
      put("error", e.message);
    } finally {
      $("submit").disabled = false;
      $("dismiss").disabled = false;
      put("submit", submitted ? "Recompute plan" : "Solve trace");
    }
  };
  input.addEventListener("cancel", (e) => {
    if ($("submit").disabled) e.preventDefault();
  });
  $("detail").onchange = (e) => {
    if (e.target.id === "unit") caseIndex = Number(e.target.value);
    else if (e.target.id === "method") policyKey = e.target.value;
    else return;
    turn = 0;
    setSection("archive");
    $(e.target.id)?.focus();
  };
  $("detail").onclick = (event) => {
    const b = event.target.closest("button");
    if (!b) return;
    if (b.dataset.job === "reveal" || b.dataset.job === "begin") {
      turn =
        b.dataset.job === "reveal"
          ? Math.min(turn + 1, app.study.archived[caseIndex].series[policyKey].length)
          : 0;
      setSection("archive");
      return;
    }
    if (b.dataset.job === "single" || b.dataset.job === "sequence") {
      choose(app.repairs[b.dataset.job]);
      $("headline").scrollIntoView({ block: "center" });
      return;
    }
    if (b.dataset.job === "calibrate" && app.live) computeCal(b);
    if (b.dataset.job === "save-cal" && board.calibration)
      save("calibration.json", board.calibration.receipt);
    const name = b.dataset.file;
    if (name && Object.prototype.hasOwnProperty.call(board.files, name)) save(name, board.files[name]);
    if (b.dataset.job === "append") openInput(true);
    if (b.dataset.job === "archive") saveBundle();
    if (b.dataset.job === "suite" && confirmed)
      save("simulated.suite.json", board.simulation.regression);
    if (b.dataset.job === "sim-case" && confirmed)
      save("simulated-case.json", board.simulation.case_text);
  };
  window.addEventListener("resize", () => draw());
  const start = app.demo ? 1 : 0;
  choose(app.boards[start], start);
})();
