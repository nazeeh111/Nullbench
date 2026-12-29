'use strict';
const evidence=JSON.parse(document.getElementById('measurements').textContent);
const $=s=>document.querySelector(s), all=s=>Array.from(document.querySelectorAll(s));
const target=$('#view');
const fmt=(x,n=0)=>x==null?'—':Number(x).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n});
const signed=(x,n=1)=>(x>0?'+':'')+fmt(x,n);
const pct=x=>fmt(x*100,1)+'%';
const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
const entries=Object.entries;
const sum=xs=>xs.reduce((a,b)=>a+b,0);
const icon=k=>`<svg aria-hidden="true"><use href="#${k}"/></svg>`;
const option=(x,label,selected)=>`<option value="${x}" ${selected?'selected':''}>${label}</option>`;
const btn=(id,text,clazz='')=>`<button type="button" class="${clazz}" id="${id}">${text}</button>`;
const link=(url,text)=>`<a href="${url}" rel="noreferrer noopener" target="_blank">${text} ↗</a>`;
const flag=v=>`<span class="status ${v}">${({pass:'Pass',fail:'Fail',uncertain:'Uncertain'})[v]||v}</span>`;
const heading=(h,detail,action='')=>`<div class="title"><div><h1>${h}</h1><p>${detail}</p></div><div class="actions">${action}</div></div>`;
const blockTitle=(h,right='')=>`<div class="line"><h2>${h}</h2>${right}</div>`;
const axis=(x,y,t,a='middle',c='')=>`<text class="${c}" x="${x}" y="${y}" text-anchor="${a}">${t}</text>`;
const line=(x,y,x1,y1,c='rule')=>`<line class="${c}" x1="${x}" y1="${y}" x2="${x1}" y2="${y1}"/>`;
const stroke=(pts,x,y,c='wave')=>`<path class="${c}" d="${pts.map(([h,v],i)=>(i?'L':'M')+x(h).toFixed(2)+' '+y(v).toFixed(2)).join(' ')}"/>`;
const dot=(x,y,r=4)=>`<circle class="cross" cx="${x}" cy="${y}" r="${r}"/>`;
const legend=items=>`<div class="legend">${items.map(([k,n])=>`<span><i class="trace ${k}"></i>${n}</span>`).join('')}</div>`;
const pair=(l,r)=>`<div class="rowflex"><span class="dim">${l}</span><span>${r}</span></div>`;
const table=(header,body)=>`<div class="tablewrap"><table><thead><tr>${header.map(t=>`<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>`;
const tabs=(id,items,current)=>`<div class="subnav tight" id="${id}">${items.map(([k,l])=>`<button data-mode="${k}" aria-pressed="${current===k}">${l}</button>`).join('')}</div>`;
const on=(s,fn,evt='click')=>{const el=$(s);if(el)el.addEventListener(evt,fn)};
const modes=(id,fn)=>all('#'+id+' button').forEach(b=>b.onclick=()=>fn(b.dataset.mode));
const save=(name,d)=>{
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([typeof d==='string'?d:JSON.stringify(d,null,2)+'\n'],{type:'application/json'}));
  a.download=name;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
function restoreFocus(render) {
  const id=document.activeElement?.id;
  render();
  if(id)document.getElementById(id)?.focus({preventScroll:true});
}
function tickstep(span,n) {
  const d=Math.pow(10,Math.floor(Math.log10(Math.max(span/n,1e-9))));
  return [1,2,2.5,5,10].map(i=>i*d).find(j=>j>=span/n)||10*d;
}
function ticks(a,b,n) {
  const step=tickstep(b-a,n);
  return Array.from({length:Math.max(0,Math.floor(b/step)-Math.ceil(a/step)+1)},(_,i)=>(i+Math.ceil(a/step))*step);
}
function frame(el,[x0,x1],[y0,y1],labels,options={}) {
  const w=Math.max(220,el.clientWidth),small=w<510,h=options.height||(small?215:285);
  const left=small?40:52,right=w-(small?14:22),top=options.top||32,base=h-40;
  const x=t=>left+(right-left)*(t-x0)/(x1-x0),y=v=>base-(base-top)*(v-y0)/(y1-y0);
  const yTicks=ticks(y0,y1,5),xTicks=options.xTicks||ticks(x0,x1,small?4:7);
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${options.desc||labels.join(' against ')}"><defs><clipPath id="cl-${el.id}"><rect x="${left-5}" y="${top-6}" width="${right-left+10}" height="${base-top+12}"/></clipPath></defs>`;
  svg+=axis(0,14,labels[0],'start','label');
  for(const v of yTicks)svg+=line(left,y(v),right,y(v))+axis(left-9,y(v)+4,(options.yFmt||fmt)(v),'end');
  svg+=line(left,base,right,base,'baseline');
  for(const t of xTicks)svg+=axis(clamp(x(t),left,w-24),base+18,(options.xFmt||fmt)(t));
  svg+=axis(right,h-2,labels[1],'end','label');
  const finish=(marks,above='')=>{el.innerHTML=svg+`<g clip-path="url(#cl-${el.id})">${marks}</g>${above}</svg>`};
  const position=ev=>x0+clamp((ev.clientX-el.getBoundingClientRect().left-left)/(right-left),0,1)*(x1-x0);
  return {x,y,w,top,base,left,right,small,finish,position};
}
let redraw=()=>{};
let device='rp2040adc5',mode='aligned',probeX=null,legacyIndex=0;
const ad=evidence.adc, recs=ad?.records||{};
const mean=x=>(x[0]+x[1])/4;
function adcState() {
  const r=recs[device],original=mode==='original',d=ad.policy.advance;
  let groups=original?r.windows[legacyIndex]:r.groups;
  let lo=original?r.legacy[legacyIndex].duty[0]-80:r.origin;
  let start=original?r.legacy[legacyIndex].duty[0]:(mode==='aligned'?r.added:r.unadjusted).duty[0];
  let a=clamp(probeX??start,lo,lo+groups.length-d-1),b=a+d;
  const read=i=>groups[i-lo].map(v=>v/2),p=read(a),q=read(b),diff=q.map((z,i)=>z-p[i]);
  const verdict=Math.max(...diff)+ad.policy.guard<ad.policy.min_delta?'fail':Math.min(...diff)-ad.policy.guard>=ad.policy.min_delta?'pass':'uncertain';
  return {r,d,groups,lo,a,b,start,p,q,diff,verdict,delta:sum(diff)/2,original};
}
function mini(r) {
  const center=r.added.duty[0]-r.origin;
  const ys=r.groups.slice(center-42,center+91).map(mean);
  const floor=Math.min(...ys),spread=Math.max(1,Math.max(...ys)-floor);
  return `<svg viewBox="0 0 132 42" preserveAspectRatio="none" aria-hidden="true">
    <rect x="42" y="2" width="48" height="38" fill="#ffffff" opacity=".05"/>
    <path fill="none" stroke="${r===recs[device]?'var(--accent)':'var(--sub)'}" stroke-width="1.25" vector-effect="non-scaling-stroke" d="${ys.map((v,i)=>`${i?'L':'M'}${i},${(38-34*(v-floor)/spread).toFixed(1)}`).join(' ')}"/></svg>`;
}
function deviceGrid(name) {
  return `<div class="group"><h3>${name.toUpperCase()}</h3><div class="rows">${entries(recs).filter(([k])=>k.startsWith(name)).map(([k,r])=>`<button class="device" id="sel-${k}" data-device="${k}" aria-label="${name.toUpperCase()} unit ${k.slice(-1)}" aria-pressed="${device===k}"><span>Unit ${k.slice(-1)} <span class="dim">${r.split==='discovery'?'Fit':r.split==='transfer'?'Test':'Control'}</span></span>${mini(r)}<span><span class="num">${signed(sum(r.added.delta)/2,2)}</span>${flag(r.added.decision)}</span></button>`).join('')}</div></div>`;
}

let signalMode='nominal';
const probeLabels={nominal:'Nominal',bounded:'With error',blind:'Agent probe'};
function selectedSignal(){
  if(evidence.custom||family!=='ridge')return null;
  return evidence.finite.signals[design]||null;
}
function finitePanel(){
  if(evidence.custom)return '';
  const study=evidence.finite,probes=study.cases[family]?.[design];
  if(!probes)return '';
  const signals=selectedSignal();
  const tableRows=['blind','nominal','bounded'].filter(k=>probes[k]).map(k=>{
    const p=probes[k];
    return '<tr><td>'+probeLabels[k]+'</td><td>'+fmt(p.tone.hz)+'</td><td>'+fmt(p.model,7)+'</td><td>'+fmt(p.measured,7)+'</td><td>'+flag(p.outcome==='verified'?'fail':'uncertain')+'</td></tr>';
  }).join('');
  return '<div class="section-heading"><h2>Does the test work on a finite waveform?</h2><span class="dim">Transient simulation · One record per frequency</span></div>'+
    '<div class="block">'+table(['Test','Frequency (Hz)','Steady gain','Fit to samples','Result'],tableRows)+
    (signals?'<div class="line gap">'+tabs('wpolicy',Object.keys(probeLabels).filter(k=>signals[k]).map(k=>[k,probeLabels[k]]),signalMode)+legend([['','Input'],['dash','Output']])+'</div><div id="vsignal" class="figure gap"></div><div class="line"><span id="waveDesc" class="note"></span>'+btn('saveSignal',icon('download')+'Both channels')+'</div>':'')+
    '<div class="line gap"><p class="note">A loaded source starts at zero. The fitter uses 16,384 samples from each channel. In the 341 matched alternatives, 82 nominal tests became uncertain and the error-aware settings recovered all 82. This is a simulated acquisition.</p>'+
    btn('caseSignal',design===study.example?'See the original example':'Show a recovered case','plain')+'</div></div>';
}
function signalPlot(){
  const list=selectedSignal();
  if(!list)return;
  if(!list[signalMode])signalMode='nominal';
  const signal=list[signalMode],dt=signal.step_us;
  const samples=Math.floor(3e6/signal.hz/dt);
  const limited=Math.min(16384,samples);
  const points=xs=>Array.from({length:limited},(_,i)=>[i*dt,xs[i]*1000/signal.per_volt]);
  const {x,y,finish}=frame($('#vsignal'),[0,dt*(limited-1)],[-62,62],['Voltage, mV','Time from first sample, µs'],{height:216,desc:'Quantized input and output of a single simulated transfer test'});
  finish(stroke(points(signal.input),x,y)+stroke(points(signal.output),x,y,'guide'));
  $('#waveDesc').textContent=fmt(signal.hz)+' Hz · First '+fmt(limited)+' samples · '+fmt(dt,3)+' µs spacing';
  all('#wpolicy button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===signalMode)));
}
function finiteControls(){
  if(evidence.custom)return;
  const study=evidence.finite;
  on('#caseSignal',()=>{
    const focus=family==='ridge'&&design===study.example?study.original:study.example;
    selectCircuit('ridge',focus);signalMode='nominal';choice='cheap';hz=null;circuits();
    $('#vsignal')?.scrollIntoView?.({block:'center'});
  });
  if(!selectedSignal())return;
  modes('wpolicy',k=>{signalMode=k;signalPlot()});
  on('#saveSignal',()=>save('simulated-'+design+'-'+signalMode+'.json',
    {source:'ngspice transient, synthetic',design,...selectedSignal()[signalMode],fit:study.cases[family][design][signalMode]}));
}
function shapePanel(){
  const unit=evidence.shape.devices[device],c=unit.correlation;
  const d=evidence.shape.groups;
  return '<div class="block space">'+blockTitle('A second measurement method',btn('shapeFile',icon('download')+'Comparison'))+
    '<p>A different experiment used a sine wave to estimate the input width of each output code. This compares its published RP2040 pattern with the selected ramp. A correlation near one means that the same code positions tend to be wide or narrow.</p>'+
    '<div class="gap">'+table(['Sine test vs. ramp','This unit','RP2040 median','RP2350 median'],[['interior','All interior codes'],['without_peaks','Without four spikes'],['shift_left','One code lower'],['shift_right','One code higher']].map(([key,label])=>
      '<tr><td>'+label+'</td><td>'+fmt(c[key],3)+'</td><td>'+fmt(d.rp2040.ranges[key].median,3)+'</td><td>'+fmt(d.rp2350.ranges[key].median,3)+'</td></tr>').join(''))+'</div>'+
    '<p class="note gap">Both shifts exclude the four widest bins. The measurements support the converter behavior. The sine study did not use this two-setting test. '+link(evidence.shape.sine.source,'Sine experiment')+'</p></div>';
}
function activePanel(){
  const a=evidence.active,r=a.report,m=r.comparison[noise],score=m.rational,b=m.edges;
  const card=document.createElement('section');
  card.className='block space';
  card.innerHTML=blockTitle('Transfer to active filters',btn('exportActive',icon('download')+'Suite data'))+
    '<p>The unchanged policy also ran on '+fmt(r.totals.builds)+' alternatives with finite amplifier bandwidth. Two families share a band-pass stage. These '+fmt(r.totals.episodes)+' additional simulation episodes are separate from the passive split above.</p>'+
    '<div class="gap">'+table(['Filter','Hidden failures','Adaptive fit','Edges and gaps','New tests'],entries(r.families).map(([name,v])=>{
      const item=v.agents[noise];return '<tr><td>'+a.titles[name]+'</td><td>'+fmt(v.counts.counterexample)+'</td><td>'+fmt(item.rational.verified)+' / '+fmt(item.rational.positive_trials)+'</td><td>'+fmt(item.edges.verified)+' / '+fmt(item.edges.positive_trials)+'</td><td>'+fmt(v.added.length)+'</td></tr>'
    }).join(''))+'</div><div class="values gap"><div><p>Adaptive fit</p><span class="measure">'+fmt(score.verified)+' / '+fmt(score.positive_trials)+'</span></div><div><p>Edges and gaps</p><span class="measure">'+fmt(b.verified)+' / '+fmt(b.positive_trials)+'</span></div><div><p>Adaptive alarms on controls</p><span class="measure">'+fmt(score.alarms)+' / '+fmt(score.control_trials)+'</span></div></div>'+
    '<p class="gap">With '+(noise==='ideal'?'ideal readings':'perturbed readings')+', exploration cost per verified discovery was '+fmt(score.cost_per_verified_us/1e6,3)+' s for the adaptive fit and '+fmt(b.cost_per_verified_us/1e6,3)+' s for the edge strategy. The totals include exploration on eligible controls and inconclusive designs.</p>'+
    '<p class="note gap">Costs are modeled. Active designs use a single-pole amplifier in simulation. The passive instrument driver cannot run them. The same noise toggle controls both benchmark tables.</p>';
  target.append(card);
  on('#exportActive',()=>save('active-simulation.json',a));
}

function converter() {
  const r=recs[device],n=device.slice(-1),name=device.slice(0,6).toUpperCase();
  const old=r.legacy.filter(t=>t.decision==='pass').length;
  target.innerHTML=heading('Converter resolution',`${name} unit ${n} passed ${old} of ${r.legacy.length} coarse checks. ${r.added.decision==='fail'?'The added pair exposes a flat spot.':'The added pair produces a clear step.'}`,btn('export',icon('download')+'Save test','primary'))+
    `<div class="layout"><section class="block">
    ${blockTitle('Recorded transfer',legend([['','Measured'],['dash','Ideal slope']]))}
    ${tabs('aprobe',[['original','Original checks'],['aligned','Adjusted pair'],['fixed','Fixed pair']],mode)}
    <div id="atrace" class="figure interactive gap"></div>
    <div class="strip probefooter"><label for="aduty">First setting</label><input type="range" id="aduty" step="1"><output id="acursor"></output>${btn('areset','Reset','plain')}</div>
    <div class="line gap"><span class="dim" id="acaption"></span><span class="dim">Archived hardware</span></div>
    </section><section class="block stack" id="areading" aria-live="polite"></section></div>
    <div class="section-heading"><h2>Transfer across units</h2><span class="dim">Adjusted pair · change in codes</span></div>
    <section class="block">${deviceGrid('rp2040')}${deviceGrid('rp2350')}</section>
    <div class="layout space"><section class="block">
    ${blockTitle('Original checks','<span class="dim">Select a row to probe it</span>')}
    ${table(['Duty settings','Group 1','Group 2','Screen'],r.legacy.map((t,i)=>`<tr><td><button class="plain num original" id="old-${i}" data-i="${i}">${t.duty.map(h=>fmt(h)).join(' → ')}</button></td><td class="num">${signed(t.delta[0])}</td><td class="num">${signed(t.delta[1])}</td><td>${flag(t.decision)}</td></tr>`).join(''))}
    </section><section class="block prose">
    <h2>What the pair tests</h2>
    <p>A filtered pulse train drives the converter. Each step of 48 duty ticks should move the output by about six codes. The application requires at least two. We split 12 readings at each setting into two groups of six and compare their medians.</p>
    <p>The first coarse reading corrects each unit’s offset. Two RP2040 sweeps chose the pair. The other three reproduced the plateau. The five comparison units passed.</p></section></div>
    <div class="block space"><div class="line"><h2>Code occupancy</h2><span class="dim">Interior bins · ${name} unit ${n}</span></div><div class="figure" id="bins"></div>
    <p class="note">Each bar shows the largest bin in its horizontal span of the archived ramp. A wide code catches more readings. The independent RP2040 characterization and erratum identify boundaries at ${ad.observed_transition_codes.map(x=>fmt(x)).join(', ')}.</p></div>
    ${shapePanel()}
    <div class="line gap"><p class="source"><a href="#sweep">Try the low-pass bandwidth experiment</a> · <a href="#cases">Browse all cases</a></p></div>
    <p class="source gap">${link(r.source,'Original sweep')} · ${link(evidence.cards['rp2040-e11'].independent,'Independent measurement')} · ${link(evidence.cards['rp2040-e11'].source,'Manufacturer erratum')} · Application test reconstructed from a ramp. No new two-setting capture.</p>`;
  on('#shapeFile',()=>save('cross-method.json',evidence.shape));
  on('#export',()=>save('adc-pair.json',ad.policy));
  modes('aprobe',id=>{mode=id;probeX=null;converter()});
  all('.device').forEach(b=>b.onclick=()=>{device=b.dataset.device;probeX=null;restoreFocus(converter)});
  all('.original').forEach(b=>b.onclick=()=>{legacyIndex=+b.dataset.i;mode='original';probeX=null;converter();window.scrollTo(0,0)});
  on('#aduty',e=>{probeX=+e.target.value;adcPlot()},'input');
  on('#areset',()=>{probeX=null;adcPlot()});
  redraw=()=>{adcPlot();histogram()};
  redraw();
}
function histogram(){
  const hist=recs[device].hist,el=$('#bins');
  const max=Math.max(...hist.slice(64,4032));
  const {x,y,base,finish}=frame(el,[64,4031],[0,Math.ceil((max+1)/100)*100],['Readings','ADC code'],{height:186,top:24});
  let path='';
  const stride=Math.max(1,Math.ceil(3968/Math.max(1,el.clientWidth-56)));
  for(let i=64;i<4032;i+=stride)path+=`M${x(i).toFixed(1)} ${base}V${y(Math.max(...hist.slice(i,Math.min(4032,i+stride)))).toFixed(1)}`;
  finish(`<path d="${path}" stroke="var(--accent)" stroke-width="1"/>`);
}
function adcPlot() {
  const {r,d,groups,lo,a,b,start,p,q,diff,verdict,delta,original}=adcState();
  const g=i=>mean(groups[i-lo]);
  const slider=$('#aduty');
  slider.min=lo;slider.max=lo+groups.length-d-1;slider.value=a;
  $('#acursor').textContent=fmt(a);
  $('#acaption').textContent=original?`Check ${legacyIndex+1} of ${r.legacy.length} · 48 ticks apart`:a===start?(mode==='aligned'?`Unit offset ${signed(r.offset,0)} ticks`:'Settings from RP2040 unit 1'):'Manual pair · 48 ticks apart';
  const el=$('#atrace'),hi=lo+groups.length-1;
  const span=original?groups.length-1:300;
  const from=clamp(Math.round(start+d/2-span/2),lo,hi-span);
  const leftEdge=clamp(from,Math.max(lo,b-span+8),Math.min(a-8,hi-span));
  const left=clamp(Math.min(a,leftEdge),lo,hi-span),right=left+span;
  const pts=Array.from({length:span+1},(_,j)=>[left+j,g(left+j)]);
  const v=pts.map(row=>row[1]);
  const ymax=Math.ceil(Math.max(...v,g(a)+6)+2),ymin=Math.floor(Math.min(...v)-2);
  const {x,y,small,top,base,finish,position}=frame(el,[left,right],[ymin,ymax],['Code','PWM duty ticks'],{desc:'Measured converter output with two selectable input settings',top:40});
  let marks=`<rect x="${x(a)}" y="${top}" height="${base-top}" width="${x(b)-x(a)}" fill="var(--accent)" opacity=".07"/>`;
  marks+=stroke([[left,g(a)+(left-a)/8],[right,g(a)+(right-a)/8]],x,y,'guide')+stroke(pts,x,y);
  let above='';
  for(const [h,k] of [[a,'A'],[b,'B']]){
    marks+=line(x(h),top,x(h),base,'probe')+dot(x(h),y(g(h)),4.3);
    above+=axis(x(h),top-9,k,'middle','label');
  }
  finish(marks,above);
  el.onclick=e=>{probeX=clamp(Math.round(position(e)-d/2),lo,hi-d);adcPlot()};
  const rawAvailable=r.raw[a]&&r.raw[b];
  const groupsText=[p,q].map((vals,i)=>`<div><p class="dim">${i?'B':'A'} · ${fmt(i?b:a)} ticks</p><div class="measure">${fmt(vals[0],1)}<span class="unit"> / </span>${fmt(vals[1],1)}</div></div>`).join('');
  $('#areading').innerHTML=`<div class="line"><h2>Median change</h2>${flag(verdict)}</div>
    <div class="pair"><div class="kpi">${signed(delta,2)}<span class="unit"> codes</span></div><span class="dim">Minimum ${fmt(ad.policy.min_delta,1)}</span></div>
    <p>${verdict==='fail'?'Both groups fall below the requirement, even after adding the allowance.':verdict==='pass'?'Both groups clear the minimum after the allowance.':'The two groups do not give a decisive result.'}</p>
    <div class="plate"><div class="probes">${groupsText}</div><p class="note smallgap">Group 1 / group 2 medians at each setting</p></div>
    <div>${pair('Changes by group',`<span class="metric">${signed(diff[0])} / ${signed(diff[1])}</span>`)}${pair('Allowance per change','±0.5 code')}${pair('Cost of the pair','2 settings · 24 conversions')}</div>
    ${rawAvailable?`<details><summary>See all 24 readings</summary>${[a,b].map(t=>`<div class="dim">Duty ${fmt(t)}</div><div class="num">${r.raw[t].slice(0,6).join(' ')}<br>${r.raw[t].slice(6).join(' ')}</div>`).join('')}</details>`:'<div class="note">The full readings are in the source sweep below</div>'}`;
}


let family='ridge',design='d0ecc83aa7f77',hz=null,recipe='quick',choice='agent';
function complexMagnitude(coeff,h){
  let a=0,b=0;
  const w=2*Math.PI*h;
  for(let i=coeff.length-1;i>=0;i--)[a,b]=[Number(coeff[i])-b*w,a*w];
  return Math.hypot(a,b);
}
function gain(r,h){return complexMagnitude(r.P,h)/complexMagnitude(r.Q,h)}
function charge(s,h,r) {
  let d=1;
  while(16384*d*h<12*125000000)d*=2;
  return s.fixed_us+Math.ceil(s.settle_cycles*1e6/h)+r.records*(s.transfer_us+Math.ceil(32768*d/125));
}
function unitValue(part,v){
  const suffix=({R:'Ω',C:'F',L:'H'})[part[0]];
  const [factor,pre]=[[1e6,'M'],[1e3,'k'],[1,''],[1e-3,'m'],[1e-6,'µ'],[1e-9,'n'],[1e-12,'p']].find(([f])=>v>=f)||[1,''];
  return Number((v/factor).toPrecision(5))+' '+pre+suffix;
}
const stateLabel={counterexample:'Hidden failure',legacy_failure:'Already fails',legacy_uncertain:'Original uncertain',unresolved:'Unresolved',conforming_on_grid:'Pass on grid'};
const partText=(p,x)=>x?unitValue(p,x[2]):'absent';
const changes=r=>entries(r.change).map(([name,q])=>`${name} ${partText(name,q.after)}`).join(' · ');
let suiteView='nominal',detune=0,bias=0;
function selectCircuit(f,n) {
  detune=0;bias=0;suiteView='nominal';
  family=f;
  const builds=evidence.cases[f].builds;
  design=n||entries(builds).find(([k,r])=>r.witness)?.[0]||entries(builds).find(([k,r])=>r.status==='conforming_on_grid')?.[0]||Object.keys(builds)[0];
  hz=null;choice=builds[design].witness?'agent':'legacy';
}
function specAt(s,h){return s.bands.find(b=>b.lo<=h&&b.hi>=h)}
function nearest(s,h){
  if(specAt(s,h))return h;
  return s.bands.flatMap(b=>[b.lo,b.hi]).sort((a,b)=>Math.abs(a-h)-Math.abs(b-h))[0];
}
function gradeGain(b,v,u){
  if(v+u<b.minimum || v-u>b.maximum)return 'fail';
  return Math.max(0,v-u)>=b.minimum && v+u<=b.maximum?'pass':'uncertain';
}
function prescription(r){
  if(!r.reserve)return '';
  if(!r.reserve.witness)return 'No setting guarantees a decisive new reading for this build under the stated errors.';
  const t=r.reserve.witness;
  const eligibility=r.reserve.status==='guaranteed'?'The original checks remain a pass.':'This assumes the original readings pass. At least one original check can overlap a limit under error.';
  return 'The cheapest test that tolerates ±1 Hz and a reading error as large as the guard costs '+fmt(t.premium_us)+' µs extra. '+eligibility;
}
function shiftedReading(c,r,h,profile,df,du){
  const b=specAt(c.spec,h),u=profile.guard,actual=h+df;
  const measured=Math.max(0,gain(r,actual)+u*du);
  const inBand=actual>=b.lo&&actual<=b.hi;
  return {measured,actual,lower:Math.max(0,measured-u),upper:measured+u,inBand,
    verdict:inBand?gradeGain(b,measured,u):'outside band'};
}
function circuits(){
  const c=evidence.cases[family],s=c.spec,r=c.builds[design],w=r.witness,info=evidence.summary.cases[family];
  const nominal={suite:c.suite,regression:c.regression,time:info.suite_us};
  const view=({nominal,reserve:c.reserve,extension:c.extension})[suiteView];
  const audit=r.reserve,alt=audit?.witness;
  const viewText=suiteView==='nominal'?'Every original check is retained. This suite targets '+(info.counts.counterexample||0)+' nominal failures.':
    suiteView==='reserve'?'An alternative to the nominal additions. It targets '+view.covers+' designs with a decisive probe under bounded error.':
    'Keeps all '+c.suite.added.length+' nominal additions and appends '+view.new+' more. At least one new probe withstands the stated errors on '+view.covers+' designs.';
  const recommendations=[['legacy','Original',s.legacy[0]],['agent','Agent probe',r.agent.at(-1)],['cheap','Nominal',w],['reserve','With error',alt],['tolerance','Tolerances',design===evidence.box.config.build?evidence.box.universal:null],['bundle','Suite replay',c.coverage.find(x=>x.catches.includes(design))]].filter(x=>x[2]);
  if(hz===null){
    const q=recommendations.find(x=>x[0]===choice)||recommendations[0];hz=q[2].hz;recipe=q[2].recipe;choice=q[0];
  }
  const buildMenu=entries(stateLabel).map(([status,label])=>{
    const xs=entries(c.builds).filter(([n,v])=>v.status===status);
    return xs.length?`<optgroup label="${label} · ${xs.length}">${xs.map(([n,v])=>option(n,(evidence.custom?n+' · ':'')+(changes(v)||'Reference values'),n===design)).join('')}</optgroup>`:'';
  }).join('');
  const action=`<select id="family" aria-label="Circuit family">${entries(evidence.cases).map(([n,x])=>option(n,x.spec.title,n===family)).join('')}</select><select id="design" aria-label="Component substitutions">${buildMenu}</select>`;
  target.innerHTML=heading(s.title,`${stateLabel[r.status]} · ${evidence.custom?'Imported':info.split==='heldout'?'Held-out':'Development'} model · ${design}`,action)+
  `<div class="layout"><section class="block">
    ${blockTitle('Voltage transfer',legend([['','Candidate'],['dash','Reference'],['dot','Original']]))}
    ${tabs('choices',recommendations.map(([id,l])=>[id,l]),choice)}
    <div class="figure interactive gap" id="freqChart"></div>
    <div class="strip"><label for="tone">Probe</label><input id="slider" type="range" min="${s.bands[0].lo}" max="${s.bands.at(-1).hi}" value="${hz}" aria-label="Probe frequency in hertz"/>
      <input id="tone" type="number" step="1" value="${hz}" min="${s.bands[0].lo}" max="${s.bands.at(-1).hi}" aria-label="Exact frequency in hertz"><span class="dim">Hz</span>
      <select id="precision" aria-label="Acquisition recipe">${s.recipes.map(p=>option(p.name,`${p.name} · ${p.records} records`,p.name===recipe)).join('')}</select></div>
    <p class="note gap">Shaded regions show the allowed gain. Points in gaps snap to the nearest specified frequency.</p></section>
    <section class="block stack" id="freading" aria-live="polite"></section></div>
    <div class="layout space">
    <section class="block">
      ${blockTitle('Can the reading hide the failure?',btn('zeroError','Reset','plain'))}
      <div class="adjust"><label for="df">Frequency error</label><input type="range" id="df" min="-100" max="100" step="1" value="${Math.round(100*detune)}"><output class="num" id="dfvalue"></output></div>
      <div class="adjust"><label for="du">Reading error</label><input type="range" id="du" min="-100" max="100" step="1" value="${Math.round(100*bias)}"><output class="num" id="duvalue"></output></div>
      <div class="line gap">${btn('toward','Shift toward a pass')}<p class="note">Tries −1, 0 and +1 Hz. The proof checks the full interval.</p></div>
    </section><section class="block">
      ${blockTitle('After the shift')}
      <div id="drill" aria-live="polite"></div>
      <p class="note gap">The guard is applied after the error. Component values remain fixed. The original plot stays at its nominal settings.</p>
    </section></div>
    ${finitePanel()}
    <div class="layout space"><section class="block">
    ${blockTitle('Acceptance suite',btn('suite',icon('download')+'Save suite'))}
    ${tabs('suiteView',[['nominal','Nominal'],['reserve','With error'],['extension','Keep and extend']],suiteView)}
    <p class="gap">${viewText} The table shows unperturbed gains.</p>
    <div class="gap">${table(['Test','Tone (Hz)','Gain','Guard','Result'],[...s.legacy,...view.suite.added].map((t,i)=>{
      const v=gain(r,t.hz),u=s.recipes.find(x=>x.name===t.recipe).guard;
      return `<tr><td>${i<s.legacy.length?'Original':suiteView==='extension'&&i<s.legacy.length+c.suite.added.length?'Kept':'Added'} · ${t.recipe}</td><td><button class="plain num tone-pick" data-hz="${t.hz}" data-kind="${t.recipe}">${fmt(t.hz)}</button></td><td class="num">${fmt(v,5)}</td><td class="num">±${fmt(u,3)}</td><td>${flag(gradeGain(specAt(s,t.hz),v,u))}</td></tr>`
    }).join(''))}</div>
    <div class="rowflex"><span class="dim">Additional modeled time per build</span><span class="metric">${fmt(view.time/1000,3)} ms</span></div>
    </section><section class="block">
    ${blockTitle('Bench handoff')}
    <p>${prescription(r)||'The candidate has no verified nominal counterexample.'}</p>
    ${alt?'<p class="note">'+fmt(alt.hz)+' Hz · '+alt.recipe+' · fixed components</p>':''}
    <h3>Component substitutions</h3>
    <div class="gap">${entries(r.change).map(([p,q])=>pair(p,partText(p,q.before)+' → '+partText(p,q.after))).join('')}</div>
    <p>Use the plan with the Python runner after reviewing the fixture and calibration. The in-browser probe stays disconnected.</p>
    <div class="actions gap">${btn('rplan',icon('download')+'Selected suite plan')}${btn('aplan','Adaptive plan')}</div>
    <details class="gap"><summary>Candidate netlist</summary><pre>${r.net.map(([n,a,b,v])=>`${n.padEnd(5)} ${a.padEnd(4)} ${b.padEnd(4)} ${unitValue(n,v)}`).join('\n')}</pre></details>
    <details><summary>Search cost and limits</summary><p>Costs include setup, settling, two buffer times per acquisition and transfer overhead. These estimates rank the integer-Hz settings and declared recipes. Search cost is separate. A smaller instrument error requires calibration.</p><p>Only a wholly out-of-range interval fails. An overlap remains uncertain.</p></details>
    </section></div>`;
  on('#family',e=>{selectCircuit(e.target.value);restoreFocus(circuits)},'change');
  on('#design',e=>{selectCircuit(family,e.target.value);restoreFocus(circuits)},'change');
  modes('choices',k=>{choice=k;hz=null;circuits();document.querySelector('#choices button[aria-pressed=true]')?.focus({preventScroll:true})});
  modes('suiteView',k=>{suiteView=k;circuits();document.querySelector('#suiteView button[aria-pressed=true]')?.focus({preventScroll:true})});
  function move(v,q=recipe) {
    if(!Number.isFinite(v))return;
    hz=nearest(s,Math.round(v));recipe=q;choice='manual';
    all('#choices button').forEach(b=>b.setAttribute('aria-pressed','false'));
    $('#tone').value=hz;$('#precision').value=recipe;$('#slider').value=hz;
    freqPlot();
  }
  on('#tone',e=>move(e.target.valueAsNumber),'change');
  on('#slider',e=>move(+e.target.value),'input');
  on('#precision',e=>move(hz,e.target.value),'change');
  all('.tone-pick').forEach(b=>b.onclick=()=>{move(+b.dataset.hz,b.dataset.kind);window.scrollTo(0,0)});
  if(design===evidence.box.config.build){
    const box=evidence.box,u=box.universal;
    const section=document.createElement('section');
    section.className='block space prose';
    section.innerHTML='<h2>Component tolerance changes the decision</h2><p>At '+fmt(box.nominal.hz)+' Hz one legal component combination raises gain to '+fmt(box.corner_at_nominal,5)+'. At '+fmt(u.hz)+' Hz the maximum is '+fmt(u.upper_gain,5)+'. Allowing for a measurement error and a separate decision guard, the worst upper reading stays below '+fmt(u.minimum,3)+'. The extra modeled time is '+fmt(box.premium_us)+' µs.</p><p>R1, R2 and the probe resistance vary by 1%, L1 and C1 by 2%, total branch resistance by 5%, probe capacitance by 12.5%, and frequency by 1 Hz. The proof applies to this circuit only.</p><div class="actions gap">'+btn('boxplan',icon('download')+'Save tolerance test')+btn('boxproof','Save proof')+'</div>';
    target.append(section);
    on('#boxplan',()=>save('ridge-tolerance.plan.json',evidence.boxplan));
    on('#boxproof',()=>save('ridge-tolerance.json',box));
  }
  on('#suite',()=>save(family+'-'+suiteView+'.suite.json',view.suite));
  on('#rplan',()=>save(family+'-'+suiteView+'.plan.json',view.regression));
  on('#aplan',()=>save(family+'.adaptive.plan.json',c.adaptive));
  function toleranceNote(){
    const u=evidence.box.universal;
    return 'The largest possible gain is '+fmt(u.upper_gain,6)+' in this tolerance box. With error and the guard it reaches '+fmt(u.max_with_error_and_guard,6)+', below '+fmt(u.minimum,3)+'.';
  }
  function freqPlot(){
    const b=specAt(s,hz),p=s.recipes.find(x=>x.name===recipe),v=gain(r,hz),u=p.guard;
    const a=s.bands[0].lo,z=Math.max(a+1,s.bands.at(-1).hi);
    const extra=(r.ranges?.[recipe]||[]).flatMap(([l,h])=>[l,h,Math.round((l+h)/2)]);
    const xs=Array.from(new Set([hz,...extra,...s.legacy.map(o=>o.hz),...Array.from({length:1301},(_,i)=>Math.round(a+i*(z-a)/1300))])).sort((l,h)=>l-h);
    const ys=xs.map(x=>[x,gain(r,x)]),ref=xs.map(x=>[x,gain(c.control,x)]);
    const high=Math.max(...ys.map(y=>y[1]),...ref.map(y=>y[1]),...s.bands.map(b=>b.maximum))*1.05;
    const low=Math.min(...ys.map(y=>y[1]),...ref.map(y=>y[1]),...s.bands.map(b=>b.minimum));
    const el=$('#freqChart');
    const {x,y,finish,top,base,position,small,w:width}=frame(el,[a,z],[Math.max(0,low-0.1*(high-low)),high],['Gain (V/V)','Frequency (kHz)'],{xFmt:x=>fmt(x/1000,x%1000?1:0),yFmt:v=>fmt(v,2),top:42});
    let marks=s.bands.map(b=>`<rect x="${x(b.lo)}" y="${y(b.maximum)}" width="${x(b.hi)-x(b.lo)}" height="${y(b.minimum)-y(b.maximum)}" fill="#fff" opacity=".055"/>`).join('');
    marks+=stroke(ref,x,y,'guide')+stroke(ys,x,y)+line(x(hz),top,x(hz),base,'probe');
    for(const t of s.legacy)marks+=dot(x(t.hz),y(gain(r,t.hz)),3.5);
    marks+=`<circle cx="${x(hz)}" cy="${y(v)}" fill="var(--accent)" r="5" stroke="var(--surface)" stroke-width="1.5"/>`;
    finish(marks,axis(clamp(x(hz),65,width-52),31,fmt(hz)+' Hz','middle','label'));
    el.onclick=e=>move(position(e));
    const decision=gradeGain(b,v,u);

    const note=choice==='reserve'?prescription(r):choice==='tolerance'?toleranceNote():choice==='cheap'&&w?`All ${fmt(r.cheaper)} cheaper settings were excluded by the range proof. Minimum on the declared grid.`:
      choice==='agent'?`The blind agent bought ${r.agent.length} additional ${r.agent.length===1?'probe':'probes'}. This is its final reading.`:
      choice==='bundle'?'This tone also checks other designs where the same limit applies.':
      choice==='legacy'?'One of the original settings. Inspect the suite below for every original reading.':'Manual probe at a legal catalog setting.';
    $('#freading').innerHTML=`<div class="line"><h2>${fmt(hz)} Hz</h2>${flag(decision)}</div>
     <div class="pair"><div class="kpi">${fmt(v,5)} <span class="unit">V/V</span></div><span class="num">±${fmt(u,3)}</span></div>
     <div>${pair('Allowed gain',`<span class="num">${fmt(b.minimum,3)} to ${fmt(b.maximum,3)}</span>`)}
     ${pair('Reference gain',`<span class="num">${fmt(gain(c.control,hz),5)}</span>`)}
     ${pair('Modeled time',`<span class="num">${fmt(charge(s,hz,p)/1000,3)} ms</span>`)}
     ${pair('Legal experiments',fmt(info.catalogue))}</div>
     <p>${note}</p>
     <div class="end">${w?btn('minplan',icon('download')+(choice==='reserve'?'Save test with error bound':choice==='tolerance'?'Save tolerance test':'Save nominal test'),'primary'):'<p>No verified additional test for this build</p>'}<p class="note smallgap" id="savedcost"></p></div>`;
    if(w){
      const exportPlan=choice==='reserve'?r.strong_plan:choice==='tolerance'?evidence.boxplan:r.plan;
      const command=JSON.parse(exportPlan).fixed.at(-1);
      $('#savedcost').textContent=fmt(command.hz)+' Hz · '+command.recipe+' · '+(choice==='reserve'||choice==='tolerance'?'bounded model':evidence.custom?'nominal model':'ngspice checked');
      on('#minplan',()=>save(family+'-'+design+'-'+command.hz+'.plan.json',exportPlan));
    }
    function drill(){
      const a=shiftedReading(c,r,hz,p,detune,bias);
      $('#dfvalue').textContent=signed(detune,2)+' Hz';
      $('#duvalue').textContent=signed(bias*u,5)+' V/V';
      $('#drill').innerHTML=pair('Shifted gain',fmt(a.measured,6))+
        pair('Reported interval',fmt(a.lower,6)+' – '+fmt(a.upper,6))+
        pair('Decision',a.inBand?flag(a.verdict):'<span class="status uncertain">Outside band</span>');
    }
    $('#df').oninput=e=>{detune=Number(e.target.value)/100;drill()};
    $('#du').oninput=e=>{bias=Number(e.target.value)/100;drill()};
    $('#zeroError').onclick=()=>{bias=detune=0;$('#df').value=0;$('#du').value=0;drill()};
    $('#toward').onclick=()=>{
      const min=[-1,0,1].map(df=>{
        const actual=gain(r,hz+df),du=clamp(((b.minimum+b.maximum)/2-actual)/u,-1,1);
        return {df,du:Math.round(du*100)/100,gap:Math.abs(actual-(b.minimum+b.maximum)/2)};
      }).sort((x,y)=>x.gap-y.gap)[0];
      detune=min.df;bias=min.du;$('#df').value=detune*100;$('#du').value=Math.round(bias*100);drill();
    };
    drill();
  }
  finiteControls();redraw=()=>{freqPlot();signalPlot()};redraw();
}


const diodeSource='https://github.com/frantic0/dafx25/tree/36c9cf56381c86d862fab640ee6b6005cb965863';
let fixtureKey='in-T10-L10-D00',diodePair='1f-1r',stimulus='100Hz-1V',windowMode='first';
const fixtureNames={'in-T10-L10-D00':'Tone 10 · in circuit','in-T00-L10-D00':'Tone 0 · in circuit',out:'Isolated fixture'};
const diodeNames={'1f-1r':'1 forward · 1 reverse','2f-1r':'2 forward · 1 reverse','4f-1r':'4 forward · 1 reverse'};
const stimuli={'100Hz-1V':'100 Hz · 1 V','100Hz-2V':'100 Hz · 2 V','1kHz-1V':'1 kHz · 1 V','1kHz-2V':'1 kHz · 2 V'};
const harmonicFlag=x=>x==='unavailable'?'<span class="status uncertain">Withheld</span>':flag(['high','low'].includes(x)?'fail':x);
const limitsText=(xs,n=4)=>xs?fmt(Math.min(...xs),n)+' to '+fmt(Math.max(...xs),n):'—';
function measurementsPair(){
  const d=evidence.diodes,k=fixtureKey+'/'+diodePair,h=d.scope.cases[k],p=d.analyzer.cases[k];
  const wave=h.conditions[stimulus],spectrum=p.settings[stimulus];
  const folder=fixtureKey+'/'+stimulus+'/';
  const records=windowMode==='spectrum'?d.spectra:d.amplitudes;
  function harmonics(name){
    const file=windowMode==='spectrum'?'spectrum.csv':'scope.csv';
    const r=records[name+folder+file];
    const v=windowMode==='spectrum'?r.narrow:r.windows?.[windowMode==='first'?0:1]?.fit;
    return v?.slice(1).map(m=>100*m/v[0]);
  }
  const a=harmonics('real-diodes-'),b=harmonics('synth-diodes-'+diodePair+'-');
  const visible=Boolean(a&&b&&wave.decision!=='unavailable'&&(windowMode!=='spectrum'||spectrum.available));
  return {a,b,h,p,visible,wave,spectrum};
}
function harmonicBars(){
  const el=$('#hplot'),{a,b,visible}=measurementsPair();
  if(!visible){
    el.innerHTML='<p class="note gap">This condition was withheld because the same file appears under conflicting labels. Choose another setting to inspect its measurements.</p>';
    return;
  }
  const topV=Math.max(5,Math.ceil(1.06*Math.max(...a,...b)/5)*5);
  const refHz=stimulus.startsWith('100Hz')?100:1000;
  const {x,y,base,finish,w}=frame(el,[1.5,7.5],[0,topV],['Share of fundamental','Harmonic number'],{height:252,yFmt:v=>fmt(v)+'%',xFmt:q=>Number.isInteger(q)?String(q):'',xTicks:[2,3,4,5,6,7],desc:'Harmonics 2 to 7 at '+refHz+' Hz, real diode pair and hardware emulator'});
  const width=Math.min(25,(x(3)-x(2))*.34);
  let marks='';
  for(let i=0;i<6;i++){
    const u=x(i+2);
    for(const [at,val,fill] of [[u-width-1.5,a[i],'var(--sub)'],[u+1.5,b[i],'var(--accent)']]){
      marks+='<rect x="'+at+'" y="'+y(val)+'" width="'+width+'" height="'+(base-y(val))+'" fill="'+fill+'"/>';
    }
  }
  finish(marks);
}
function harmonicPanel(){
  const {a,b,h,p,visible,wave,spectrum}=measurementsPair();
  const chosen=windowMode==='spectrum';
  const v=chosen?spectrum:wave;
  const levels=chosen?spectrum.level_db:wave.level_range_db;
  const dist=chosen?spectrum.shape_distance:wave.shape_range;
  const result={supported:'Supported by separate capture',unavailable:'Spectrum unavailable',not_supported:'Disagrees with spectrum',not_a_scope_miss:'Original screen blocked',original_not_confirmed:'Level pass did not repeat',control_not_confirmed:'Reference control failed'}[p.result];
  const tableRows=entries(stimuli).map(([key,label])=>{
    const q=h.conditions[key],m=p.settings[key];
    return '<tr><td><button class="plain harmonic-setting" aria-pressed="'+(stimulus===key)+'" data-setting="'+key+'">'+label+'</button></td><td>'+harmonicFlag(q.level)+'</td><td>'+harmonicFlag(q.shape)+'</td><td>'+harmonicFlag(m.available?m.shape:'unavailable')+'</td></tr>';
  }).join('');
  const select=(id,title,items,active)=>'<select id="'+id+'" aria-label="'+title+'">'+entries(items).map(([k,label])=>option(k,label,active===k)).join('')+'</select>';
  const split=diodePair==='1f-1r'?'Intended substitution':'Deliberately altered circuit';
  const paid=h.extra_acquisitions==null?'No new witness':h.extra_acquisitions+' new acquisitions';
  return '<div class="section-heading"><h2>Does the waveform still match?</h2><div class="actions">'+select('dFixture','Diode setup',fixtureNames,fixtureKey)+select('dPair','Diode configuration',diodeNames,diodePair)+'</div></div>'+
    '<div class="layout"><section class="block">'+blockTitle('Measured harmonics','<span class="note">'+stimuli[stimulus]+' peak</span>')+
    tabs('dWindow',[['first','First five cycles'],['last','Last five cycles'],['spectrum','Spectrum analyzer']],windowMode)+
    '<div id="hplot" class="figure gap"></div><p class="note smallgap"><span class="swatch"></span> Diodes <span class="swatch teal"></span> Hardware emulator · '+(chosen?'Separate spectral recording, nine-bin window.':'One fit to five recorded periods. Each bar is relative to the main tone.')+'</p>'+
    (visible?'<details><summary>See harmonic ratios</summary>'+table(['Harmonic','Diodes','Emulator'],a.map((number,i)=>'<tr><td>'+String(i+2)+'</td><td class="num">'+fmt(number,3)+'%</td><td class="num">'+fmt(b[i],3)+'%</td></tr>').join(''))+'</details>':'')+
    '</section><section class="block stack">'+blockTitle('Waveform shape',harmonicFlag(visible?v.shape:'unavailable'))+
    '<div>'+pair('Initial 100 Hz level',harmonicFlag(h.legacy))+pair('Level here (dB)',limitsText(levels,4))+pair('Harmonic distance',limitsText(dist,5))+pair('Shape limit','0.050 ± 0.005')+'</div>'+
    '<p>'+split+' · '+paid+'. '+result+'.</p><p class="note">A distance of zero means equal harmonic ratios. The shape test uses the six changes shown, allowing 0.005 for error. Both modes used the same bench.</p>'+
    '<div class="actions end">'+btn('dplan',icon('download')+'Save 100 Hz file test')+link(diodeSource,'Measurements')+'</div></section></div>'+
    '<div class="layout space"><section class="block">'+blockTitle('Try another input','<span class="note">Select a row to inspect its signal</span>')+
    table(['Drive, peak','Scope level','Scope shape','Spectrum shape'],tableRows)+
    '<p class="note gap">Only the 100 Hz, 1 V level test was in the reconstructed original suite. The chart shows a selected fit. Decisions use both fits and all time windows or both spectral widths.</p></section>'+
    '<section class="block stack"><h2>Reuse the original capture</h2><p>Five comparisons passed the level check and missed the waveform requirement. One was an intended substitution. The other four involved deliberately altered hardware.</p><p>Separate spectrum captures support four cases. We excluded four scope files and six spectra with conflicting labels.</p><div class="actions end">'+btn('dproof','Save comparison')+link('https://davisonaudio.github.io/files/bernardo_et_al_dafx2025.pdf','Study')+'</div></section></div>';
}
function wireHarmonics(){
  const redrawPanel=()=>{
    const former=document.activeElement?.id;
    $('#dPanel').innerHTML=harmonicPanel();
    wireHarmonics();harmonicBars();
    if(former)document.getElementById(former)?.focus({preventScroll:true});
  };
  on('#dFixture',e=>{fixtureKey=e.target.value;redrawPanel()},'change');
  on('#dPair',e=>{diodePair=e.target.value;redrawPanel()},'change');
  modes('dWindow',id=>{windowMode=id;redrawPanel();document.querySelector('#dWindow button[aria-pressed=true]')?.focus({preventScroll:true})});
  all('.harmonic-setting').forEach(el=>el.onclick=()=>{stimulus=el.dataset.setting;redrawPanel();$('#dPanel')?.scrollIntoView({block:'start'})});
  on('#dplan',()=>save('harmonics.json',evidence.diodes.plan));
  on('#dproof',()=>save('paired-comparison.json',{setting:stimulus,fixture:fixtureKey,preset:diodePair,...measurementsPair(),source:diodeSource}));
}

let rfIndex='bandpass',incident='rp2040-e11';
function archive(){
  const cards=evidence.cards,p=cards[incident],summary=evidence.incidents.cases[incident];
  const rf=evidence.rf.cases[rfIndex],contract=rf.contract,w=rf.witness;
  const srm='https://github.com/ZiadHatab/srm-calibration/tree/0141813e80e4376f3129e9cd9efb169f536cc944/Microstrip_measurements';
  const labels={'rp2040-e11':'Converter','rp2350-e9':'Input leakage','pi4-cc':'USB-C power','poe-hat':'Load switch'};
  let facts='';
  if(incident==='rp2040-e11'){
    facts=pair('Coarse checks passed',ad.legacy_pass+' of 10 sweeps')+pair('Other RP2040 units',ad.transfer_hits+' of 3 failed')+pair('RP2350 comparisons',ad.comparison_pass+' of 5 passed')+pair('Observed boundaries',ad.observed_transition_codes.map(h=>fmt(h)).join(' · '));
  }else if(incident==='rp2350-e9'){
    facts=pair('Initial reading','Low')+pair('After release','Above 2 V')+pair('Reported path to ground','1 MΩ')+pair('Assumed resistance allowance','+10%')+pair('Implied load current','Above '+fmt(Math.floor(summary.implied_current_lower_ua*100)/100,2)+' µA')+pair('Specified maximum','1 µA');
  }else if(incident==='pi4-cc'){
    facts=p.rows.map(([k,passed])=>pair(k,passed?'Powered':'No power')).join('');
  }else{
    facts=pair('Original trip current','About '+p.trip_ma[0]+' mA')+pair('Modified trip current','About '+fmt(p.trip_ma[1])+' mA')+pair('Application screen',p.load_ma+' mA')+pair('Assumed allowance','±'+p.allowance_ma+' mA');
  }
  target.innerHTML=heading('Hardware archive','Nine nonlinear comparisons, four reported incidents and twelve RF records.')+
    '<div id="dPanel">'+harmonicPanel()+'</div><div class="section-heading"><h2>Documented incidents</h2>'+btn('cardfile',icon('download')+'Save incident')+'</div>'+
  `<div class="subnav">${entries(labels).map(([k,l])=>`<button class="inc" id="inc-${k}" data-id="${k}" aria-pressed="${k===incident}">${l}</button>`).join('')}</div>
   <div class="layout"><section class="block prose">
    <h2 class="reportname">${p.title}</h2><p>${p.requirement}</p>
    <h3>What passed</h3><p>${p.legacy}</p>
    <h3>What changed</h3><p>${p.miss}</p>
    <h3>Regression test</h3><p>${p.confirm}</p>
   </section><section class="block stack">${blockTitle('Reported observations')}
    <div>${facts}</div><p class="note">${p.limit}</p>
    <p class="source end">${link(p.source,'Manufacturer')} · ${link(p.independent,'External report')}</p></section></div>
    <div class="section-heading"><h2>Measured two-port responses</h2>
    <select id="rfcase" aria-label="RF measurement">${entries(evidence.rf.cases).map(([k,v])=>option(k,v.contract.title,k===rfIndex)).join('')}</select></div>
    <div class="layout"><section class="block">
    ${blockTitle(contract.title,legend([['','Forward'],['dash','Reverse']]))}
    <div class="figure" id="rftrace"></div>
    <p class="note gap">The shaded area is the application mask. A failed setting requires both directions beyond the same limit, including the allowance. ${rf.through?'The recorded quantity is the change relative to a measured through. Open circles mark the adaptive probes.':'Both traces come from one instrument.'}</p></section>
    <section class="block stack"><h2>${({application_miss:'Application limit missed',unresolved:'Unresolved',pass_at_samples:'Pass at recorded settings',legacy_blocked:'Original check blocked'})[rf.status]}</h2>
    <div>${pair('Original tests',rf.legacy.filter(x=>x.decision==='pass').length+' of '+rf.legacy.length+' passed')}
    ${rf.through?pair('Adaptive probes',fmt(rf.attempted.length)):''}${pair('Covered points',fmt(rf.tested))}${pair('Decisive misses',fmt(rf.failing))}${pair('Uncertain',fmt(rf.ambiguous))}
    ${pair('Added frequency',w?fmt(w.hz/1e6,3)+' MHz':'—')}
    ${w?pair('Forward / reverse',fmt(w.s21_db,2)+' / '+fmt(w.s12_db,2)+' dB')+pair('Clearance',fmt(w.clearance_db,2)+' dB'):''}</div>
    <p class="note">One setting costs one acquisition. Ties go to the largest clearance. These masks describe benchmark applications. No product compliance determination was made.</p>
    <div class="actions end">${btn('rfdownload','Save replay')}${rf.through?link(srm,'Microstrip source'):link('https://github.com/jankae/LibreVNA/tree/c813f1c193f40e271c90a1124acc6b20f6c529ef/Documentation/Measurements','LibreVNA source')}</div></section></div>`;
  wireHarmonics();
  all('.inc').forEach(el=>el.onclick=()=>{incident=el.dataset.id;restoreFocus(archive)});
  on('#cardfile',()=>save(incident+'.json',{...p,calculation:summary}));
  on('#rfcase',e=>{rfIndex=e.target.value;restoreFocus(archive)},'change');
  on('#rfdownload',()=>save(rfIndex+'.json',{contract,tests:rf.new_suite_hz,evidence:rf.through?'relative to the measured through, application screen':'measured replay, retrospective requirements',source:rf.through?srm:undefined,attempted:rf.attempted||[]}));
  redraw=()=>{
    harmonicBars();
    const points=rf.points,v=points.flatMap(q=>q.slice(1));
    const ymin=Math.min(...v)-0.08*(Math.max(...v)-Math.min(...v)),ymax=Math.max(...v)+0.08*(Math.max(...v)-Math.min(...v));
    const {x,y,finish,top,base,w:width}=frame($('#rftrace'),[points[0][0],points.at(-1)[0]],[ymin,ymax],['Transfer (dB)','Frequency (MHz)'],{xFmt:h=>fmt(h/1e6),yFmt:g=>fmt(g,ymax-ymin>10?0:1),top:40});
    let marks=contract.bands.map(b=>`<rect x="${x(b.lo)}" y="${y(b.maximum_db)}" width="${x(b.hi)-x(b.lo)}" height="${y(b.minimum_db)-y(b.maximum_db)}" fill="#fff" opacity=".07"/>`).join('');
    marks+=stroke(points.map(q=>[q[0],q[2]]),x,y,'guide')+stroke(points,x,y);
    if(rf.through)for(const h of rf.attempted){
      const q=points.find(q=>q[0]===h);
      marks+='<circle cx="'+x(h)+'" cy="'+y(q[1])+'" r="4" fill="var(--surface)" stroke="var(--ink)" stroke-width="1.3"/>';
    }
    let label='';
    if(w){
      marks+=line(x(w.hz),top,x(w.hz),base,'probe')+dot(x(w.hz),y(w.s21_db));
      label=axis(clamp(x(w.hz),70,width-72),30,fmt(w.hz/1e6,3)+' MHz','middle','label');
    }
    finish(marks,label);
  };redraw();
}
let noise='perturbed',split='heldout';
function benchmark(){
  const report=evidence.summary,ranked=entries(report[split][noise]).sort((a,b)=>b[1].hit_rate-a[1].hit_rate);
  const m=report[split][noise].rational,tot=report.totals,descriptions={rational:'Adaptive rational fit',edges:'Edges and gaps',log_grid:'Logarithmic grid',random:'Random log frequency'};
  const rows=entries(report.cases).filter(([k,r])=>r.split===split);
  const subtotal=sum(rows.map(([k,r])=>r.builds));
  const filters=tabs('split',[['heldout','Held-out families'],['development','Development']],split);
  const clean=noise==='ideal';
  target.innerHTML=heading('Agent benchmark',`${fmt(subtotal)} generated designs across ${rows.length} circuit families. Every policy receives at most eight new probes and three modeled seconds.`,btn('summary',icon('download')+'Save results'))+
   `<div class="line">${filters}${tabs('noise',[['ideal','Ideal'],['perturbed','With error']],noise)}</div>
    <div class="layout half space">
    <section class="block"><div class="line"><h2>Verified discoveries</h2><span class="dim">Fraction of eligible trials</span></div>
    <div class="bars gap">${ranked.map(([k,r])=>`<div><div class="line"><span>${descriptions[k]}</span><span class="num">${pct(r.hit_rate)}</span></div><div class="bar"><div class="${k==='rational'?'mainbar':''}" style="width:${r.hit_rate*100}%"></div></div></div>`).join('')}</div>
    <p class="note gap">${clean?'The randomized baseline uses eight seeds. The deterministic policies run once.':'Three matched error realizations per design. Errors are synthetic and bounded.'}</p>
    </section><section class="block">
    ${blockTitle('Adaptive rational fit',`<span class="dim">${fmt(m.episodes)} episodes</span>`)}
    <div class="values"><div><p>Verified trials</p><span class="kpi">${fmt(m.verified)} <span class="unit">/ ${fmt(m.positive_trials)}</span></span></div><div><p>Mean probes on failures</p><span class="measure">${fmt(m.mean_positive_calls,2)}</span></div></div>
    <div class="gap">${pair('Found on every run',fmt(m.always)+' of '+fmt(m.positive_designs)+' designs')}
    ${pair('Found at least once',fmt(m.ever)+' of '+fmt(m.positive_designs)+' designs')}
    ${pair('Alarms on passing controls',fmt(m.alarms)+' of '+fmt(m.control_trials))}
    ${pair('Unverified proposals across all trials',fmt(m.unsupported))}</div>
    <p class="note">The policy sees complex readings, legal bands and prices. A separate exhaustive check determines if the purchased setting actually exposes a violation with guard margin.</p></section></div>
    <div class="section-heading"><h2>Family results</h2><span class="dim">Models · select a circuit</span></div>
    <div class="block">${table(['Topology','Designs','Hidden failures','Agent hits','Extra tests','Added ms'],rows.map(([k,r])=>{
      const a=r.agents[noise].rational;
      return `<tr><td><button class="plain jump" data-f="${k}">${r.title} ${icon('next')}</button></td><td class="num">${fmt(r.builds)}</td><td class="num">${fmt(r.counts.counterexample||0)}</td><td class="num">${a.positive_trials?fmt(a.verified)+' / '+fmt(a.positive_trials):'—'}</td><td class="num">${r.tests}</td><td class="num">${fmt(r.suite_us/1000,3)}</td></tr>`;
    }).join(''))}</div>
    <div class="layout space">
    <section class="block prose"><h2>Across both splits</h2><p>${fmt(tot.counts.counterexample)} of ${fmt(tot.builds)} variants passed the original tests and had a decisive violation elsewhere. The shared suites need ${fmt(tot.tests)} extra tests across all families. Original tests stay in place.</p>
    <p>The added tests total ${fmt(tot.suite_us/1e6,3)} modeled seconds for one run per family. Running each failing build’s cheapest witness as a separate regression, including repeated settings, would total ${fmt(tot.naive_us/1e6,3)} seconds. Deduplication alone takes ${fmt(evidence.economy.distinct_us/1e6,3)} seconds. Greedy coverage takes ${fmt(evidence.economy.greedy_us/1e6,3)} seconds.</p>
    <p>All claims are conditional on the finite grids, model, costs and guards. These runs do not qualify a fabricated board.</p></section>
    <section class="block"><h2>Design accounting</h2><div class="gap">${entries(tot.counts).map(([k,v])=>pair(stateLabel[k],fmt(v))).join('')}${pair('Total',fmt(tot.builds))}</div></section></div>`;
  activePanel();
  const section=document.createElement('section');
  section.className='block space';
  const counts=evidence.external.outcomes;
  const ext=entries(evidence.external.cases).filter(([k,v])=>v.target.status==='application_miss');
  const local=entries(evidence.transfer.families).filter(([k,v])=>v.target==='application_miss');
  const wins=(group,agent)=>group.filter(([k,v])=>v.agents[agent][0].found).length;
  section.innerHTML=blockTitle('Where the policy missed',btn('external','Save measured replay'))+
  table(['Measured task','Adaptive fit','Edges and gaps','Diverse probes'],[['LibreVNA',local],['Microstrip',ext]].map(([label,t])=>'<tr><td>'+label+'</td>'+['rational','edges','diverse'].map(p=>'<td class="num">'+wins(t,p)+' / '+t.length+'</td>').join('')+'</tr>').join(''))+
  '<p class="gap">These two measured tasks use eight additional settings per sweep. The diverse policy was designed after seeing the first archive. On a separate set of seven microstrip records, two lines missed the application requirement at only two or three of 197 frequencies. The adaptive policies missed both. The exhaustive replay added 18.25 and 23.25 GHz.</p>'+
  '<p class="source gap">'+link('https://github.com/ZiadHatab/srm-calibration/tree/0141813e80e4376f3129e9cd9efb169f536cc944/Microstrip_measurements','Measured fixture')+' · Forward and reverse ratios to a through. One pre-existing failure, three unresolved lines and one passing line are excluded from this two-case score.</p>';
  target.append(section);
  on('#external',()=>save('measured-transfer.json',{microstrip:evidence.external,librevna:evidence.transfer,suites:evidence.rf_suites}));
  modes('noise',v=>{noise=v;benchmark()});
  modes('split',v=>{split=v;benchmark()});
  on('#summary',()=>save('nullbench-results.json',report));
  all('.jump').forEach(b=>b.onclick=()=>{selectCircuit(b.dataset.f);location.hash='circuits'});
}

// Use raw ngspice samples for the published grids. Draw the intervening
// response from the independent circuit equation, without connecting samples.
let filterPart='candidate',filterRule='weaver',sweepMode='original',sweepHz=1308,wideSweep=false;
const sweepNames={weaver:'Circuit Weaver',circuitci:'CircuitCI'};
function sweepGain(h,part=filterPart){
  const a=evidence.sweep.component,w=Math.PI*2*h,c=1e-7;
  if(part==='reference')return 1/Math.hypot(1,w*c*1000);
  const b=w*a.farad-1/(w*a.henry),g=1/a.parallel_ohm,z=g*g+b*b;
  return 1/Math.hypot(1+w*c*b/z,w*c*(1000+g/z));
}
const decibel=x=>20*Math.log10(x);
function sweepReading(part,rule,mode,h){
  const d=evidence.sweep,f=d[part],p=f[rule],old=p.grid,limit=decibel(p.threshold);
  const extra=mode==='original'?null:mode==='explore'?h:d[mode].hz;
  const probe=extra===null?null:mode==='explore'?sweepGain(extra,part):f[mode];
  const sampled=extra===null?old:[...old,[extra,decibel(probe)]].sort((a,b)=>a[0]-b[0]);
  const index=sampled.findIndex((x,i)=>i&&sampled[i-1][1]>limit&&x[1]<=limit);
  if(index<1)throw Error('Missing crossing');
  const [a,y]=sampled[index-1],[b,v]=sampled[index];
  const hz=a*(b/a)**((limit-y)/(v-y));
  const passed=rule==='weaver'?hz>=1580&&hz<=1605:hz>1400&&p.audit.original.level_db< -1&&p.audit.original.phase_deg< -20;
  return {hz,passed,old,sampled,limit,extra,probe,first:p.first,threshold:p.threshold};
}
function bandwidthPlot(){
  const el=$('#bplot'),m=sweepReading(filterPart,filterRule,sweepMode,sweepHz);
  const span=wideSweep?[1000,1720]:[1230,1395];
  const range=wideSweep?[-3.6,-1.15]:[-3.31,-1.65];
  const fr=frame(el,span,range,['Gain, dB','Frequency, Hz'],{height:290,desc:'Published grid samples and the continuous simulated response near the first bandwidth crossing',yFmt:v=>fmt(v,1)});
  const {x,y,finish,top,base,right,small}=fr;
  const [lo,hi]=span;
  const pts=Array.from({length:1501},(_,i)=>{const h=lo+(hi-lo)*i/1500;return [h,decibel(sweepGain(h))]});
  const samples=m.old.filter(([h])=>h>=lo&&h<=hi);
  const i=m.old.filter(([h])=>h<lo).length-1;
  const j=m.old.findIndex(([h])=>h>hi);
  const connection=m.old.slice(Math.max(i,0),j+1);
  let marks=line(x(lo),y(m.limit),right,y(m.limit),'probe');
  marks+=stroke(connection,x,y,'guide')+stroke(pts,x,y);
  for(const [h,v] of samples)marks+=dot(x(h),y(v),small?2.65:3.4);
  if(m.extra!==null){
    marks+=line(x(m.extra),top,x(m.extra),base,'bp-cursor');
    marks+='<circle cx="'+x(m.extra)+'" cy="'+y(decibel(m.probe))+'" r="5" class="bp-pick"/>';
  }
  const leftSide=m.extra>hi-(hi-lo)*.27;
  const caption=m.extra!==null?axis(x(m.extra)+(leftSide?-6:6),top+12,fmt(m.extra)+' Hz',leftSide?'end':'start','hot'):'';
  finish(marks,caption);
  function setSweep(h){
    sweepHz=clamp(Math.round(h),1230,1395);sweepMode='explore';bandwidthUpdate();
  }
  el.onclick=e=>{const v=fr.position(e);if(v>=1230&&v<=1395)setSweep(v)};
  $('#bhz').oninput=e=>setSweep(e.target.value);
}
function bandwidthUpdate(){
  const d=evidence.sweep,hero=filterPart==='candidate',original=sweepMode==='original';
  const rule=filterRule,m=sweepReading(filterPart,rule,sweepMode,sweepHz);
  const recipe=sweepMode==='bounded'?d.bounded:d.nominal;
  if(m.extra!==null)sweepHz=m.extra;
  $('#bhz').value=sweepHz;
  $('#bout').textContent=original?'No extra point':fmt(m.extra)+' Hz';
  all('#bstages button').forEach(b=>b.setAttribute('aria-pressed',String(sweepMode===b.dataset.mode)));
  $('#bmark').textContent=wideSweep?'Zoom to dip':'See full crossing';
  $('#bmeasure').innerHTML=blockTitle(sweepNames[rule],flag(m.passed?'pass':'fail'))+
    '<div class="values"><div><p>From the samples</p><span class="kpi">'+fmt(m.hz,2)+'</span> <span class="unit">Hz</span></div>'+
    '<div><p>First crossing</p><span class="measure">'+fmt(m.first,2)+'</span> <span class="unit">Hz</span></div></div>'+
    '<div>'+pair('Required',rule==='weaver'?'1,580 to 1,605 Hz':'Above 1,400 Hz')+pair('Grid size',fmt(m.sampled.length)+' points')+
    pair('Threshold',fmt(m.limit,4)+' dB')+
    (original?pair('Missed dip',hero?'Between grid points':'None on control'):pair('New reading',fmt(m.probe,6)+' V/V'))+'</div>'+
    '<p>'+(original?(hero?'The sampled result passes. A narrow dip crosses the limit early, then recovers before the next sample.':'The original one-pole filter passes. Both the sample estimate and the continuous result are inside the requirement.'):
      hero&& !m.passed?'The added sample moves the estimated crossing below the minimum. The shape of the curve stays the same.':hero?'This measurement misses the early crossing. Move it closer to the dip.':'The control still passes with the additional measurement.')+'</p>'+
    '<div class="actions end">'+btn('bapply',original?'Add '+fmt(d.nominal.hz)+' Hz':'Restore original','primary')+
    (!original&&sweepMode!=='explore'?btn('bsave',icon('download')+'Spot plan'):'')+'</div>';
  const tests=entries(sweepNames).map(([k,label])=>{
    const before=sweepReading(filterPart,k,'original',sweepHz),now=sweepReading(filterPart,k,sweepMode,sweepHz);
    return '<tr><td>'+label+'</td><td>'+fmt(before.hz,2)+'</td><td>'+fmt(now.hz,2)+'</td><td>'+fmt(now.first,2)+'</td><td>'+flag(now.passed?'pass':'fail')+'</td></tr>';
  });
  $('#btable').innerHTML=table(['Sampled test','Original Hz','Current Hz','First Hz','Current'],tests.join(''));
  const margin=m.extra===null?'':m.threshold-m.probe-recipe.guard;
  $('#bdetail').textContent=original?'Dots show existing samples. Slide the probe to try an additional point.':
    (sweepMode==='explore'?'Exploration uses the analytic model. ':fmt(recipe.cost_us/1000,3)+' ms of modeled test time. ')+
    'The '+recipe.recipe+' reading allows ±'+fmt(recipe.guard,3)+' V/V. '+
    (margin>0?'The added point clears the failure threshold by '+fmt(margin,6)+' V/V.':m.probe-recipe.guard>=m.threshold?'This point remains above the threshold.':'The allowance overlaps the limit.');
  on('#bapply',()=>{sweepMode=original?'nominal':'original';bandwidthUpdate();$('#bapply').focus({preventScroll:true})});
  on('#bsave',()=>save('lowpass-'+sweepMode+'.plan.json',d.plans[sweepMode]));
  bandwidthPlot();
}
function bandwidth(){
  const d=evidence.sweep;
  const policy=Object.keys(sweepNames).map(k=>option(k,sweepNames[k],filterRule===k)).join('');
  const controls='<select id="bcase" aria-label="Filter">'+option('candidate','RLC alternative',filterPart==='candidate')+option('reference','RC control',filterPart==='reference')+'</select>'+
    '<select id="brule" aria-label="Published sweep">'+policy+'</select>';
  target.innerHTML=heading('A dip between samples','Two published bandwidth checks pass this alternative design. One extra frequency reveals the missed crossing.',controls)+
   '<div class="layout"><section class="block">'+blockTitle('Low-pass response',legend([['','Circuit model'],['dash','Sample grid'],['dot','Original points']]))+
   tabs('bstages',[['original','Original'],['nominal',fmt(d.nominal.hz)+' Hz'],['bounded',fmt(d.bounded.hz)+' Hz'],['explore','Explore']],sweepMode)+
   '<div id="bplot" class="figure interactive gap"></div><div class="strip probefooter"><label for="bhz">Add a point</label><input id="bhz" type="range" min="1230" max="1395" step="1"><output id="bout"></output>'+
   btn('bmark','See full crossing','plain')+'</div><p id="bdetail" class="note gap"></p></section><section id="bmeasure" class="block stack" aria-live="polite"></section></div>'+
   '<div class="section-heading"><h2>Regrade both screens</h2><span class="dim">AC simulation · Every original point retained</span></div>'+
   '<div class="layout"><section class="block"><div id="btable"></div><p class="note gap">Circuit Weaver uses half power relative to the first reading. CircuitCI uses −3 dB and also checks gain and phase at 1 kHz. A single sample can reject this design without pinpointing the true crossing.</p></section>'+
   '<section class="block prose"><h2>What changed in the circuit?</h2><p>The original filter has a 1 kΩ resistor and a 100 nF capacitor. The alternative adds a parallel branch in series with the resistor. Its 330 µH coil, 45.199 µF capacitor and 220 Ω resistor create a sharp resonance.</p><p>Real losses and component variation can move or erase this dip. These are simulated tests.</p></section></div>'+
   '<div class="section-heading"><h2>Across '+fmt(d.total)+' new designs</h2><span class="dim">Generated alternatives · One circuit family</span></div>'+
   '<section class="block">'+blockTitle('Which failures can a fixed test expose?',btn('bproof',icon('download')+'Save evidence'))+
   '<p>'+fmt(d.eligible)+' designs passed both sampled screens. '+fmt(d.early)+' crossed both limits early. The table counts only failures with a test that beats the selected error allowance.</p><div class="gap">'+
   table(['Measurement policy','Detectable','Shared settings','Extra time','With 1 kHz','Both plans'],[['nominal','Nominal gain'],['bounded','Reading error and ±1 Hz']].map(([k,label])=>{
     const v=d.cover[k];return '<tr><td>'+label+'</td><td>'+v.alternatives+' / '+d.early+'</td><td>'+v.tests.length+'</td><td>'+fmt(v.cost_us/1e6,3)+' s</td><td>'+fmt(d.batches[k].cost_us/1e6,3)+' s</td><td>'+d.batches[k].parts.map((v,i)=>btn('bexp-'+k+'-'+i,'Part '+(i+1),'plain')).join(' · ')+'</td></tr>'
   }).join(''))+
   '</div><p class="note gap">The supplemental plans measure gain only. Keep both published sweeps and the phase check. Run both parts for a shared screen. Each starts with a 1 kHz check and stays within 80 records. Bench calibration remains open.</p></section>'+
   '<p class="source gap">'+link(d.weaverURL,'Circuit Weaver example')+' · '+link(d.ciURL,'CircuitCI example')+' · The first example’s numerical helpers ran on the raw sweeps. The second check uses an independent implementation. The original RC control passes.</p>';
  modes('bstages',m=>{sweepMode=m;bandwidthUpdate()});
  on('#bcase',e=>{filterPart=e.target.value;bandwidthUpdate()},'change');
  on('#brule',e=>{filterRule=e.target.value;bandwidthUpdate()},'change');
  on('#bmark',()=>{wideSweep=!wideSweep;bandwidthPlot();$('#bmark').textContent=wideSweep?'Zoom to dip':'See full crossing'});
  for(const mode of ['nominal','bounded'])d.batches[mode].parts.forEach((item,i)=>on('#bexp-'+mode+'-'+i,()=>save('lowpass-'+item.file,d.plans[item.file])));
  on('#bproof',()=>save('bandwidth-evidence.json',{checked:d.audit,early:d.early,coverage:d.cover}));
  redraw=bandwidthPlot;bandwidthUpdate();
}


let bookText='',bookTrack='all',bookMode='all',bookPage=0;
const trackLabels={passive:'Passive models',active:'Active models',sweep:'Published sweeps',adc:'Converter ramps',rf:'LibreVNA',lines:'Microstrip',diode:'Diodes',incident:'Historical reports'};
const bookTerms={...stateLabel,both_early:'Both crossings early',neither_early:'No early crossing',legacy_blocked:'Original blocked',pass_at_samples:'Sampled pass',plateau:'Plateau',application_miss:'Application miss',pass:'Pass',documented:'Documented incident'};
const bookMiss=x=>['counterexample','application_miss','both_early','plateau'].includes(x.outcome);
const bookFilter=q=>{
  const term=q.trim().toLowerCase();
  return evidence.casebook.filter(x=>{
    const track=x.case_id.split('/')[0];
    const pass=bookMode==='all'||(bookMode==='miss'&&bookMiss(x))||(bookMode==='blocked'&&x.original!=='pass'&&track!=='incident')||
      (bookMode==='uncertain'&&['legacy_uncertain','unresolved'].includes(x.outcome))||
      (bookMode==='measurement'&&x.evidence==='archived measurement');
    return pass&&(bookTrack==='all'||track===bookTrack)&&(!term||[x.case_id,trackLabels[track],bookTerms[x.outcome],x.experiment,x.bounded,x.plan_scope].join(' ').toLowerCase().includes(term));
  })
};
function reviewCase(item){
  const el=$('#bookDetail');
  const fields=item.case_id.split('/'),track=fields[0];
  const show=track==='passive'||track==='adc'||track==='rf'||track==='lines'||track==='diode'||track==='incident'||item.case_id==='sweep/p311-330-220';
  const setting=(test,cost)=>test?test+(cost?' · '+fmt(cost/1000,3)+' ms':''):'—';
  const help=track==='sweep'?'Probe prices exclude the original grids. The one-kilohertz anchor must be checked separately.':
    track==='active'?'Simulation only. The active filter model cannot use the passive fixture.':
    track==='passive'?'Test prices are modeled. A bounded probe requires an original pass and assumes fixed components.':
    track==='incident'?'This is a source-backed reconstruction. It is excluded from agent scores.':'This application check uses archived data. No live instrument is connected.';
  el.innerHTML=blockTitle(trackLabels[track],btn('bmeta',icon('download')+'Record'))+
    '<h3 class="key">'+item.case_id+'</h3><div class="gap">'+pair('Evidence',item.evidence)+pair('Original',item.original)+pair('Result',bookTerms[item.outcome]||item.outcome)+
    pair('Cohort',item.cohort)+pair('Test',setting(item.experiment,item.repeat_us))+
    (item.bounded?pair('With error',setting(item.bounded,item.bounded_us)):'')+
    pair('Confirmation',item.confirmation)+(item.plan_scope?pair('Scope',item.plan_scope):'')+'</div>'+
    '<p class="note gap">'+help+'</p>'+(show?'<div class="actions gap">'+btn('bopen',icon('next')+'Inspect case','primary')+'</div>':'')+
    '<h3 class="gap">Extract the evidence locally</h3><pre>python3 -m tools.catalogue --case '+item.case_id+' --out build/'+item.case_id.replaceAll('/','-')+'</pre>'+
    '<p class="note">Run from the full project folder. Read-only exports preserve the original files. The downloaded record contains metadata and a digest.</p>';
  on('#bmeta',()=>save(item.case_id.replaceAll('/','-')+'.json',item));
  on('#bopen',()=>{
    if(track==='passive'){selectCircuit(fields[1],fields[2]);location.hash='circuits'}
    else if(track==='sweep'){filterPart='candidate';sweepMode='original';location.hash='sweep'}
    else if(track==='adc'){device=fields[1];probeX=null;mode='aligned';location.hash='converter'}
    else{
      if(track==='diode'){fixtureKey=fields[1];diodePair=fields[2];stimulus='100Hz-1V';windowMode='first'}
      else if(track==='incident')incident=fields[1];
      else rfIndex=fields[1];
      location.hash='evidence';
    }
  });
}
function bookList(){
  const subset=bookFilter(bookText),size=10,start=bookPage*size,rows=subset.slice(start,start+size);
  const body=rows.map((x,i)=>'<tr><td><button type="button" class="plain num bkey" data-i="'+i+'" aria-pressed="'+(!i)+'">'+x.case_id+'</button></td>'+
    '<td>'+bookTerms[x.outcome]+'</td><td>'+(x.experiment||'—')+'</td><td>'+(x.repeat_us?fmt(x.repeat_us/1000,3):'—')+'</td></tr>').join('');
  $('#bookRows').innerHTML=rows.length?table(['Case','Result','Test','Added ms'],body):'<p class="gap">No matching records. Try a different track or clear the search.</p>';
  $('#bookCount').textContent=rows.length?fmt(start+1)+'–'+fmt(start+rows.length)+' of '+fmt(subset.length):'0 matches';
  $('#bprev').disabled=!bookPage;
  $('#bnext').disabled=start+size>=subset.length;
  $('#bexport').disabled=!rows.length;
  if(rows.length)reviewCase(rows[0]);else $('#bookDetail').innerHTML='<h2>Case details</h2><p class="gap">Select a record from the index.</p>';
  all('.bkey').forEach(b=>b.onclick=()=>{
    all('.bkey').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
    reviewCase(rows[+b.dataset.i]);
  });
  $('#bexport').onclick=()=>save('nullbench-selection.json',{kind:'evaluator labels',cases:subset});
}
function casebook(){
  target.innerHTML=heading('Casebook',fmt(evidence.casebook.length)+' records across eight tracks. Some refer to the same devices. Keep track totals separate.',btn('bexport',icon('download')+'Save selection'))+
    '<div class="actions book-query"><input type="search" id="bookQuery" aria-label="Find a record" placeholder="Find a case, setting or result">'+
    '<select id="bookTrack" aria-label="Track">'+entries({all:'All tracks',...trackLabels}).map(([k,v])=>option(k,v,k===bookTrack)).join('')+'</select>'+
    '<select id="bookMode" aria-label="Scope">'+entries({all:'All records',miss:'Missed requirements',blocked:'Blocked initially',uncertain:'Unresolved or uncertain',measurement:'Measured archives'}).map(([k,v])=>option(k,v,k===bookMode)).join('')+'</select>'+btn('breset','Clear','plain')+'</div>'+
    '<div class="layout space"><section class="block">'+blockTitle('Evaluator index','<span class="note">Keep labels out of agent inputs</span>')+
    '<div id="bookRows"></div><div class="line gap">'+btn('bprev',icon('back')+'Previous','plain')+'<span id="bookCount" class="num" aria-live="polite"></span>'+btn('bnext','Next'+icon('next'),'plain')+
    '</div></section><section id="bookDetail" aria-live="polite" class="block"></section></div>';
  $('#bookQuery').value=bookText;
  on('#bookQuery',e=>{bookText=e.target.value;bookPage=0;bookList()},'input');
  on('#bookTrack',e=>{bookTrack=e.target.value;bookPage=0;bookList()},'change');
  on('#bookMode',e=>{bookMode=e.target.value;bookPage=0;bookList()},'change');
  on('#bprev',()=>{if(bookPage)bookPage--;bookList()});
  on('#bnext',()=>{if(!$('#bnext').disabled)bookPage++;bookList()});
  on('#breset',()=>{bookPage=0;bookText='';bookTrack=bookMode='all';casebook();$('#bookQuery').focus()});
  bookList();
}
function method(){
  const audit=evidence.audit,sp=evidence['ngspice-summary'],ts=evidence.summary.totals;
  target.innerHTML=heading('Evidence and limits','One lab for replaying archived measurements, testing models and exporting experiments.')+
   `<div class="layout"><section class="block prose"><h2>Two different questions</h2>
    <p>Given a schematic, what is the least expensive test that exposes its failure? Given only readings, what should an agent measure next? The first question has an exact answer on the stated grid. The second is an experiment under a budget.</p>
    <h3>Which checks are permanent?</h3><p>Every original assertion is retained. A new test sets a frequency and measurement recipe. It checks a public limit on any future design, without inspecting the component that caused the failure.</p>
    <h3>Why the high capture count?</h3><p>Recipes acquire two or six full two-channel records. The guard is an assumed absolute error in voltage ratio. It must cover calibration and repeatability. Only an interval entirely beyond the limit qualifies as a failure.</p>
    <h3>How is the grid checked?</h3><p>Rooted spanning forests give an exact rational transfer model with a fixed approximation to 2π. Polynomial sign bounds rule out whole ranges. A separate star–mesh solver sweeps every integer setting. ngspice rechecks the original tests and the selected counterexamples.</p>
    <h3>Where does this stop?</h3><p>Linear passive networks omit saturation, temperature, tolerances, transients and many parasitics. Narrow failures between integer settings can remain hidden. No live device was connected here. For a bench result, repeat a fixed plan on a known-good reference and the device under test in two independent setups.</p></section>
    <section class="block"><div class="line"><h2>Verification record</h2><a href="#cases">Open casebook</a></div><div class="gap">${pair('Grid decisions',fmt(audit.settings_checked))}${pair('Designs',fmt(audit.all_builds))}${pair('Simulation decks',fmt(sp.decks))}${pair('AC readings',fmt(sp.tones))}${pair('Model witnesses',fmt(sp.counterexamples))}${pair('Archived conversions',fmt(ad.conversions))}${pair('Fresh hardware runs','0')}</div>
    <div class="gap"><h3>Start locally</h3><pre>python3 -m nullbench analyze \\
  examples/ridge.json --out run</pre><p class="note">Run this from the project directory. The new folder contains the suite, test plans, SPICE decks and proof report.</p></div>
    <div class="actions gap">${btn('audit',icon('download')+'Grid audit')}${btn('spice','SPICE results')}</div>
    </section></div>
    <div class="section-heading"><h2>Sources</h2></div><section class="block">
    ${entries(evidence.cards).map(([k,p])=>pair(p.title,link(p.source,'Manufacturer')+' · '+link(p.independent,'Independent account'))).join('')}
    ${pair('ADC sweeps',link(evidence.cards['rp2040-e11'].observations,'Measurement repository'))}
    ${pair('RF sweeps',link('https://github.com/jankae/LibreVNA/tree/c813f1c193f40e271c90a1124acc6b20f6c529ef/Documentation/Measurements','LibreVNA'))}
    ${pair('Public Sans and IBM Plex Mono',link('https://openfontlicense.org/','SIL Open Font License'))}
    ${pair('Physical diode recordings',link('https://github.com/frantic0/dafx25/tree/36c9cf56381c86d862fab640ee6b6005cb965863','DAFx 2025'))}
    ${pair('Published sweep checks','<a href="#sweep">Bandwidth replay</a>')}
    <p class="note">The historical screens are reconstructed. Manufacturer documents and independent observations establish the underlying incidents. Published data are credited in the accompanying project.</p>
    </section>`;
  const extra=document.createElement('section');
  extra.className='block space prose';
  const rounds=evidence.evolution;
  extra.innerHTML='<h2>After a repair to the suite</h2><p>Two fresh batches of components tested the saved Ridge suite. Each generation preserves every earlier setting. A new test can be added only for a definite escape.</p><div class="gap">'+table(['Batch','Builds','Already caught','Uncertain','Escapes','New tests'],rounds.map(r=>'<tr><td>Round '+r.generation+'</td><td>'+r.builds+'</td><td>'+r.already_caught+'</td><td>'+r.existing_overlap+'</td><td>'+r.newly_caught.length+'</td><td>'+r.new_probes+'</td></tr>').join(''))+'</div><h3>A hard limit on blind search</h3><p>The resonator challenge has '+evidence.stress.hypothesis_count+' candidate centers. Outside its own band, each device can look exactly like the reference within the allowed error. With a uniform hidden center, eight probes can expose at most '+pct(evidence.stress.worst_case_cap)+'. A policy given the public list attained that bound. The generic policies found none on this seed.</p><div class="actions gap">'+btn('hard','Save challenge')+btn('rounds','Save history summary')+'</div>';
  target.append(extra);
  const reserve=document.createElement('section');
  reserve.className='block space prose';
  const study=evidence.sensitivity,margin=evidence.margins.reserve.totals,extraCost=evidence.margins.extension.totals;
  reserve.innerHTML=blockTitle('How much does a reliable reading cost?',btn('sensitivity','Save error study'))+
    '<p>The '+fmt(study.builds)+' cheapest individual probes leave little room for error. A reading error alone can erase '+fmt(study.first_limitation.reading)+' failures. The other '+fmt(study.first_limitation.band_edge)+' probes sit at a band edge. A ±1 Hz source can move them outside the contract.</p>'+
    '<p>With component values fixed, '+fmt(margin.feasible)+' designs have an alternative probe that survives both errors. For '+fmt(margin.guaranteed)+', the original checks also pass throughout. The median extra time is '+fmt(study.median_premium_us)+' µs per probe. '+fmt(margin.no_robust_setting)+' designs have no guaranteed setting in the menu.</p>'+
    '<div class="gap">'+table(['Suite','Added tests','Modeled time','With a guaranteed probe'],[['Nominal',ts.tests,ts.suite_us,margin.nominal_suite_catches],['With error',margin.tests,margin.suite_us,margin.feasible],['Keep and extend',ts.tests+extraCost.tests,ts.suite_us+extraCost.suite_us,margin.feasible]].map(([title,n,cost,covered])=>'<tr><td>'+title+'</td><td>'+fmt(n)+'</td><td>'+fmt(cost/1e6,3)+' s</td><td>'+fmt(covered)+' / '+fmt(study.builds)+'</td></tr>').join(''))+'</div>'+
    '<p class="note gap">Counts sum one suite per family. Each new window must stay inside one band and pass on its reference. Original acceptance tests are included unchanged in every option. Electrical calibration remains open.</p>';
  target.append(reserve);
  on('#sensitivity',()=>save('reading-error.json',{...study,studies:evidence.margins}));
  on('#hard',()=>save('narrow-resonators.json',evidence.stress));
  on('#rounds',()=>save('suite-history.json',rounds));
  on('#audit',()=>save('grid-audit.json',audit));
  on('#spice',()=>save('ngspice-summary.json',sp));
}
const routes={cases:['Casebook',casebook],converter:['Converter replay',converter],circuits:['Circuit lab',circuits],sweep:['Bandwidth replay',bandwidth],evidence:['Hardware archive',archive],benchmark:['Agent benchmark',benchmark],method:['Methods and sources',method]};
function render(){
  const where=evidence.custom?'circuits':Object.hasOwn(routes,location.hash.slice(1))?location.hash.slice(1):'converter';
  const [title,draw]=routes[where];
  document.title='Nullbench · '+title;$('#context').textContent=title;
  for(const a of all('.rail a')){a.removeAttribute('aria-current');if(a.hash==='#'+where)a.setAttribute('aria-current','page')}
  redraw=()=>{};draw();window.scrollTo(0,0);
}
window.addEventListener('hashchange',()=>{render();target.focus({preventScroll:true})});
let frameRequest;
window.addEventListener('resize',()=>{cancelAnimationFrame(frameRequest);frameRequest=requestAnimationFrame(()=>redraw())});
function crossCheck(){
  const total=evidence.summary.totals;
  if(evidence.custom)return;
  if(total.builds!==sum(Object.values(total.counts))||total.counts.counterexample!==evidence.audit.confirmed)throw Error('Benchmark totals differ');
  for(const [key,r] of entries(recs)){
    const [a,b]=r.added.duty;
    const changes=r.groups[b-r.origin].map((v,i)=>(v-r.groups[a-r.origin][i])/2);
    if(changes.some((v,i)=>v!==r.added.delta[i]))throw Error('ADC readings differ for '+key);
  }
  for(const c of Object.values(evidence.cases)){
    for(const r of Object.values(c.builds)){
      if(r.reserve?.witness){
        const q=r.reserve.witness;
        if([-1,0,1].some(df=>gradeGain(specAt(c.spec,q.hz),gain(r,q.hz+df),2*q.guard)!=='fail'||gradeGain(specAt(c.spec,q.hz),gain(c.control,q.hz+df),2*q.guard)!=='pass'))throw Error('Bounded test check failed');
      }
      if(r.witness&&Math.abs(gain(r,r.witness.hz)-r.witness.gain)>1e-7)throw Error('Circuit calculation differs');
    }
  }
}
try {crossCheck();if(evidence.custom)selectCircuit(Object.keys(evidence.cases)[0]);render()}catch(error){
  target.innerHTML='<h1>Replay unavailable</h1><p>Embedded evidence did not pass its checks. Regenerate the lab from the project.</p>';
  console.error(error);
}
