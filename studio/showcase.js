'use strict';
// Public edition. Original captures and source files are not embedded.
let caseFamily='all',caseKind='counterexample',caseSearch='',casePage=0;
function publicCases(){
  const families=entries(evidence.discovery.tables);
  const options=option('all','All eleven networks',caseFamily==='all')+families.map(([key,d])=>option(key,d.spec.title,key===caseFamily)).join('');
  const verdicts=option('all','All outcomes',caseKind==='all')+entries(proofCode).map(([k,v])=>option(k,v,caseKind===k)).join('');
  target.innerHTML=heading('Structural cases','Inspect every branch change, including designs caught by the installed tests.')+
    '<section class="block"><div class="actions"><select id="pickFamily" aria-label="Parent network">'+options+'</select>'+
    '<select id="pickStatus" aria-label="Grade">'+verdicts+'</select><input class="case-filter" type="search" id="findCase" placeholder="Search design IDs" aria-label="Search design IDs"></div>'+
    '<div class="section-heading">'+btn('prevCases','Previous')+'<span class="num" id="caseCounter"></span>'+btn('nextCases','Next')+'</div>'+
    '<div id="caseRecords"></div><p class="note gap">Select a design ID to try different component values and tests. The times refer to the individual nominal minimum. A dash means no new eligible violation.</p></section>';
  $('#findCase').value=caseSearch;
  function filter(){
    const found=[];
    for(const [name,d] of families)if(caseFamily==='all'||caseFamily===name){
      for(const [i,r] of d.alternatives.entries()){
        if((caseKind==='all'||r[1]===caseKind)&&r[0].includes(caseSearch.trim().toLowerCase()))found.push([name,i,r]);
      }
    }
    const index=casePage*12,visible=found.slice(index,index+12);
    $('#caseCounter').textContent=visible.length?fmt(index+1)+'–'+fmt(index+visible.length)+' of '+fmt(found.length):'No matches';
    $('#prevCases').disabled=index<=0;
    $('#nextCases').disabled=index+12>=found.length;
    $('#caseRecords').innerHTML=table(['Design ID','Parent','Result','Probe','Added time','Tolerance test'],visible.map(([key,i,r],j)=>{
      const v=r[3],b=r[4]?.[1];
      return '<tr><td><button class="plain num" id="activate-'+j+'">'+r[0]+'</button></td><td>'+key+'</td><td>'+proofCode[r[1]]+'</td><td>'+(v?fmt(v[0])+' Hz':'—')+'</td><td>'+(v?fmt(v[2]/1000,3)+' ms':'—')+'</td><td>'+(b?fmt(b[0])+' Hz':v?'No single probe':'—')+'</td></tr>';
    }).join(''));
    visible.forEach(([key,i],j)=>on('#activate-'+j,()=>{subject=key;useRow(i);extraNote='';location.hash='designer'}));
  }
  on('#pickFamily',e=>{caseFamily=e.target.value;casePage=0;filter()},'change');
  on('#pickStatus',e=>{caseKind=e.target.value;casePage=0;filter()},'change');
  on('#findCase',e=>{caseSearch=e.target.value;casePage=0;filter()},'input');
  on('#prevCases',()=>{casePage=Math.max(0,casePage-1);filter()});
  on('#nextCases',()=>{if(!$('#nextCases').disabled){casePage++;filter()}});
  filter();
}
function publicMethods(){
  const g=evidence.schedule,l=evidence.limitation;
  target.innerHTML=heading('Evidence and limits','The simulator, a command rehearsal and an archived measurement answer different questions.')+
    '<section class="block prose"><h2>Which probes are compulsory?</h2>'+
    '<p>Every nominal candidate first passes its installed checks. A decisive experiment places the entire observation interval outside a specified gain band. The costs add modeled setup, settling, sampling and transfer time.</p>'+
    '<p>Of '+fmt(g.totals.targets)+' structural failures, '+fmt(g.totals.strong)+' admit a single measurement that forces rejection over the declared component and source tolerances. Some need an observed initial pass. Of the rest, '+fmt(l.within_mask+l.hideable)+' have an explicit allowed realization where no accumulated set of these individual checks can guarantee rejection. The remaining cases need other reasoning.</p>'+
    '<p>Planning for both nominal and stronger obligations from the saved suite uses '+g.totals.new_tests+' new settings across '+g.totals.parts+' bounded capture files. The full scheduled cost including repeated initial checks is '+fmt(g.totals.actual_us/1e6,3)+' seconds across all eleven families. No wall time was measured.</p>'+
    '<div class="gap">'+table(['Family','Hidden','Robust probe possible','New tests','Capture files','Scheduled time'],entries(g.families).map(([name,v])=>'<tr><td>'+name+'</td><td>'+v.targets+'</td><td>'+v.strong+'</td><td>'+v.new_tests+'</td><td>'+v.parts+'</td><td>'+fmt(v.actual_us/1000,3)+' ms</td></tr>').join(''))+'</div></section>'+
    '<section class="block space prose"><h2>What was measured</h2><p>The ADC comparison applies a common local width rule to two published measurement methods. The ramp results are based on counts per code. The sine method corrects for a different input distribution. Both records were already known. The tests are benchmark requirements. The authors did not run these acceptance rules.</p>'+
    '<p>'+link(evidence.ramp_url,'Ramp source')+' · '+link(evidence.shape.sine.source,'Sine source')+'</p>'+
    '<p>The circuit and bandwidth examples use simulated voltages. The agents operate under a fixed observation budget. All plans are disarmed. No paired live instrument replication was collected. No raw source measurements or USB credentials are embedded here.</p>'+
    '<p>See the README, the design protocols and the bench guide supplied with the source. This file has no instrument or network access. External source links open only when selected.</p></section>';
}
function startPublicLab(){
  routes.method=['Evidence and limits',publicMethods];
  routes.cases=['Structural cases',publicCases];
  routes.evidence=routes.method;routes.converter=routes.width;
  const old=render;
  render=()=>{if(!Object.hasOwn(routes,location.hash.slice(1)))location.hash='tolerance';else old()};
  crossCheck();
  render();
}
