'use strict';
// Two physical data reductions and one fixed, retrospective application test.
const widthSet=evidence.discovery.width, widthPolicy=widthSet.policy, widthResult=widthSet.results;
const selectedCode=widthPolicy.additional[0], initialCodes=widthPolicy.installed;
let widthCode=selectedCode, imported=null, chooseRound=8;
function widthCheck(center,total){
  if(!Number.isSafeInteger(center)||!Number.isSafeInteger(total)||center<0||total<=0||center>total)throw Error('Missing local width data');
  const ratio=128*center/total;
  const lower=128*9*center/(9*center+11*(total-center));
  const upper=128*11*center/(11*center+9*(total-center));
  return {ratio,lower,upper,center,total,verdict:upper<=4?'pass':lower>4?'fail':'uncertain'};
}
function histogramGrade(data){
  const decisions={};
  for(const k of [...initialCodes,selectedCode])decisions[k]=widthCheck(data[k],sum(data.slice(k-64,k+64)));
  const overall=keys=>keys.some(k=>decisions[k].verdict==='fail')?'fail':keys.every(k=>decisions[k].verdict==='pass')?'pass':'uncertain';
  return {before:overall(initialCodes),after:overall([...initialCodes,selectedCode]),decisions};
}
function gradeRampCSV(raw){
  if(raw.length>8*1024*1024)throw Error('The file exceeds 8 MB.');
  const lines=raw.replace(/^\uFEFF/,'').replace(/\r?\n$/,'').split(/\r?\n/);
  if(lines.length!==32768)throw Error('Expected 32,768 lines without a header.');
  const halves=[Array(4096).fill(0),Array(4096).fill(0)];
  for(let i=0;i<lines.length;i++){
    const cells=lines[i].split(',').map(t=>t.trim());
    if(cells.length!==13||!cells.every(c=>/^\d{1,5}$/.test(c))||Number(cells[0])!==i)
      throw Error('Expected a sequential row number and 12 integer samples at row '+(i+1)+'.');
    for(let j=1;j<13;j++){
      const k=Number(cells[j]);
      if(k>4095)throw Error('Out of range for a 12-bit channel at row '+(i+1)+'.');
      halves[j>6?1:0][k]++;
    }
  }
  return {whole:histogramGrade(halves[0].map((a,i)=>a+halves[1][i])),halves:halves.map(histogramGrade)};
}
function widthItems(){
  const rows=entries(widthResult.devices).map(([name,v])=>[name.slice(0,6).toUpperCase()+' · '+name.slice(-1),v.whole]);
  rows.splice(5,0,['Sine study',widthResult.independent]);
  if(imported)rows.push(['Local ramp',imported.whole]);
  return rows;
}
function widthPlot(){
  const rows=widthItems().map(([label,row])=>[label,row.decisions[widthCode]]);
  const el=$('#widthPlot'),w=Math.max(238,el.clientWidth),small=w<465;
  const x0=small?92:125,x1=w-(small?16:67),top=42,dy=small?29:30,h=top+dy*rows.length+30;
  const max=Math.max(...rows.map(q=>q[1].upper),6);
  const interval=max<=7?1:max<=15?2:Math.max(5,Math.ceil(max/20)*5);
  const right=Math.ceil((max+.1)/interval)*interval;
  const X=v=>x0+(x1-x0)*v/right;
  let marks='<svg viewBox="0 0 '+w+' '+h+'" role="img" aria-label="One bin relative to its local mean at code '+widthCode+'. Limit four.">'+axis(0,14,'Relative bin width','start','label');
  for(let k=0;k<=right;k+=interval){
    if(small&&k!==0&&k!==right&&k/interval%2===1)continue;
    marks+=line(X(k),top-15,X(k),h-40)+axis(X(k),h-20,fmt(k));
  }
  marks+=line(X(4),top-17,X(4),h-40,'limit-rule')+axis(Math.max(x0+25,X(4)),14,'Limit 4','middle','cap-label');
  rows.forEach(([label,r],i)=>{
    const y=top+dy*i;
    if([2,5,6,11].includes(i))marks+=line(0,y-dy/2,w,y-dy/2);
    marks+=axis(0,y+4,label,'start',i===5?'label':'')+line(X(r.lower),y,X(r.upper),y,'box-'+r.verdict)+
      '<circle class="picked-'+r.verdict+'" cx="'+X(r.ratio)+'" cy="'+y+'" r="4.7"/>';
    if(!small)marks+=axis(w-1,y+4,fmt(r.ratio,2),'end','label');
  });
  el.innerHTML=marks+'</svg>';
}
function widthDetail(){
  const q=widthResult.independent.decisions[widthCode];
  const rows=widthItems();
  $('#widthRead').innerHTML=blockTitle('Independent sine measurement',flag(q.verdict))+
    '<div class="values"><div><p>Code '+fmt(widthCode)+' · relative width</p><span class="kpi">'+fmt(q.ratio,3)+' ×</span></div></div>'+
    pair('Sensitivity interval',fmt(q.lower,3)+' to '+fmt(q.upper,3))+
    pair('Maximum allowed','4 × local mean')+
    '<p>'+(q.verdict==='pass'?'This initial comparison passes. Select code 511 to inspect the added check.':'This code is wide enough to hide a small change in input. It exceeds the limit even after allowing each bin to move by ten percent.')+'</p>'+
    '<p class="note">The sine study reports widths corrected for its stimulus. Ramp counts use a locally uniform input assumption. Both use the same local comparison.</p>'+
    '<div class="actions">'+btn('widthToggle',widthCode===selectedCode?'Review original checks':'Apply code '+selectedCode,'primary')+
    btn('widthReport',icon('download')+'Results')+'</div>';
  $('#widthTable').innerHTML=table(['Record','Five checks','With code 511','Width at '+fmt(widthCode),'Lower','Upper'],rows.map(([k,v])=>{
    const s=v.decisions[widthCode];
    return '<tr><td>'+k+'</td><td>'+flag(v.before)+'</td><td>'+flag(v.after)+'</td><td>'+fmt(s.ratio,4)+'</td><td>'+fmt(s.lower,4)+'</td><td>'+fmt(s.upper,4)+'</td></tr>';
  }).join(''));
  on('#widthToggle',()=>{widthCode=widthCode===selectedCode?initialCodes[0]:selectedCode;$('#widthCode').value=widthCode;widthDetail();$('#widthToggle').focus({preventScroll:true})});
  on('#widthReport',()=>save('width-results.json',widthResult));
  widthPlot();
}
function widthTrial(){
  const opts=[...initialCodes,selectedCode].map(k=>option(k,(k===selectedCode?'Added':'Original')+' · '+fmt(k),k===widthCode)).join('');
  target.innerHTML='<nav class="subnav lesson-tabs" aria-label="Measurements"><a href="#converter">Two input levels</a><a href="#width" aria-current="page">Code width</a><a href="#evidence">Other measurements</a></nav>'+
    heading('One test across two experiments','Two measured ramps chose a code. Three more ramps and a separate sine experiment show the same wide bin.',btn('saveWidth',icon('download')+'Save rule'))+
    '<div class="layout"><section class="block">'+blockTitle('Recorded converter data','<select aria-label="Code to compare" id="widthCode">'+opts+'</select>')+
    '<div class="figure" id="widthPlot"></div><p class="note">Dots show the observed ratio to a 128-code local mean. Lines show what a ±10% change to each bin could do. They are sensitivity bounds.</p></section>'+
    '<section id="widthRead" class="block stack design-reading" aria-live="polite"></section></div>'+
    '<div class="section-heading"><h2>Check a local ramp</h2><span class="dim">Processed on this device</span></div>'+
    '<section class="block local-test"><label class="choose-csv">Select a CSV file<input type="file" accept=".csv,text/csv" id="rampCSV"></label>'+
    '<p>Use a 32,768-row ramp, without a header. Each row starts with its index from 0 through 32,767, followed by twelve unsigned 12-bit readings. A failed import clears your previous result.</p>'+
    '<div id="fileStatus" aria-live="polite"></div></section>'+
    '<div class="section-heading"><h2>Decisions</h2><span class="dim">One additional comparison on existing data</span></div>'+
    '<div class="block" id="widthTable"></div>'+
    '<section class="block space prose"><h2>What the comparison establishes</h2>'+
    '<p>The rule checks whether any tested code occupies over four times the local average width. All five starting comparisons pass on every published record. Among 3,963 additional codes, four exposed both discovery units. Code 511 had the largest weaker result of the two. Each half of all ten ramps agrees with its full record.</p>'+
    '<p>The first two RP2040 ramps determine the added code. RP2040 units 3 through 5 are replay cases. All five RP2350 comparisons remain within the limit. The separate sine measurement uses a different stimulus and analysis. The hardware issue was already known. This retrospective application test does not measure absolute input voltages or prove manufacturing conformance.</p>'+
    '<p>'+link(recs.rp2040adc1.source,'Ramp measurements')+' · '+link(evidence.shape.sine.source,'Sine study')+' · <a href="#converter">Try the smaller two-level experiment</a></p></section>';
  for(const x of all('.rail a'))if(x.hash==='#converter')x.setAttribute('aria-current','page');
  on('#widthCode',e=>{widthCode=Number(e.target.value);widthDetail()},'change');
  on('#saveWidth',()=>save('width-suite.json',widthPolicy));
  function status(){
    if(!imported){$('#fileStatus').textContent='';return}
    const v=imported.whole;
    $('#fileStatus').innerHTML='<div class="actions">Local ramp · '+flag(v.after)+btn('saveRamp','Save local result')+btn('forgetRamp','Clear')+'</div>'+
      '<p class="note">Initial suite '+v.before+'. First and last six readings per setting give '+imported.halves.map(r=>r.after).join(' and ')+'.</p>';
    on('#saveRamp',()=>save('local-width-result.json',{policy:widthPolicy,...imported}));
    on('#forgetRamp',()=>{imported=null;$('#rampCSV').value='';status();widthDetail()});
  }
  on('#rampCSV',async e=>{
    const input=e.target,file=input.files?.[0];
    if(!file)return;
    imported=null;status();widthDetail();
    const region=$('#fileStatus');
    region.textContent='Checking the readings…';
    input.disabled=true;
    try{
      if(file.size>8*1024*1024)throw Error('File exceeds the 8 MB limit.');
      const text=await file.text();
      if(input!==$('#rampCSV'))return;
      imported=gradeRampCSV(text);
      status();widthDetail();
    }catch(err){
      if(input!==$('#rampCSV'))return;
      imported=null;region.textContent='Could not grade this ramp. '+String(err.message);
    }finally{input.disabled=false;}
  },'change');
  status();redraw=widthPlot;widthDetail();
}
routes.width=['Converter width',widthTrial];
const pairConverter=converter;
converter=function(){
  pairConverter();
  const t=document.createElement('nav');t.className='subnav lesson-tabs';
  t.setAttribute('aria-label','Converter experiments');
  t.innerHTML='<a href="#converter" aria-current="page">Two input levels</a><a href="#width">Code width across two experiments</a>';
  target.prepend(t);
};
routes.converter[1]=converter;
function paidCurve(){
  const cmp=evidence.discovery.arena.comparisons[noise];
  const el=$('#paidGraph'),end=cmp.edges.positive_trials;
  const {x,y,finish}=frame(el,[1,8],[0,1.02],['Verified fraction','Purchases'],{height:208,xTicks:[1,2,3,4,5,6,7,8],yFmt:v=>fmt(v*100)+'%',desc:'Cumulative fraction of structural failures caught by two frozen policies.'});
  let marks='';
  for(const k of ['edges','rational']){
    const pts=cmp[k].at_most_queries.map((hits,j)=>[j+1,hits/end]);
    marks+=stroke(pts,x,y,k==='edges'?'guide':'wave');
    const point=pts[chooseRound-1];
    marks+=dot(x(point[0]),y(point[1]),3.5);
  }
  finish(marks);
  $('#queryCount').textContent=chooseRound+' / 8';
  $('#agentComparison').innerHTML=table(['Agent','Verified by this call','Positive trials','Full-run alarms','Unsupported proposals'],['rational','edges'].map(k=>{
    const row=cmp[k];
    return '<tr><td>'+(k==='edges'?'Edges and gaps':'Adaptive fit')+'</td><td>'+fmt(row.at_most_queries[chooseRound-1])+'</td><td>'+fmt(end)+'</td><td>'+fmt(row.alarms)+' / '+fmt(row.control_trials)+'</td><td>'+fmt(row.unsupported)+'</td></tr>';
  }).join(''));
}
if(evidence.discovery.arena){
  const baseBenchmark=benchmark;
  benchmark=function(){
    baseBenchmark();
    const panel=document.createElement('section');
    panel.className='block space';
    panel.innerHTML=blockTitle('After the first suite upgrade',legend([['','Adaptive fit'],['dash','Edges and gaps']]))+
    '<p>Two fixed policies face 20,944 structural variants, including designs that failed the starting suite. Both use the same '+(noise==='ideal'?'ideal':'perturbed')+' measurements. The transfer groups above use different circuits.</p>'+
    '<div class="figure" id="paidGraph"></div><label class="adjust"><span>Purchases</span><input id="callNumber" type="range" min="1" max="8" value="'+chooseRound+'"><output id="queryCount"></output></label>'+
    '<div id="agentComparison" class="gap"></div><p class="note gap">The slider truncates recorded eight-query runs. The structural experiment uses one error realization per design. The family names and component values are absent from the observation protocol. All readings here are simulated.</p>';
    target.append(panel);
    on('#callNumber',e=>{chooseRound=Number(e.target.value);paidCurve()},'input');
    redraw=paidCurve;paidCurve();
  };
  routes.benchmark[1]=benchmark;
}
if(['#width','#converter','#benchmark'].includes(location.hash))render();
