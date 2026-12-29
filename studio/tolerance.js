'use strict';
// A specimen is fixed during its sequence. The map samples one resistance slice.
// Only the separately verified certificate makes the all-values claim.
const panelData=evidence.discovery.variation;
let experiment='match',modeSix=false,delta=[-28,-28,-28],pin=0,heatCache=null;
function designTabs(active){
  const t=(url,text,k)=>'<a href="#'+url+'" '+(active===k?'aria-current="page"':'')+'>'+text+'</a>';
  return '<nav class="subnav lesson-tabs" aria-label="Design experiments">'+
    t('tolerance','Tolerances','example')+t('designer','Design search','design')+t('width','Measured ADC','width')+t('cases','Casebook','case')+'</nav>';
}
function specimenValues(d,offsets){
  return d.parts.map((p,i)=>p[3]*(1+offsets[i]*[5,10,5][i]/10000));
}
function specimenModel(d,offsets){
  return parameterModel(d,d.parts[2][2],...specimenValues(d,offsets));
}
function toleranceRead(s,net,t){
  const u=s.recipes.find(r=>r.name===t.recipe).guard,b=specAt(s,t.hz);
  const g=gain(net,t.hz);
  return {t,b,g,u,decision:gradeGain(b,g,u),gap:Math.max(b.minimum>0?b.minimum-g:-Infinity,g-b.maximum)-u};
}
function toleranceGrade(rows){
  return rows.some(q=>q.decision==='fail')?'fail':rows.every(q=>q.decision==='pass')?'pass':'uncertain';
}
function toleranceReading(d,offsets){
  const net=specimenModel(d,offsets);
  const rows=tests=>tests.map(t=>toleranceRead(d.spec,net,t));
  return {net,sample:rows(d.seed),full:rows(d.sequence),old:rows([...d.prior.legacy,...d.prior.added])};
}
function bestHit(rows){
  return rows.reduce((best,r,i)=>r.gap>rows[best].gap?i:best,0);
}
function unitCase(d,offsets){
  const vs=specimenValues(d,offsets),added=d.parts.map((p,i)=>[...p.slice(0,3),vs[i]]);
  const specimen=d.control_text.slice(0,-1)+','+JSON.stringify(added).slice(1);
  return '{"format":"nullbench/1","spec":'+d.spec_text+',"reference":'+d.control_text+',"builds":{"specimen":'+specimen+'}}'+'\n';
}
function plotWindow(){
  return experiment==='match'?[11100,14900,.30,.81]:[29300,38300,.55,1.065];
}
function tolChart(){
  const d=panelData[experiment],v=toleranceReading(d,delta),rows=modeSix?v.full:v.sample,selected=rows[pin];
  const [a,b,lo,hi]=plotWindow(),band=selected.b;
  const el=$('#driftPlot'),parent=evidence.cases[experiment].control;
  const {x,y,base,left,right,top,position,finish,small}=frame(el,[a,b],[lo,hi],['Gain, V/V','Frequency, kHz'],{
    height:273,xFmt:q=>fmt(q/1000,q%1000?1:0),yFmt:q=>fmt(q,2),
    desc:'Simulated transfer and '+rows.length+' proposed readings. The line outside the allowed range exposes the gap.'});
  const trace=m=>stroke(Array.from({length:741},(_,j)=>{const h=a+(b-a)*j/740;return [h,gain(m,h)]}),x,y,m===parent?'guide':'wave');
  const above=y(band.maximum),below=y(band.minimum);
  let marks='<rect x="'+left+'" y="'+above+'" width="'+(right-left)+'" height="'+(below-above)+'" fill="var(--accent)" opacity=".08"/>'+
    line(left,above,right,above,'probe')+line(left,below,right,below,'probe')+trace(parent)+trace(v.net);
  const pt=x(selected.t.hz);
  marks+=line(pt,top,pt,base,'bp-cursor');
  for(const q of rows){
    const cx=x(q.t.hz),cy=y(q.g);
    marks+='<circle class="picked-'+q.decision+'" cx="'+cx+'" cy="'+cy+'" r="'+(small?4:5)+'"/>';
    if(q===selected)marks+='<circle class="selected-probe" cx="'+cx+'" cy="'+cy+'" r="8"/>';
  }
  const label=axis(clamp(pt,left+36,right-36),top-7,fmt(selected.t.hz)+' Hz','middle','hot');
  finish(marks,label);
  el.onclick=e=>{
    const target=position(e);
    pin=rows.reduce((best,r,i)=>Math.abs(target-r.t.hz)<Math.abs(target-rows[best].t.hz)?i:best,0);
    tolUpdate(false);
  };
}
function heatData(d,ohm){
  const kind=experiment+'-'+ohm;
  if(heatCache?.kind===kind)return heatCache;
  const nx=51,ny=31;
  const grid=[];
  const stats={pass:0,fail:0,uncertain:0};
  let escaped=null;
  for(let j=0;j<ny;j++){
    const row=[];
    for(let i=0;i<nx;i++){
      const offsets=[ohm,Math.round(-100+i*200/(nx-1)),Math.round(100-j*200/(ny-1))];
      const net=specimenModel(d,offsets),r=d.seed.map(t=>toleranceRead(d.spec,net,t));
      const verdict=toleranceGrade(r),gap=Math.max(...r.map(q=>q.gap));
      stats[verdict]++;row.push(verdict);
      if(!escaped||gap<escaped.gap)escaped={offsets,gap,verdict};
    }
    grid.push(row);
  }
  heatCache={kind,stats,nx,ny,grid,escaped};
  return heatCache;
}
function tolMap(){
  const d=panelData[experiment],el=$('#driftMap'),{nx,ny,grid,stats}=heatData(d,delta[0]);
  const w=Math.max(224,el.clientWidth),h=186,x0=39,x1=w-18,y0=22,y1=h-36,dx=(x1-x0)/nx,dy=(y1-y0)/ny;
  const end=(x,p,n)=>x+p*n;
  let svg='<svg viewBox="0 0 '+w+' '+h+'" role="img" aria-label="Simulated four-test outcomes at '+fmt(nx*ny)+' settings at the current resistance. The white ring marks the selected unit.">'+
    axis(0,14,'Capacitance change','start','label');
  const groups={pass:'',fail:'',uncertain:''};
  for(let j=0;j<ny;j++){
    for(let i=0;i<nx;){
      const start=i,value=grid[j][i];
      while(i<nx&&grid[j][i]===value)i++;
      groups[value]+='M'+end(x0,dx,start).toFixed(2)+' '+end(y0,dy,j).toFixed(2)+'h'+((i-start)*dx+.06).toFixed(2)+'v'+(dy+.09).toFixed(2)+'H'+end(x0,dx,start).toFixed(2)+'Z';
    }
  }
  for(const [cls,path] of entries(groups))if(path)svg+='<path d="'+path+'" class="cell-'+cls+'"/>';
  for(const [p,L,C] of [[0,'−10%','+5%'],[.5,'0','0'],[1,'+10%','−5%']]){
    svg+=axis(x0+dx/2+(nx-1)*p*dx,y1+16,L)+axis(x0-6,y0+dy/2+(ny-1)*p*dy+4,C,'end');
  }
  const cx=x0+dx/2+(delta[1]+100)/200*(nx-1)*dx,cy=y0+dy/2+(100-delta[2])/200*(ny-1)*dy;
  svg+=axis(x1,h-1,'Inductance change','end','label')+'<circle cx="'+cx+'" cy="'+cy+'" r="6" class="map-halo"/><circle cx="'+cx+'" cy="'+cy+'" r="6" class="map-spot"/></svg>';
  el.innerHTML=svg;
  el.onclick=e=>{
    const rect=el.getBoundingClientRect(),tx=(e.clientX-rect.left)*w/rect.width,ty=(e.clientY-rect.top)*h/rect.height;
    if(!Number.isFinite(ty)||tx<x0||tx>x1||ty<y0||ty>y1)return;
    const i=clamp(Math.floor((tx-x0)/dx),0,nx-1),j=clamp(Math.floor((ty-y0)/dy),0,ny-1);
    delta=[delta[0],Math.round(-100+i*200/(nx-1)),Math.round(100-j*200/(ny-1))];tolUpdate();
  };
  $('#mapCounts').innerHTML=[['pass','pass'],['uncertain','overlap'],['fail','fail']].map(([k,title])=>
    '<span><i class="marker cell-'+k+'"></i>'+fmt(stats[k])+' '+title+'</span>').join('');
}
function tolUpdate(reselect=true){
  const d=panelData[experiment],v=toleranceReading(d,delta),rows=modeSix?v.full:v.sample;
  if(reselect)pin=bestHit(rows);
  const q=rows[pin],p=toleranceGrade(v.sample),a=toleranceGrade(v.old),b=toleranceGrade(v.full);
  if(a!=='pass'||b!=='fail')throw Error('Simulated unit disagrees with tolerance certificate');
  const [r,l,c]=specimenValues(d,delta);
  [r,l,c].forEach((_,i)=>{
    $('#part-'+i).value=delta[i];
    $('#partOut-'+i).textContent=[fmt(r,2)+' Ω',fmt(l*1000,3)+' mH',fmt(c*1e9,5)+' nF'][i];
  });
  $('#fourBtn').setAttribute('aria-pressed',String(!modeSix));
  $('#sixBtn').setAttribute('aria-pressed',String(modeSix));
  const toneLabel=modeSix?'Six extra settings':'Four extra settings';
  $('#toleranceVerdict').innerHTML=pair('Installed suite · '+v.old.length+' settings',flag(a))+
      pair('Add the four corner probes',flag(p))+
      pair('Add the six certified probes',flag(b));
  $('#readingRow').innerHTML='<div class="picked-line"><span class="num">'+fmt(q.t.hz)+' Hz</span>'+flag(q.decision)+
      '<span><strong>'+fmt(q.g,5)+'</strong> ± '+fmt(q.u,3)+' V/V</span>'+
      '<span class="dim">Allowed '+fmt(q.b.minimum,3)+' to '+fmt(q.b.maximum,3)+'</span></div>';
  $('#driftRead').innerHTML=blockTitle(toneLabel,flag(toleranceGrade(rows)))+
    '<div class="values"><div><p>Added test time</p><span class="kpi">'+fmt((modeSix?d.cost_us:d.seed_us)/1000,3)+'</span> <span class="unit">ms</span></div>'+
    '<div><p>Failing probes</p><span class="measure">'+rows.filter(q=>q.decision==='fail').length+' / '+rows.length+'</span></div></div>'+
    '<p class="gap">'+(modeSix?'One of these six settings must fail for every unit in the specified range. Different units can fail at different frequencies.':
      p==='pass'?'The unit passes all four. They miss the '+(experiment==='match'?'peak above the upper limit.':'dip below the lower limit.'):
      p==='uncertain'?'A reading overlaps the limit. These four settings cannot establish a failure on this unit.':
      'These four settings catch this unit. Select another position on the map to look for a miss.')+'</p>';
  $('#tolAction').textContent=modeSix?'Show the four-test check':'Apply six-test check';
  $('#probeList').innerHTML=rows.map((v,i)=>'<button id="probeAt-'+i+'" class="probe-at" aria-pressed="'+(i===pin)+'">'+fmt(v.t.hz)+' Hz '+flag(v.decision)+'</button>').join('');
  rows.forEach((q,i)=>on('#probeAt-'+i,()=>{pin=i;tolUpdate(false);$('#probeAt-'+i).focus({preventScroll:true})}));
  tolChart();tolMap();
}
function tolerance(){
  const d=panelData[experiment];
  const selector='<select id="demoSelect" aria-label="Experiment">'+option('match','Matching network',experiment==='match')+option('tank','Parallel resonator',experiment==='tank')+'</select>';
  const header=heading('A failure between test points','Vary three parts. Compare tests chosen on nine samples with tests that cover every allowed value.',selector+btn('openDesign','Explore designs '+icon('next')));
  const controls=['Series loss · ±5%','Inductance · ±10%','Capacitance · ±5%'].map((label,i)=>
      '<label class="adjust"><span>'+label+'</span><input id="part-'+i+'" aria-label="'+label+'" type="range" min="-100" max="100" value="'+delta[i]+'"><output id="partOut-'+i+'"></output></label>').join('');
  target.innerHTML=designTabs('example')+header+
    '<div class="layout"><section class="block intro-chart">'+blockTitle('Simulated voltage ratio',legend([['','Current unit'],['dash','Control']]))+
    '<div class="subnav tight" id="trialSwitch">'+btn('fourBtn','Four probes')+btn('sixBtn','Six probes')+'</div>'+
    '<div class="figure interactive" id="driftPlot"></div><div id="readingRow" aria-live="polite"></div>'+
    '<div class="actions gap" id="probeList"></div><p class="note gap">Select a point to read it. The tinted band is allowed. The plot shows the part of the response near the failure.</p></section>'+
    '<section class="block stack intro-outcome"><div id="driftRead" aria-live="polite"></div><div id="toleranceVerdict"></div>'+
    btn('tolAction','Apply six-test check','primary')+'<p class="note">Each choice adds to the same installed suite. Time is modeled per pass. No bench is connected.</p></section></div>'+
    '<div class="section-heading"><h2>Which units get through?</h2><span class="dim">Select a cell or change a component</span></div>'+
    '<div class="layout"><section class="block"><div class="line">'+blockTitle('Four-probe results')+btn('findLeak','Find a miss','plain')+'</div>'+
    '<div id="driftMap" class="figure interactive"></div><div class="keyline" id="mapCounts"></div>'+
    '<p class="note gap">Each cell is one simulation with the selected resistance. The white ring marks your selection. This slice contains 1,581 samples.</p></section>'+
    '<section class="block">'+blockTitle('New branch',btn('restoreLesson','Replay example','plain'))+controls+
    '<div class="actions gap">'+btn('originalValues','Nominal values','plain')+btn('downloadUnit',icon('download')+'Save unit')+'</div>'+
    '<p class="note gap">Only the three new components change. Existing values and loading stay fixed. All measurements on this page are simulated.</p></section></div>'+
    '<div class="section-heading"><h2>Why six?</h2><span class="dim">'+fmt(d.cost_us/1000,3)+' ms · minimum fixed cost</span></div>'+
    '<div class="layout"><section class="block prose"><p>Four settings reject all eight combinations of extreme component values and the nominal unit. The search then found '+(d.support-9)+' more units that exposed gaps as the suite evolved.</p>'+
    '<p>Any successful fixed suite has to reject all '+d.support+' units. They rule out every cheaper combination. The circuit proof divides the continuous range into '+d.regions+' regions. Every region has at least one guaranteed rejection among the six settings.</p>'+
    '<p>The proof allows ±1 Hz of source error and measurement error up to the reading allowance. It applies to the specified linear circuit. Changes to the parent, layout or settling require separate checks.</p></section>'+
    '<section class="block stack">'+blockTitle('Export the experiment')+
    '<p>The suite includes the installed checks and the six extra settings. The instrument plan requires a reviewed fixture and a commissioned profile.</p>'+
    '<div class="actions">'+btn('saveSeed','Four-probe suite')+btn('saveWhole','Six-probe suite')+btn('saveWholePlan',icon('download')+'Instrument plan')+'</div>'+
    '<p class="note">Use Save unit above to test the chosen component values against both suites in the local runner.</p></section></div>';
  for(const el of all('.rail a'))if(el.hash==='#designer')el.setAttribute('aria-current','page');
  const change=flag=>{modeSix=flag;tolUpdate()};
  const example=()=>{delta=Array(3).fill(panelData[experiment].validation.offset_pct);change(false)};
  on('#demoSelect',e=>{experiment=e.target.value;modeSix=false;delta=Array(3).fill(panelData[experiment].validation.offset_pct);restoreFocus(tolerance)},'change');
  on('#openDesign',()=>{if(allBranches[experiment]){subject=experiment;useRow(allBranches[subject].focus);extraNote=''}location.hash='designer'});
  on('#fourBtn',()=>change(false));on('#sixBtn',()=>change(true));on('#tolAction',()=>change(!modeSix));
  on('#originalValues',()=>{delta=[0,0,0];change(false)});
  on('#restoreLesson',example);
  on('#findLeak',()=>{delta=heatData(d,delta[0]).escaped.offsets.slice();change(false)});
  on('#downloadUnit',()=>save(experiment+'-unit.json',unitCase(d,delta)));
  on('#saveSeed',()=>save(experiment+'-four.json',{...d.prior,added:[...d.prior.added,...d.seed]}));
  on('#saveWhole',()=>save(experiment+'-six.json',{...d.prior,added:[...d.prior.added,...d.sequence]}));
  on('#saveWholePlan',()=>save(experiment+'-six.plan.json',d.plan));
  for(let i=0;i<3;i++)on('#part-'+i,e=>{delta[i]=Number(e.target.value);tolUpdate()},'input');
  redraw=()=>{tolChart();tolMap()};
  tolUpdate();
}
routes.tolerance=['Component tolerances',tolerance];
routes['']=routes.tolerance;
if(['','#tolerance','#designer'].includes(location.hash))render();
