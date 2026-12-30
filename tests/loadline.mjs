// Exercise the exact inline script and verify generated plots and exported objects.
// A tiny inert DOM double keeps this free of browser or network dependencies.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const file = process.argv[2] || "build/loadline/Loadline.html";
const capture = process.argv[3];
const page = fs.readFileSync(file, "utf8");
assert.equal(page.match(/<script/g).length, 2);
const script = page.match(/<script>([\s\S]+)<\/script>/)[1];
const payload = page.match(/<script id="payload" type="application\/json">([\s\S]+?)<\/script>/)[1];
const data = JSON.parse(payload);
assert.ok(!page.includes("{{"));
assert.ok(page.includes("connect-src 'none'") && page.includes("form-action 'none'"));
assert.ok(!/<(?:script|link|img)\s[^>]*(?:src|href)=/i.test(page));
assert.equal(data.format, "nullbench-load-lab/1");

let width = 780;
const dom = new Map(),
  downloads = new Map();
class Element {
  constructor(id) {
    this.id = id;
    this.innerHTML = this.textContent = this.value = "";
    this.attrs = {};
    this.handlers = {};
    this.hidden = false;
    this.disabled = false;
    this.dataset = {};
  }
  setAttribute(k, v) {
    this.attrs[k] = v;
  }
  addEventListener(k, fn) {
    this.handlers[k] = fn;
  }
  getBoundingClientRect() {
    return { width, left: 0 };
  }
  click() {
    if (this.download) downloads.set(this.download, this.href);
    else if (!this.disabled) this.handlers.click?.({ target: this });
  }
  appendChild() {}
  remove() {}
}
for (const [tag, id] of page.matchAll(/<[^<]+?\sid="([^"]+)"[^>]*>/g)) {
  assert.ok(!dom.has(id), "repeated id " + id);
  const e = new Element(id);
  e.hidden = tag.includes(" hidden");
  const match = tag.match(/\svalue="([^"]+)"/);
  if (match) e.value = match[1];
  dom.set(id, e);
}
const get = (id) => {
  assert.ok(dom.has(id), "unknown element " + id);
  return dom.get(id);
};
const window = new Element("window");
window.scrollTo = () => {};
get("payload").textContent = payload;
get("rfLimit").value = "10000";
const document = {
  getElementById: get,
  body: new Element("body"),
  createElement: (k) => new Element(k),
};
const ctx = {
  window,
  document,
  setTimeout: (fn) => fn(),
  Blob: class {
    constructor(items) {
      this.data = JSON.parse(items[0]);
    }
  },
  URL: { createObjectURL: (item) => item.data, revokeObjectURL: () => {} },
};
vm.runInNewContext(script, ctx, { filename: file, timeout: 5000 });
const click = (...ids) => ids.forEach((id) => get(id).click());
function assertChart(id, label) {
  const s = get(id).innerHTML;
  assert.ok(/<svg .*<[/]svg>/.test(s), id + " missing SVG");
  assert.ok(!/NaN|Infinity|undefined|<script/.test(s), "invalid " + id);
  if (capture && label) {
    const chart = s.replaceAll('style="font:12px monospace"', 'font-size="12" font-family="monospace"');
    fs.writeFileSync(path.join(capture, label + "-" + width + ".svg"), chart);
  }
}
function inspect() {
  for (const [id, item] of dom) {
    if (id === "payload") continue;
    assert.ok(
      !/NaN|Infinity|undefined|\[object Object\]/.test(item.innerHTML + item.textContent),
      "bad value " + id,
    );
  }
}
if (data.labs.local) {
  const v = data.labs.local;
  if (v.window.action && v.window.intervals.length > 0) {
    assertChart("loadPlot", "local");
    click("edge", "miss", "best");
    inspect();
  }
  click("tabBench", "savePlan", "exportRecord");
  assert.deepEqual(downloads.get("load-record.json"), v);
  if (v.program) assert.deepEqual(downloads.get("load-program.json"), v.program);
  else assert.equal(downloads.has("load-program.json"), false);
  assert.ok(get("tabRF").hidden && get("tabDrift").hidden);
  console.log(v.unit, v.status, "offline local report OK");
} else {
  assert.equal(get("iqView").hidden, false);
  assert.equal(get("iqNumber").textContent, "≥ 2.8797%");
  assert.equal(get("iqState").textContent, "Fail");
  for (width of [780, 522, 296]) {
    click("fixed", "chosenMHz");
    assertChart("iqPlot", "iq");
    assertChart("projection", "projection");
    click("anyPhase", "powerBoundary", "powerSave");
    assert.equal(get("powerRadius").textContent, "±0.6699%");
    assert.ok(get("powerDecision").textContent.includes("No fixed gain"));
    assert.deepEqual(downloads.get("power-test.json").mhz, [1200, 1512]);
    assertChart("projection", "phaseFree");
    get("powerError").value = "6700";
    get("powerError").handlers.input();
    assert.ok(get("powerDecision").textContent.includes("Inconclusive"));
    get("powerError").value = "2000";
    click("complex");
    assert.ok(get("iqReadout").textContent.includes("1,512"));
    click("minMHz");
    assert.ok(get("iqReadout").textContent.includes("1,200"));
    click("curve");
    assert.ok(get("repairScore").textContent.startsWith("546 of 601"));
    assert.ok(get("repairNote").textContent.includes("8 fail and 47"));
    click("digital", "getTrim", "getIQ", "iqExport");
    assertChart("iqPlot", "corrected");
    assert.equal(get("iqNumber").textContent, "≤ 0.9853%");
    assert.equal(downloads.get("iq-bands-repeat.json").bands.length, 5);
    assert.deepEqual(downloads.get("iq-suite.json").added_mhz, [1512]);
    assert.deepEqual(downloads.get("iq-transfer.json"), data.iq);
    click("compareSources", "curve");
    assert.ok(get("repairScore").textContent.startsWith("601 of 601"));
    click("fixed", "chosenMHz");
    assertChart("iqPlot", "manufacturer");
    click("compareSources");
    inspect();
  }
  click("tabDrift");
  assert.equal(get("driftView").hidden, false);
  assert.equal(data.sensor.sweep.drift.protected, 801);
  assert.equal(data.cover.independent_price, 869892);
  assert.equal(get("status").textContent, "Proved rejection");
  assert.equal(get("minimum").textContent, "75.44%");
  click("moveDrift");
  assert.equal(get("status").textContent, "Can escape");
  assert.equal(get("minimum").textContent, "86.36%");
  click("moveDrift");
  assert.equal(get("status").textContent, "Proved rejection");
  assert.equal(get("time").textContent, "869.892 ms");
  assert.equal(get("minimum").textContent, "73.18%");
  // Sweep the slider at the same positions as Python, independent JS circuit evaluations.
  for (const [key, control] of [
    ["direct", "single"],
    ["drift", "multiple"],
  ]) {
    click(control);
    let count = 0;
    for (let j = -400; j <= 400; j++) {
      get("delta").value = String(j);
      get("delta").handlers.input();
      if (get("status").textContent !== "Can escape") count++;
      if (key === "drift") assert.equal(get("status").textContent, "Proved rejection");
    }
    assert.equal(count, data.sensor.sweep[key].protected);
  }
  for (width of [780, 522, 296]) {
    click("tabDrift", "zero", "multiple");
    assertChart("response", "response");
    assertChart("coverage", "coverage");
    get("delta").value = "400";
    get("delta").handlers.input();
    assertChart("response", "shift");
    click("tabLoad", "best");
    assertChart("loadPlot", "load");
    assert.ok(get("rband").textContent.includes("2,650"));
    assert.equal(get("rval").textContent, "2,400 Ω");
    click("edge");
    assert.equal(get("rval").textContent, "2,650 Ω");
    click("miss", "downloadProof");
    assert.equal(get("rval").textContent, "2,651 Ω");
    assert.ok(get("witness").textContent.includes("83.600%"));
    assert.deepEqual(downloads.get("load-proof.json"), data.labs.divider.evidence);
    get("recipe").value = "1";
    get("recipe").handlers.change();
    click("miss");
    assert.ok(get("witness").textContent.includes("2,947"));
    get("offers").handlers.click({ target: { dataset: { row: "0", r: "1200" } } });
    assert.ok(get("rjudgment").textContent.includes("Control"));
    click("inject");
    assert.ok(get("closure").textContent.includes("hold"));
    click("inject");
    assert.equal(get("closure").textContent, "A joint fit was found.");
    click("tabRF");
    for (const k of [5000, 10000, 25000]) {
      get("rfLimit").value = String(k);
      get("rfLimit").handlers.change();
      const r = data.rf.injection_on_measurements[k];
      assert.equal(get("rfMatrix").innerHTML.match(/<rect /g).length, r.trials * 2);
      assert.ok(get("rfSuccess").textContent.includes(r.identified));
      assertChart("rfFit", k === 10000 ? "rf" : null);
    }
    click("rfDownload");
    assert.deepEqual(downloads.get("calibration.json"), data.rf);
    click("tabDrift", "showProof", "replay", "savePlan", "saveIndex", "schedule");
    assert.ok(!get("replayed").hidden);
    assert.deepEqual(downloads.get("load-program.json"), data.labs.resonance.program);
    assert.equal(downloads.get("load-program.json").armed, false);
    assert.equal(downloads.get("index.json").frames.length, 12);
    assert.equal(downloads.get("drift-schedule.json").programs.length, 2);
    click("tabDrift", "jumpDouble");
    assert.equal(get("cases").value, "double");
    assert.ok(get("recordText").textContent.includes("Four new readings"));
    get("cases").value = "unstable";
    get("cases").handlers.change();
    assert.ok(get("savePlan").disabled && get("saveIndex").disabled);
    inspect();
    window.handlers.resize();
  }
  console.log(
    "1,602 shifts, 3 layout widths, load counterexamples, RF injections, record playback and disarmed downloads OK",
  );
}
