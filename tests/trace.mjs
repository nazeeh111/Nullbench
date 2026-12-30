// Run the actual standalone script with inert DOM and file doubles.
// No device, browser launch, network, remote fonts or extra dependencies.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const file = process.argv[2] || "build/trace-demo/Trace.html";
const page = fs.readFileSync(file, "utf8");
const src = page.match(/<script>([\s\S]+)<\/script>/)[1];
const data = page.match(/<script id="payload" type="application\/json">([\s\S]+?)<\/script>/)[1];
const input = JSON.parse(data);
const capture = process.argv[3];
assert.equal(page.match(/<script/g).length, 2);
assert.ok(!page.includes("{{"));
assert.ok(page.includes("form-action 'none'"));
assert.ok(!/<(?:script|link|img)\s[^>]*(?:src|href)=/i.test(page));
assert.ok(page.includes(input.live ? "connect-src 'self'" : "connect-src 'none'"));
assert.equal(input.boards.length, input.demo ? 3 : 1);
const dom = new Map();
const downloads = new Map();
let width = 834;
class Node {
  constructor(id) {
    this.id = id;
    this.innerHTML = "";
    this.textContent = "";
    this.value = "";
    this.hidden = false;
    this.dataset = {};
    this.handlers = {};
    this.attrs = {};
  }
  setAttribute(k, v) {
    this.attrs[k] = v;
  }
  getBoundingClientRect() {
    return { width, left: 0 };
  }
  addEventListener(k, fn) {
    this.handlers[k] = fn;
  }
  showModal() {
    this.open = true;
  }
  close() {
    this.open = false;
  }
  scrollIntoView() {}
  appendChild() {}
  remove() {}
  click() {
    if (this.download) downloads.set(this.download, this.href);
    else this.onclick?.();
  }
}
for (const [_, id] of page.matchAll(/\sid="([^"]+)"/g)) {
  assert.ok(!dom.has(id));
  dom.set(id, new Node(id));
}
function get(id) {
  assert.ok(dom.has(id), "unknown id " + id);
  return dom.get(id);
}
const sections = [...page.matchAll(/data-section="([^"]+)"/g)].map((match) =>
  Object.assign(new Node(), { dataset: { section: match[1] } }),
);
const picks = [0, 1, 2].map((p) => Object.assign(new Node(), { dataset: { pick: p } }));
const window = new Node();
const label = new Node();
get("payload").textContent = data;
const document = {
  getElementById: get,
  body: new Node("body"),
  createElement(tag) {
    assert.equal(tag, "a");
    return new Node();
  },
  querySelector(sel) {
    assert.equal(sel, "label[for=upload]");
    return label;
  },
  querySelectorAll(selector) {
    return { "[data-section]": sections, "[data-pick]": picks, "[data-hz]": [] }[selector] || [];
  },
};
const context = {
  document,
  window,
  Blob,
  URL: { createObjectURL: (x) => x, revokeObjectURL() {} },
  setTimeout: (fn) => fn(),
  atob,
  fetch: async () => {
    throw Error("Unexpected request");
  },
};
vm.runInNewContext(src, context, { filename: "trace.js", timeout: 9000 });
function savePlot(key) {
  const svg = get("chart").innerHTML;
  assert.ok(svg.startsWith("<svg"));
  assert.ok(svg.includes('viewBox="0 0 ' + width + " "));
  assert.ok(!/undefined|NaN|[Ii]nfinity|<script|onload=/.test(svg));
  if (capture) fs.writeFileSync(path.join(capture, key + "-" + width + ".svg"), svg);
}
function section(key) {
  sections.find((b) => b.dataset.section === key).click();
  const text = get("detail").innerHTML;
  assert.ok(text.length > 110);
  assert.ok(!/NaN|undefined|<script|<img/.test(text), "bad content on " + key);
  return text;
}
function action(dataset) {
  get("detail").onclick({ target: { closest: () => ({ dataset }) } });
}
function key(name) {
  get("chart").handlers.keydown({ key: name, preventDefault() {} });
}
for (width of [834, 555, 318, 249]) {
  window.handlers.resize();
  savePlot("primary");
  const span = get("window").textContent;
  get("wide").click();
  savePlot("all");
  key("Home");
  assert.equal(get("chart").attrs["aria-valuenow"], get("chart").attrs["aria-valuemin"]);
  key("End");
  assert.equal(get("chart").attrs["aria-valuenow"], get("chart").attrs["aria-valuemax"]);
  key("ArrowLeft");
  get("chart").handlers.pointermove({ clientX: width / 2, pointerType: "mouse" });
  get("zoom").click();
  assert.equal(get("window").textContent, span);
}
for (const name of ["reason", "measurements", "files", "results"]) section(name);
get("start").click();
assert.ok(get("input").open);
get("save-deck").click();
get("save-csv").click();
for (const [name, content] of Object.entries(input.template))
  assert.equal(await downloads.get(name).text(), content);
get("dismiss").click();
assert.ok(!get("input").open);
assert.ok(section("archive").includes("Impedance measurements"));
action({ job: "reveal" });
action({ job: "reveal" });
assert.match(get("detail").innerHTML, /2 of 2 repeats/);
action({ job: "begin" });
assert.ok(!get("detail").innerHTML.includes("2 of 2 repeats"));
if (input.demo) {
  assert.match(section("repeats"), /marginal/);
  action({ job: "single" });
  assert.match(get("headline").textContent, /miss on repeat/);
  assert.match(get("detail").innerHTML, /13,779/);
  assert.match(get("plan").innerHTML, /218.394 ms/);
  action({ file: "repeat.json" });
  assert.equal(JSON.parse(await downloads.get("repeat.json").text()).single.observed.hz, 13595);
  action({ job: "sequence" });
  assert.match(get("detail").innerHTML, /No single repeat/);
  assert.match(get("plan").innerHTML, /367.209 ms/);
  assert.ok(get("precision").hidden);
  action({ file: "repeat.suite.json" });
  assert.equal(JSON.parse(await downloads.get("repeat.suite.json").text()).added.length, 3);
  get("reset").click();
  assert.match(section("calibration"), /19,291/);
  action({ job: "save-cal" });
  const cal = JSON.parse(await downloads.get("calibration.json").text());
  assert.deepEqual(cal.best.indices, [6]);
  assert.ok(get("headline").textContent.startsWith("Two"));
  assert.match(get("plan").innerHTML, /178.428 ms/);
  assert.match(section("reason"), /price witnesses/);
  get("run").click();
  assert.match(get("verdict").innerHTML, /overlaps/);
  assert.match(section("measurements"), /0.9239/);
  get("run").click();
  assert.match(get("verdict").innerHTML, /Simulated failure/);
  assert.match(get("plan").innerHTML, /0.6731/);
  width = 815;
  window.handlers.resize();
  savePlot("two");
  get("run").click();
  assert.match(get("verdict").innerHTML, /Regression replayed/);
  get("run").click();
  action({ job: "sim-case" });
  const suite = JSON.parse(await downloads.get("simulated.suite.json").text());
  const pilot = JSON.parse(await downloads.get("simulated-case.json").text());
  assert.ok(pilot.builds.hidden);
  assert.equal(suite.legacy.length + suite.added.length, 9);
  assert.deepEqual(suite.added.at(-1), { hz: 15886, recipe: "quick" });
  assert.ok(!suite.added.some((x) => x.hz === 16000));
  for (const name of ["simulated-case.json", "simulated.suite.json"])
    if (capture) fs.writeFileSync(path.join(capture, name), await downloads.get(name).text());
  get("rewind").click();
  assert.ok(!get("plan").innerHTML.includes("0.6731"));
  picks[0].click();
  assert.match(get("plan").innerHTML, /89.217 ms/);
  get("run").click();
  savePlot("precise");
  assert.match(get("verdict").innerHTML, /Simulated failure/);
  picks[2].click();
  assert.match(get("headline").textContent, /One more reading/);
  assert.match(section("reason"), /no unused setting/);
  const open = JSON.parse(input.boards[2].files["proof.json"]);
  assert.equal(open.nominal_compatible, false);
  assert.equal(open.fixed.status, "impossible");
  get("run").click();
  savePlot("broad");
  assert.match(get("verdict").innerHTML, /passes/);
  picks[1].click();
} else {
  assert.ok(get("precision").hidden);
  assert.equal(input.boards[0].simulation, undefined);
  assert.ok(!get("run").innerHTML.includes("Simulate"));
  get("run").click();
}
const files = input.boards[input.demo ? 1 : 0].files;
for (const [file, text] of Object.entries(files)) {
  action({ file });
  assert.equal(await downloads.get(file).text(), text);
  if (capture && file === "trace.json")
    fs.writeFileSync(path.join(capture, "downloaded-trace.json"), text);
}
if (input.live && process.argv[4]) {
  const live = JSON.parse(fs.readFileSync(process.argv[4], "utf8"));
  const expectedZip = JSON.parse(live[2].reply).archive;
  const more = live[2].body.more;
  const requests = [];
  context.fetch = async (path, config) => {
    const stored = live.shift();
    requests.push(config);
    assert.equal(path, "/solve");
    assert.equal(config.method, "POST");
    assert.equal(config.credentials, "omit");
    assert.equal(config.headers["X-Nullbench"], "trace");
    assert.deepEqual(JSON.parse(config.body), stored.body);
    return {
      ok: stored.status === 200,
      status: stored.status,
      text: async () => stored.reply,
      json: async () => JSON.parse(stored.reply),
    };
  };
  get("start").click();
  assert.equal(get("submit").hidden, false);
  await get("submit").onclick();
  assert.equal(get("input").open, false, get("error").textContent);
  assert.equal(get("reset").hidden, false);
  assert.match(get("plan").innerHTML, /178.428/);
  assert.match(section("calibration"), /Compare subsets/);
  dom.set("goal", Object.assign(new Node(), { value: "0.00025" }));
  action({ job: "calibrate" });
  await new Promise((resolve) => setImmediate(resolve));
  assert.match(get("detail").innerHTML, /19,291/);
  section("measurements");
  action({ job: "append" });
  assert.equal(get("input").open, true);
  assert.ok(get("more").value.includes("16000,quick"));
  get("more").value = more;
  await get("submit").onclick();
  assert.equal(get("input").open, false, get("error").textContent);
  assert.equal(get("nreads").textContent, 9);
  get("run").click();
  const zip = [...downloads.entries()].find(([k]) => k.endsWith(".zip"));
  assert.ok(zip);
  assert.equal(Buffer.from(await zip[1].arrayBuffer()).toString("base64"), expectedZip);
  get("start").click();
  get("deck").value = "invalid";
  await get("submit").onclick();
  assert.equal(get("input").open, true);
  assert.ok(get("error").textContent);
  assert.equal(requests.length, 4);
  assert.equal(live.length, 0);
}
console.log(
  "Trace interactions verified across four widths,",
  Object.keys(files).length,
  "unchanged JSON downloads,",
  input.demo ? "three radii" : "case mode",
);
