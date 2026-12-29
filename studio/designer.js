'use strict';
// All branch computations are offline. The records below are evaluator data.
const allBranches=evidence.discovery.tables, grammar=evidence.discovery.choices;
const adopted=Object.fromEntries(Object.keys(allBranches).map(k=>[k,[]]));
const dimensions=[grammar.ends,grammar.resistance_ohm,grammar.inductance_uh,grammar.capacitance_pf];
const proofCode={counterexample:'Hidden failure',initial_failure:'Fails installed checks',initial_uncertain:'Initial overlap',conforming_on_grid:'Pass on grid',unresolved:'Unresolved on grid'};
let subject='ridge',positionInBank=allBranches.ridge.focus,command=null,extraNote='';
function partsAt(index){
  const selected=[];
  for(const values of [...dimensions].reverse()){selected.unshift(values[index%values.length]);index=Math.floor(index/values.length)}
  return selected;
}
function partPosition(v){
  return dimensions.reduce((j,a,i)=>j*a.length+a.indexOf(v[i]),0);
}
function fullCircuit(d,index){
  const [attach,res,ind,cap]=partsAt(index);
  const items=d.skeleton.map(p=>p.slice());
  items[0][3]=res;items[1][3]=ind/1e6;items[2][3]=cap/1e12;items[2][2]=attach;
  return [...d.control,...items];
}
function caseText(d,index){
  // Reuse the canonical contract and control. JSON.stringify would discard
  // integral float distinctions, invalidating the saved suite binding.
  const id=d.alternatives[index][0],extra=fullCircuit(d,index).slice(-3);
  const net=d.control_text.slice(0,-1)+','+JSON.stringify(extra).slice(1);
  return '{"format":"nullbench/1","spec":'+d.spec_text+',"reference":'+d.control_text+',"builds":{'+JSON.stringify(id)+':'+net+'}}\n';
}
function branchModel(d,index){
  const [dest,r,ul,pc]=partsAt(index);
  return parameterModel(d,dest,r,ul/1e6,pc/1e12);
}
function parameterModel(d,dest,r,l,c){
  const [n,h,z]=d.ports.map(xs=>xs.map(Number));
  const target=(base,drive)=>{
    const result=Array(base.length+2).fill(0);
    for(let i=0;i<base.length;i++){
      result[i]+=base[i];
      result[i+1]+=c*(r*base[i]+(drive?z[i]:0));
      result[i+2]+=l*c*base[i];
    }
    return result;
  };
  return {P:target(n,dest==='in'),Q:target(h,true),center:1/(2*Math.PI*Math.sqrt(l*c)),q:Math.sqrt(l/c)/r};
}
function sameTone(p,t){return p.hz===t.hz&&p.recipe===t.recipe}
function bankGrade(d,row,t){
  const j=d.spec.recipes.findIndex(q=>q.name===t.recipe);
  if(j===-1||!Number.isInteger(t.hz)||!specAt(d.spec,t.hz))throw Error('Setting outside menu');
  const interval=row[2][j].find(a=>a[0]<=t.hz&&t.hz<=a[1]);
  return !interval?'pass':interval[2]?'fail':'uncertain';
}
function overall(d,row,tests){
  let status='pass';
  for(const t of tests){
    const ans=bankGrade(d,row,t);
    if(ans==='fail')return 'fail';
    if(ans==='uncertain')status='uncertain';
  }
  return status;
}
function familyProgress(d,added){
  const open=[],overlap=[],covered=[];
  for(const row of d.alternatives){
    if(!row[3])continue;
    const entry=overall(d,row,added);
    if(entry==='pass')open.push(row);
    else if(entry==='uncertain')overlap.push(row);
    else covered.push(row);
  }
  return {open,overlap,covered,total:open.length+overlap.length+covered.length};
}
function coveredWithTolerance(d,tests){
  return d.alternatives.filter(row=>row[4]?.[1]&&tests.some(t=>row[4][2].some(([lo,hi,recipe])=>t.recipe===recipe&&lo<=t.hz&&t.hz<=hi))).length;
}
function listSum(d,tests){
  return tests.reduce((c,t)=>c+charge(d.spec,t.hz,d.spec.recipes.find(p=>p.name===t.recipe)),0);
}
function primary(row){return {hz:row[3][0],recipe:row[3][1]}}
function currentSuite(){
  const d=allBranches[subject];
  return {...d.prior,added:[...d.prior.added,...adopted[subject]]};
}
function useRow(index){
  const d=allBranches[subject],row=d.alternatives[index];
  positionInBank=index;
  command=row[3]?primary(row):{hz:nearest(d.spec,Math.round(branchModel(d,index).center)),recipe:d.spec.recipes[0].name};
}
function nextSurvivor(d,state){
  // Compare the coverage of the cheapest individual probes. This deliberately
  // sees all models and is different from the budgeted blind agent contest.
  const seen=new Set();
  let best=null;
  for(const row of state.open){
    const t=primary(row),key=t.hz+'/'+t.recipe;
    if(seen.has(key))continue;
    seen.add(key);
    const count=state.open.filter(p=>bankGrade(d,p,t)==='fail').length;
    const utility=count/row[3][2];
    if(!best||best.utility<utility)best={row,count,utility};
  }
  return best;
}
function branchView(d,index){
  const [end,r,l,c]=partsAt(index);
  const start=end==='in'?'M51 24V80H100':'M100 80H57V89M45 89H69M49 94H65M54 99H60';
  return '<div class="design-network"><svg role="img" aria-label="Reference with a series capacitor, inductor and resistor connected from the output to '+(end==='in'?'input':'common')+'" viewBox="0 0 500 114">'+
    '<text x="9" y="29">In</text><path d="M32 24H176M324 24H461"/><rect x="176" y="9" width="148" height="30" rx="2"/><text x="250" y="29" text-anchor="middle">Reference circuit</text><text x="468" y="29">Out</text>'+
    '<circle cx="438" cy="24" r="3"/>'+(end==='in'?'<circle cx="51" cy="24" r="3"/>':'')+
    '<path class="proposed" d="'+start+' M100 80H129M129 67V93M137 67V93M137 80H215C215 61 229 61 229 80C229 61 243 61 243 80C243 61 257 61 257 80C257 61 271 61 271 80H325L331 73 340 87 349 73 358 87 367 73 376 87 385 73 391 80H438V27"/>'+
    [[133,unitValue('C',c/1e12)],[243,unitValue('L',l/1e6)],[358,unitValue('R',r)]].map(([x,s])=>'<text class="added" text-anchor="middle" x="'+x+'" y="59">'+s+'</text>').join('')+
    '</svg></div>';
}
function branchChart(){
  const d=allBranches[subject],s=d.spec,row=d.alternatives[positionInBank],net=branchModel(d,positionInBank);
  const parent=evidence.cases[subject].control;
  const plot=$('#dynamicPlot'),a=s.bands[0].lo,b=s.bands.at(-1).hi,prior=[...s.legacy,...d.prior.added];
  const axisValues=new Set([command.hz,...prior.map(t=>t.hz),...adopted[subject].map(t=>t.hz)]);
  for(let i=0;i<=900;i++)axisValues.add(a+(b-a)*i/900);
  for(const band of s.bands){axisValues.add(band.lo);axisValues.add(band.hi)}
  // Local samples prevent a narrow dip from disappearing when the chart is wide.
  for(const steps of row[2])for(const [l,r] of steps)for(const v of [l,r,(l+r)/2])axisValues.add(v);
  for(let j=-100;j<=100;j++){
    const v=net.center*(1+j/Math.max(80,20*net.q));
    if(v>=a&&v<=b)axisValues.add(v);
  }
  const hs=[...axisValues].sort((x,y)=>x-y);
  const model=hs.map(h=>[h,gain(net,h)]),control=hs.map(h=>[h,gain(parent,h)]);
  const max=Math.max(...model.map(y=>y[1]),...control.map(y=>y[1]),...s.bands.map(v=>v.maximum));
  const min=Math.min(...model.map(y=>y[1]),...control.map(y=>y[1]),...s.bands.map(v=>v.minimum));
  const range=Math.max(.08,max-min);
  const {x,y,left,right,top,base,small,finish,position}=frame(plot,[a,b],[Math.max(0,min-.12*range),max+.17*range],
      ['Gain, V/V','Frequency, kHz'],{height:276,desc:'Full circuit response, original acceptance samples and new test',xFmt:h=>fmt(h/1000,b-a<5000?1:0),yFmt:v=>fmt(v,range<.29?2:1)});
  let marks='';
  for(const w of s.bands){
    marks+='<rect fill="var(--accent)" opacity=".082" x="'+x(w.lo)+'" y="'+y(w.maximum)+'" width="'+(x(w.hi)-x(w.lo))+'" height="'+(y(w.minimum)-y(w.maximum))+'"/>';
    marks+=line(x(w.lo),y(w.minimum),x(w.hi),y(w.minimum),'probe')+line(x(w.lo),y(w.maximum),x(w.hi),y(w.maximum),'probe');
  }
  marks+=stroke(control,x,y,'guide')+stroke(model,x,y);
  for(const t of prior)marks+=dot(x(t.hz),y(gain(net,t.hz)),small?2:3.4);
  for(const t of adopted[subject])marks+=line(x(t.hz),top,x(t.hz),base,'added-command');
  const h=command.hz,F=gain(net,h),g=bankGrade(d,row,command);
  marks+=line(x(h),top,x(h),base,'bp-cursor');
  marks+='<circle cx="'+x(h)+'" cy="'+y(F)+'" r="5" class="picked-'+g+'"/>';
  finish(marks,axis(clamp(x(h),left+35,right-35),top-7,fmt(h)+' Hz','middle','hot'));
  plot.onclick=e=>moveProbe(Math.round(position(e)),command.recipe);
}
function moveProbe(h,recipe){
  if(!Number.isFinite(h))return;
  command={hz:nearest(allBranches[subject].spec,Math.round(h)),recipe};
  probeVerdict();
}
function probeVerdict(){
  const d=allBranches[subject],s=d.spec,row=d.alternatives[positionInBank];
  const x=command.hz,t=s.recipes.find(q=>q.name===command.recipe),r=gain(branchModel(d,positionInBank),x);
  const b=specAt(s,x),verdict=bankGrade(d,row,command),cost=charge(s,x,t);
  const prior=[...s.legacy,...d.prior.added],current=[...prior,...adopted[subject]];
  const now=overall(d,row,current),already=current.some(p=>sameTone(p,command));
  $('#d-range').value=x;$('#designtone').value=x;$('#d-recipe').value=command.recipe;
  const next=familyProgress(d,adopted[subject]);
  let impact=0;
  if(verdict==='fail'&&now==='pass')impact=[...next.open,...next.overlap].filter(p=>bankGrade(d,p,command)==='fail').length;
  const clearance=Math.max(b.minimum-r,r-b.maximum)-t.guard;
  const cheapest=row[3]&&sameTone(command,primary(row));
  const certified=row[4]&&row[4][2].some(([lo,hi,rec])=>rec===command.recipe&&lo<=x&&x<=hi);
  const robust=row[4]?.[1];
  const detail=now==='fail'?'This design is already rejected. Search for a survivor or change a component.':
     now==='uncertain'?'At least one installed interval touches a limit. An uncertain case cannot count as an accepted failure.':
     verdict==='fail'?'The entire reading interval lies outside the limit. This point would reject <strong>'+fmt(impact)+'</strong> additional known '+(impact===1?'failure':'failures')+'.':
     verdict==='uncertain'?'The reading overlaps the limit. Try another point or a smaller allowance.':
     row[3]?'This point passes, but another legal setting reveals the miss.':'The record has no demonstrated failure after a passing initial suite.';
  $('#d-read').innerHTML=blockTitle('Proposed measurement',flag(verdict))+
      '<div class="values"><div><p>Voltage ratio</p><span class="kpi">'+fmt(r,6)+'</span> <span class="unit">V/V</span></div>'+
      '<div><p>Added time</p><span class="measure">'+(already?'0':fmt(cost/1000,3))+'</span> <span class="unit">ms</span></div></div>'+
      '<div>'+pair('Current suite · '+current.length+' settings',flag(now))+pair('Allowed range',fmt(b.minimum,3)+' to '+fmt(b.maximum,3))+
      pair('Reading interval',fmt(Math.max(0,r-t.guard),6)+' to '+fmt(r+t.guard,6))+
      (cheapest?pair('Cheaper settings ruled out',fmt(row[3][4])):'')+
      (row[4]?pair('Added part tolerances',certified?'Covered':'No guarantee'):'')+'</div>'+
      '<p class="design-grade">'+detail+'</p>'+
      '<div class="actions end">'+btn('adopt',already?'Already in suite':'Add '+fmt(x)+' Hz','primary')+btn('jumpCheap','Lowest cost','plain')+'</div>'+
      '<span class="note">'+(cheapest?'Lowest modeled price for one test on this design.':'Only a passing current suite and a decisive failure can add a test.')+'</span>';
  if(row[4]){
    const text=certified?'This point still rejects every allowed realization.':
      robust?'A command at '+fmt(robust[0])+' Hz survives the full range of the three new components.':
      'No single setting rejects every allowed realization.';
    const when=row[4][0]==='conditional'?' Observe a pass of the saved suite first.':'';
    $('#d-read').innerHTML+='<div class="limit-box">'+text+when+' '+
        (robust&&!certified?btn('dSafe','Use tolerance test','plain'):'')+
        '<a class="note" href="#tolerance">See the tolerance experiment</a></div>';
    if(robust&&!certified)on('#dSafe',()=>moveProbe(robust[0],robust[1]));
  }
  $('#adopt').disabled=verdict!=='fail'||now!=='pass'||already;
  $('#jumpCheap').disabled=!row[3]||cheapest;
  on('#adopt',()=>{
     if($('#adopt').disabled)return;
     adopted[subject].push({...command});extraNote='Added '+fmt(command.hz)+' Hz. '+fmt(impact)+' more rejected.';
     designer();$('#designNext').focus({preventScroll:true});
  });
  on('#jumpCheap',()=>{if(row[3])moveProbe(row[3][0],row[3][1])});
  if(!Number.isFinite(clearance)||gradeGain(b,r,t.guard)!==verdict)throw Error('Displayed response differs from verified grid');
  branchChart();
}
function designer(){
  const d=allBranches[subject],s=d.spec,trial=d.alternatives[positionInBank],tests=adopted[subject],state=familyProgress(d,tests);
  if(!command)useRow(positionInBank);
  const choices=partsAt(positionInBank);
  const changed=tests.length>0,alone=state.total||1;
  const extra=d.additional.filter(t=>!tests.some(q=>sameTone(q,t)));
  const both=d.combined.filter(t=>!tests.some(q=>sameTone(q,t)));
  const assured=coveredWithTolerance(d,tests);
  const names=['Connection','Series loss','Inductance','Capacitance'];
  const label=(i,v)=>[v==='0'?'To common':'To input',v+' Ω',fmt(v/1000,v%1000?(v<1000?2:1):0)+' mH',fmt(v/1000,v%1000?1:0)+' nF'][i];
  const list=dimensions.map((values,i)=>'<label>'+names[i]+'<select id="branch-'+i+'">'+values.map(v=>option(v,label(i,v),choices[i]===v)).join('')+'</select></label>').join('');
  const selector='<select id="designFamily" aria-label="Reference circuit">'+entries(allBranches).map(([k,v])=>option(k,evidence.cases[k].spec.title,k===subject)).join('')+'</select>';
  const familyTitle=evidence.cases[subject].spec.title;
  target.innerHTML=designTabs('design')+heading('Find the next missed design','Change one branch, measure the response and add a test that catches it. All voltages here are simulated.',selector+btn('designNext',icon('next')+'Next escape','primary'))+
   '<div class="layout"><section class="block d-panel">'+blockTitle(familyTitle,legend([['','Variant'],['dash','Control'],['dot','Installed']]))+
   '<div class="design-controls">'+list+'</div><div id="dynamicPlot" class="figure interactive gap"></div>'+
   '<div class="strip"><label for="designtone">Probe</label><input id="d-range" type="range" min="'+s.bands[0].lo+'" max="'+s.bands.at(-1).hi+'" step="1" aria-label="Move probe">'+
   '<input type="number" id="designtone" min="'+s.bands[0].lo+'" max="'+s.bands.at(-1).hi+'" step="1"><span class="dim">Hz</span>'+
   '<select id="d-recipe" aria-label="Reading allowance">'+s.recipes.map(r=>option(r.name,r.name+' ±'+r.guard,r.name===command.recipe)).join('')+'</select></div>'+
   '<p class="note gap">The tinted region is allowed. Dots include the prior regression tests. The cursor checks one legal frequency.</p></section>'+
   '<section class="block stack design-reading" id="d-read" aria-live="polite"></section></div>'+
   '<div class="section-heading"><h2>Strengthen the suite</h2><span class="dim">Local rehearsal · Saved tests stay intact</span></div>'+
   '<div class="layout"><section class="block d-panel" id="d-cover">'+
   blockTitle('Known failures rejected',btn('clearChoices','Reset rehearsal','plain'))+
   '<div class="line"><div><span class="kpi">'+fmt(state.covered.length)+'</span><span class="measure dim"> / '+fmt(state.total)+'</span></div>'+
   '<span class="note" aria-live="polite">'+(extraNote||fmt(d.alternatives.length)+' variants in this family')+'</span></div>'+
   '<div class="cover-track"><b style="width:'+100*state.covered.length/alone+'%"></b><b class="pending" style="width:'+100*state.overlap.length/alone+'%"></b></div>'+
   '<div class="paid"><span><b>'+fmt(state.open.length)+'</b> still pass</span><span><b>'+fmt(state.overlap.length)+'</b> uncertain</span><span><b>'+tests.length+'</b> new tests</span><span><b>'+fmt(listSum(d,tests)/1000,3)+'</b> ms added</span></div>'+
   '<p class="gap">The minimum upgrade from the saved suite uses '+fmt(d.additional.length)+' tests and costs '+fmt(d.joint_us/1000,3)+' ms per pass. '+(changed?'Applying it now keeps your choices and skips duplicates. The combined cost can be higher.':'The checker rules out cheaper combinations on '+fmt(d.basis)+' selected cases and verifies that the solution covers all '+fmt(state.total)+'.')+'</p>'+
   '<div class="actions gap">'+btn('closeAll',changed?'Append nominal tests':'Apply nominal minimum')+btn('saveChanges',icon('download')+'Save suite')+'</div>'+
   '<div class="d-strong"><div class="line"><h3>With component variation</h3><span class="num">'+fmt(assured)+' / '+fmt(d.strong)+'</span></div>'+
   (d.strong?'<p class="gap">The combined upgrade keeps every nominal detection and covers all '+fmt(d.strong)+' cases with a guaranteed single probe. Starting from the saved suite, it adds '+d.combined.length+' tests at '+fmt(d.combined_us/1000,3)+' ms and uses '+d.parts_count+' capture '+(d.parts_count===1?'file':'files')+'.</p>':
     '<p class="gap">No single probe is guaranteed for these cases over the allowed variation. Nominal failures remain recorded.</p>')+
   '<div class="actions gap">'+btn('closeStrong',changed?'Append combined tests':'Apply combined minimum')+'</div></div>'+
   (changed?'<details class="gap"><summary>New measurements · '+tests.length+'</summary><div id="newChecks">'+
      table(['Frequency','Recipe','Added time'],tests.map(t=>'<tr><td>'+fmt(t.hz)+' Hz</td><td>'+t.recipe+'</td><td>'+fmt(listSum(d,[t])/1000,3)+' ms</td></tr>').join(''))+'</div></details>':'')+
   '</section><section class="block" id="d-candidate">'+blockTitle('Added branch',btn('saveVariant',icon('download')+'Design'))+
   branchView(d,positionInBank)+pair('Design ID','<span class="num">'+trial[0]+'</span>')+pair('Initial grade',proofCode[trial[1]])+
   '<p class="note">A series RLC branch joins the output to common or to the input. Original part values and load are unchanged.</p></section></div>'+
   '<section class="block space prose"><h2>How the search works</h2><p>Next escape compares the cheapest tests of the remaining designs and picks the one that rejects the most remaining passes per modeled second. This search has full circuit information. Use <a href="#benchmark">Agents</a> for the blind task.</p>'+
   '<p>The solver checks both acquisition profiles at every legal integer frequency. The tolerance option allows ±5% branch loss, ±10% inductance, ±5% capacitance, ±1 Hz of source error and reading error up to the allowance. Existing parts stay fixed. Extreme ideal components can behave differently on a board. Only review and calibration can authorize a bench run. Use the following command in the complete kit to extract the matched experiment.</p>'+
   '<pre class="d-code">python3 -m tools.closure --family '+subject+' --case '+trial[0]+' --extract build/'+trial[0]+'</pre></section>';
  $('#designNext').disabled=!state.open.length||(state.open.length===1&&state.open[0]===trial);
  $('#clearChoices').disabled=!tests.length;
  $('#closeAll').disabled=!extra.length||state.covered.length===state.total;
  $('#closeStrong').disabled=!d.strong||!both.length||(assured===d.strong&&state.covered.length===state.total);
  on('#closeStrong',()=>{
    if($('#closeStrong').disabled)return;
    adopted[subject]=[...tests,...both];
    extraNote='Combined tests added. Earlier choices kept.';
    designer();$('#saveChanges').focus({preventScroll:true});
  });
  on('#designFamily',e=>{subject=e.target.value;useRow(allBranches[subject].focus);extraNote='';restoreFocus(designer)},'change');
  for(let i=0;i<4;i++)on('#branch-'+i,e=>{
    choices[i]=i===0?e.target.value:Number(e.target.value);
    useRow(partPosition(choices));extraNote='';restoreFocus(designer);
  },'change');
  on('#clearChoices',()=>{adopted[subject]=[];useRow(d.focus);extraNote='';designer()});
  on('#designNext',()=>{
    const alternatives=state.open.filter(x=>x!==trial);
    const pick=nextSurvivor(d,{open:alternatives.length?alternatives:state.open});
    if(pick){useRow(d.alternatives.indexOf(pick.row));extraNote='Selected another passing design.';restoreFocus(designer)}
  });
  on('#closeAll',()=>{if(!$('#closeAll').disabled){adopted[subject]=[...tests,...extra];extraNote='All known failures now rejected.';designer()}});
  on('#saveChanges',()=>save(subject+'-suite.json',currentSuite()));
  on('#saveVariant',()=>save(trial[0]+'.json',caseText(d,positionInBank)));
  on('#d-range',e=>moveProbe(+e.target.value,command.recipe),'input');
  on('#designtone',e=>moveProbe(e.target.valueAsNumber,command.recipe),'change');
  on('#d-recipe',e=>moveProbe(command.hz,e.target.value),'change');
  redraw=branchChart;probeVerdict();
}
routes.designer=['Design search',designer];
