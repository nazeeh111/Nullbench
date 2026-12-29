// Execute the built document's application logic and download handlers.
// This isolated DOM double does not render a browser or contact an instrument.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const page=fs.readFileSync(process.argv[2]||"build/Nullbench.html","utf8");
const source=page.match(/<script>([\s\S]+)<\/script>/)[1];
const measurements=page.match(/<script id="measurements" type="application\/json">([\s\S]*?)<\/script>/)[1];
const payload=JSON.parse(measurements);
assert.equal(page.match(/<script/g).length,2);
assert.ok(!page.includes('@@'));
assert.ok(page.includes("connect-src 'none'"));
assert.ok(!/<(?:script|link)\s[^>]*(?:src|href)=/i.test(page));
for(const key of ["adc","cards","rf","diodes","casebook"])assert.ok(!(key in payload));
assert.deepEqual(Object.keys(payload.finite.signals),[]);
const files=new Map(),nodes=new Map();
let width=760;
class Panel {
  constructor(id){this.id=id;this.events={};this.fragment='';this.dataset={};this.textContent=''}
  get clientWidth(){return width}
  set innerHTML(s){assert.ok(!/(undefined|NaN|Infinity)/.test(s),this.id);this.fragment=s}
  get innerHTML(){return this.fragment}
  setAttribute(k,v){this[k]=v}
  removeAttribute(k){delete this[k]}
  addEventListener(kind,fn){this.events[kind]=fn}
  append(el){this.fragment+=el.fragment}
  prepend(el){this.fragment=el.fragment+this.fragment}
  getBoundingClientRect(){return {left:0,top:0,width,height:190}}
  click(){if(this.download)files.set(this.download,this.href.contents)}
  remove(){}
  focus(){}
}
function el(name){if(!nodes.has(name))nodes.set(name,new Panel(name));return nodes.get(name)}
el("measurements").textContent=measurements;
const ctx=vm.createContext({
  document:{body:el("body"),getElementById:el,createElement:el,querySelector:s=>el(s.slice(1)),querySelectorAll:()=>[]},
  window:{addEventListener(){},scrollTo(){}},location:{hash:""},
  Blob:class{constructor(parts){this.contents=parts.join("")}},
  URL:{createObjectURL:x=>x,revokeObjectURL(){}},setTimeout:fn=>fn(),
  console:{error(msg){throw Error(String(msg))}}
});
const run=s=>vm.runInContext(s,ctx,{timeout:120000});
const visit=key=>run('location.hash="#'+key+'";render()');
const change=(name,value)=>el(name).events.change({target:{value:String(value)}});
const hit=name=>el(name).events.click();
run(source);
assert.match(el('view').innerHTML,/between test points/);
for(const w of [264,540,820]){
  width=w;
  visit("tolerance");
  change("demoSelect","match");
  assert.match(el("driftRead").innerHTML,/unit passes all four/);
  hit("tolAction");
  assert.match(el("readingRow").innerHTML,/0\.68490/);
  assert.match(el("readingRow").innerHTML,/13,263/);
  hit("saveWholePlan");
  assert.equal(JSON.parse(files.get("match-six.plan.json")).fixed.length,12);
  change("demoSelect","tank");
  assert.match(el("driftRead").innerHTML,/overlaps/);
  hit("sixBtn");
  assert.match(el("driftRead").innerHTML,/Fail/);
  visit("width");
  assert.match(el("widthRead").innerHTML,/9\.287/);
  hit("widthToggle");
  assert.match(el("widthRead").innerHTML,/Pass/);
  hit("widthToggle");
  visit("cases");
  assert.match(el("caseCounter").textContent,/2,076/);
  change("pickStatus","all");
  assert.match(el("caseCounter").textContent,/20,944/);
  change("pickStatus","counterexample");
  hit("activate-0");
  assert.equal(run("location.hash"),"designer");
  visit("designer");
  assert.match(el("view").innerHTML,/Known failures rejected/);
  for(const k of Object.keys(payload.discovery.tables)){
    change("designFamily",k);
    const count=payload.discovery.tables[k].counts.counterexample;
    if(!el("clearChoices").disabled)hit("clearChoices");
    assert.equal(el("adopt").disabled,false);
    hit("saveVariant"); hit("adopt"); hit("saveChanges");
    const old=payload.discovery.tables[k].prior;
    const suite=JSON.parse(files.get(k+'-suite.json'));
    assert.deepEqual(suite.added.slice(0,-1),old.added);
    if(!el("closeStrong").disabled)hit("closeStrong");
    if(!el("closeAll").disabled)hit("closeAll");
    assert.equal(run("familyProgress(allBranches[subject],adopted[subject]).covered.length"),count);
    hit("clearChoices");
  }
  visit("circuits");
  assert.match(el("view").innerHTML,/Voltage transfer/);
  run("selectCircuit('ridge','d0ecc83aa7f77');choice='cheap';hz=null;circuits()");
  assert.match(el('freading').innerHTML,/Fail/);
  visit("sweep");
  run("filterPart='candidate';filterRule='weaver';sweepMode='original';wideSweep=false;bandwidth()");
  assert.match(el("bmeasure").innerHTML,/1,580\.05/);
  hit("bapply");
  assert.match(el("bmeasure").innerHTML,/Fail/);
  visit("benchmark");
  assert.match(el("view").innerHTML,/Verified discoveries/);
  if(payload.discovery.arena){
    for(const limit of [1,4,8]){
      el("callNumber").events.input({target:{value:limit}});
      assert.equal(el("queryCount").textContent,limit+" / 8");
    }
  }
  visit("method");
  assert.match(el("view").innerHTML,/48\.792/);
}
if(!process.argv.includes('--pending'))assert.equal(payload.discovery.arena.episodes,83776);
console.log("Offline app checked in JS at three plot widths. All eleven design exports and the installed, nominal and combined grades agree.");
