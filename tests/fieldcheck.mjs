// Run the exact embedded program with inert DOM stand-ins. Does not test CSS layout.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
const file = process.argv[2] || "build/fieldcheck/Fieldcheck.html";
const capture = process.argv[3];
const page = fs.readFileSync(file, "utf8"),
  payload = page.match(
    /<script id="payload" type="application\/json">([\s\S]+?)<\/script>/,
  )[1];
const app = page.match(/<script>([\s\S]+?)<\/script>/)[1];
assert.equal(page.match(/<script/g).length, 2);
assert.ok(!page.includes("{{") && page.includes("connect-src 'none'"));
assert.ok(!/<(?:img|script|link)\s[^>]*(?:src|href)=/i.test(page));
const data = JSON.parse(payload);
const dom = new Map(),
  saved = new Map();
class Element {
  constructor(id) {
    this.id = id;
    this.textContent = "";
    this.value = "";
    this.content = "";
    this.dataset = {};
    this.attrs = {};
    this.handlers = {};
    this.nodes = new Map();
  }
  get innerHTML() {
    return this.content;
  }
  set innerHTML(v) {
    this.content = v;
    if (this.id === "work") register(v, true);
  }
  setAttribute(k, v) {
    this.attrs[k] = v;
  }
  removeAttribute(k) {
    delete this.attrs[k];
  }
  addEventListener(k, fn) {
    this.handlers[k] = fn;
  }
  closest(what) {
    if (what === "figure") return dom.get("work").querySelector(what);
    return this;
  }
  querySelector(name) {
    if (!this.nodes.has(name)) {
      const tag = new Element("shadow");
      const txt =
        name === ".scroll"
          ? this.content
          : this.content.match(
              new RegExp("<" + name + "[^>]*>([\\s\\S]+?)</" + name + ">"),
            )?.[1] || "";
      tag.content = txt;
      tag.textContent = txt;
      this.nodes.set(name, tag);
    }
    return this.nodes.get(name);
  }
  replaceWith(elt) {
    this.content = elt.content;
  }
  appendChild() {}
  remove() {}
  click() {
    if (this.download) saved.set(this.download, this.href);
    else this.handlers.click?.({ target: this });
  }
  focus() {
    document.activeElement = this;
  }
}
const get = (id) => dom.get(id);
function register(s, replace) {
  if (replace) for (const [id, obj] of dom) if (obj.dynamic) dom.delete(id);
  for (const [tag, id] of s.matchAll(/<[^<]+?\sid="([^"]+)"[^>]*>/g)) {
    assert.ok(!dom.has(id), "duplicate id " + id);
    const el = new Element(id);
    el.dynamic = replace;
    el.value = tag.match(/\svalue="([^"]*)"/)?.[1] || "";
    for (const [, k, v] of tag.matchAll(/\sdata-(\w+)="([^"]+)"/g))
      el.dataset[k] = v;
    dom.set(id, el);
  }
}
register(page.slice(0, page.indexOf("<script id=")), false);
dom.set("payload", new Element("payload"));
get("payload").textContent = payload;
const document = {
  getElementById: get,
  createElement: (n) => new Element(n),
  body: new Element("body"),
  activeElement: null,
};
const window = new Element("");
window.innerWidth = 1300;
window.scrollTo = () => {};
const ctx = vm.createContext({
  document,
  window,
  URL: { createObjectURL: (b) => b.raw, revokeObjectURL: () => {} },
  Blob: class {
    constructor(items) {
      this.raw = items[0];
    }
  },
  setTimeout: (f) => f(),
});
vm.runInContext(app, ctx, { filename: file, timeout: 12000 });
const run = (code) => vm.runInContext(code, ctx, { timeout: 7000 });
const html = () => get("work").innerHTML;
const call = (id, host = "work", event = "click", v) => {
  const el = get(id);
  assert.ok(el, "missing " + id);
  if (v !== undefined) el.value = String(v);
  return get(host).handlers[event]({ target: el });
};
function inspect() {
  const body = html();
  assert.ok(
    !/undefined|Infinity|NaN|<script|\[object Object\]/.test(body),
    "invalid output",
  );
  for (const [, a] of body.matchAll(/<label[^>]* for="([^"]+)"/g))
    assert.ok(dom.has(a), "unbound field " + a);
  for (const [, w, h, content] of body.matchAll(
    /<svg viewBox="0 0 (\d+) (\d+)"[^>]*>([\s\S]*?)<\/svg>/g,
  )) {
    assert.ok(content.includes("<title>"));
    for (const [, x] of content.matchAll(/(?:x1|x2|cx)="([-\d.]+)"/g))
      assert.ok(+x <= +w + 1 && +x >= -1, "x outside plot " + x);
    for (const [, y] of content.matchAll(/(?:y1|y2|cy)="([-\d.]+)"/g))
      assert.ok(+y <= +h + 1 && +y >= -1, "y outside plot " + y);
  }
}
const tab = (id) => {
  call(id, "navigation");
  inspect();
};
const change = async (id, value) => {
  await call(id, "work", "change", value);
  inspect();
};
function chart(tag, index = 0) {
  inspect();
  const value = html().match(/<svg [\s\S]*?<\/svg>/g)?.[index];
  assert.ok(value, "missing chart " + tag);
  if (capture)
    fs.writeFileSync(
      path.join(capture, tag + "-" + window.innerWidth + ".svg"),
      value,
    );
}
for (const width of [1300, 375]) {
  window.innerWidth = width;
  window.handlers.resize();
  tab("link");
  call("decoderoriginal");
  chart("link");
  assert.ok(html().includes("246") && html().includes("83.5 mV"));
  for (const [k, r] of [
    [0, 3.666],
    [120, 4.741],
    [238, 5.711],
    [255, 3.335],
  ]) {
    await change("erase", k);
    assert.ok(html().includes("≥ " + r.toFixed(3)));
  }
  await change("erase", "none");
  call("useDecoder");
  chart("repair");
  for (const [k, good] of [
    [0, 256],
    [1, 256],
    [2, 249],
    [3, 237],
  ]) {
    await change("guard", k);
    assert.ok(html().includes(good + " <span>of 256"));
  }
  call("downloadCpp");
  call("saveRegression");
  call("seeAnalog");
  assert.equal(saved.get("field_decoder.cpp"), data.decoder);
  assert.deepEqual(
    JSON.parse(saved.get("acceptance.json")).additions,
    [120, 238],
  );
  tab("gate");
  call("scan0");
  call("patternplan");
  await change("envelope", 1);
  chart("hold");
  assert.match(html(), /Lane 15 switched both before and after/);
  assert.match(html(), /one sample of jitter/);
  assert.match(html(), /5–15 <span>samples of movement/);
  get("buyByte").focus();
  call("buyByte");
  chart("resolved");
  assert.equal(get("buyByte"), document.activeElement);
  assert.match(html(), /6–14 <span>samples of movement/);
  assert.match(html(), /All 48 starting offsets/);
  assert.match(html(), /Lane 15 · byte 6 · setting 0/);
  call("buyByte");
  assert.match(html(), /5–15 <span>samples of movement/);
  chart("gates", 1);
  chart("words", 2);
  assert.ok(
    html().includes("6 <span>of 8 returns switching") &&
      html().includes("12,800 of 12,800"),
  );
  call("scan1");
  inspect();
  assert.ok(html().includes("14–24 samples of motion on return 9"));
  assert.ok(
    html().includes("5 <span>of 8 returns switching") &&
      html().includes("No paired count"),
  );
  call("scan2");
  inspect();
  assert.ok(html().includes("8 <span>of 8 returns switching"));
  assert.match(html(), /Activity remains detectable/);
  call("patterntrimmed");
  chart("collision", 2);
  assert.match(html(), /A live signal can look constant/);
  await change("drop", "1");
  assert.match(html(), /Activity remains detectable/);
  call("patternadjacent");
  assert.equal(run("state.drop"), "auto");
  assert.match(html(), /A live signal can look constant/);
  call("patternplan");
  for (const [i, law] of data.gates.first.theorem.envelopes.entries()) {
    await change("envelope", i);
    const q = run(
      'gateProbe(lab.gates.first.plan.offsets,"auto",state.envelope)',
    );
    assert.equal(q.distance, law.distance);
    assert.equal(q.trials, 4 * law.strings);
    assert.equal(q.bits.length, 40);
    const kept = q.kept.map((k) => q.bits.slice(8 * k, 8 * k + 8)).join("");
    assert.equal(
      Math.min(kept.split("0").length - 1, kept.split("1").length - 1),
      q.distance,
    );
    for (const run of q.bits.match(/0+|1+/g).slice(1, -1))
      assert.ok(run.length >= law.short && run.length <= law.long);
    for (const j of data.gates.first.plan.offsets) {
      await change("drop", j);
      assert.ok(html().includes("Byte " + j + " lost"));
    }
    await change("drop", "auto");
  }
  call("saveGate");
  call("saveGateStudy");
  assert.deepEqual(
    JSON.parse(saved.get("gate-plan.json")),
    data.gates.first.plan,
  );
  assert.deepEqual(JSON.parse(saved.get("gate-evidence.json")), data.gates);
  tab("two");
  await change("unit", "CA2");
  call("rulefast");
  chart("alert");
  chart("pairs", 1);
  call("reveal");
  assert.match(html(), /3,117.8 mAh/);
  assert.ok(html().includes("Confirmed"));
  call("switchPair");
  call("reveal");
  assert.ok(html().includes("Early alert"));
  for (const item of data.report.impedance.cases) {
    await change("unit", item.cell);
    for (const rule of ["fast", "separation"]) {
      call("rule" + rule);
      inspect();
      call("reveal");
      inspect();
      assert.ok(
        html().includes(
          item.rules[rule].at === null
            ? "No alert"
            : "Visit " + item.rules[rule].at,
        ),
      );
    }
  }
  call("tryCold");
  assert.ok(html().includes("−10 °C"));
  tab("charge");
  await change("cell", "B0006");
  await change("block", 127);
  chart("budget");
  await change("mask", 1);
  call("saveRetro");
  const name = "shared-B0006-127.json";
  assert.equal(JSON.parse(saved.get(name)).offsets.length, 28);
  if (capture) fs.writeFileSync(path.join(capture, name), saved.get(name));
  await change("mask", 2);
  call("saveRetro");
  assert.equal(JSON.parse(saved.get(name)).offsets.length, 0);
  await change("mask", 1);
  assert.ok(html().includes("1.399973"));
  call("shorter");
  assert.ok(html().includes("1.400160") && html().includes("Inconclusive"));
  call("minimum");
  call("getMask");
  assert.equal(JSON.parse(saved.get("B0006-127.json")).indices.length, 27);
  if (capture)
    fs.writeFileSync(
      path.join(capture, "one.json"),
      saved.get("B0006-127.json"),
    );
  call("purchase", "work", "input", 48);
  assert.equal(run("state.at"), 48);
  call("allSamples");
  assert.ok(html().includes("251 of 251"));
  for (const item of data.cells) {
    await change("cell", item.unit);
    for (const test of item.trials.filter((x) => x.curve)) {
      await change("block", test.first);
      call("getMask");
      const p = JSON.parse(saved.get(item.unit + "-" + test.first + ".json"));
      assert.equal(p.minimum, test.readings[0].minimum);
      assert.equal(p.armed, false);
    }
  }
  tab("shaft");
  call("rigstream");
  chart("history");
  call("axesShortcut");
  chart("aperture");
  call("swapAxes");
  assert.ok(html().includes("Sensor disagreement"));
  call("swapAxes");
  assert.ok(html().includes("Both sensors agree"));
  await change("position", 1);
  call("rigmotor");
  assert.ok(html().includes("KB23"));
  tab("game");
  chart("agents");
  call("exportGame");
  for (let j = 0; j < data.report.calendar.deadlines.length; j++) {
    call("limit", "work", "input", j);
    assert.equal(run("state.deadline"), j);
  }
  call("go0");
  inspect();
  assert.equal(run("state.unit"), "CA2");
  tab("local");
  call("try");
  call("confirm");
  assert.match(get("grade").textContent, /shortfall/);
  const backup = get("signal").value;
  get("signal").value += "DEMO,0,10000,0.3\n";
  call("analyze");
  assert.match(get("prediction").textContent, /Repeated/);
  assert.equal(get("grade").textContent, "");
  get("signal").value = backup;
  get("assay").value = get("assay").value.replace(",D10,", ",D9,");
  call("confirm");
  assert.match(get("grade").textContent, /distinct/);
  get("signalFile").files = [{ size: 9 * 1024 * 1024 }];
  await change("signalFile", "file");
  assert.match(get("prediction").textContent, /8 MiB/);
  call("getSettings");
  call("getAssay");
  call("getInput");
  get("plans").click();
  get("details").click();
  assert.equal(
    JSON.parse(saved.get("replication.json")).converter.initial.direct_misses,
    246,
  );
  get("evidence").click();
  assert.equal(JSON.parse(saved.get("experiments.json")).armed, false);
  assert.equal(saved.get("field-report.json"), data.report_text);
  assert.equal(saved.get("signal.csv"), data.fixture["signal.csv"]);
}
assert.equal(run('scale("0.25",1)'), 2n);
assert.equal(run('scale("-3.5",0)'), -4n);
assert.throws(() => run('scale("Infinity",0)'));
assert.throws(() => run('scale("10000.00001",3,true)'));
if (process.argv[4]) {
  const cases = JSON.parse(fs.readFileSync(process.argv[4], "utf8"));
  for (const r of cases) {
    ctx.input = r.signal;
    const result = run("predictCsv(input)");
    assert.equal(result.at, r.at);
    if (r.at !== null) {
      ctx.assay = r.assay;
      assert.equal(run("judgeCsv(predictCsv(input),assay).status"), r.status);
    }
  }
  console.log("Source CSV imports", cases.length);
}
console.log(
  "Fieldcheck program verified at both plot widths across 15 histories, 21 cells, 253 sample plans and 9 sensor rechecks.",
);
