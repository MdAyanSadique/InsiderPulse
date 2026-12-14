'use strict';
const chart=document.querySelector('#activity-chart');
const metric=document.querySelector('#chart-metric');
const fmtCount=v=>Number(v).toLocaleString('en-US');
let alertRequest=0;
function drawActivity(data){
 chart.replaceChildren();
 const values=data?.activity||[];
 if(!values.length){chart.append(el('p','No matching purchase activity.'));return;}
 const byValue=metric.value==='value';const number=d=>Number(byValue?d.value:d.count);
 const peak=Math.max(1,...values.map(number));
 const plot=el('div',undefined,'activity-plot');
 plot.setAttribute('role','img');plot.setAttribute('aria-label','Daily purchase '+(byValue?'value':'count')+' on dates with matching transactions.');
 for(const d of values){const bar=el('div',undefined,'activity-bar');bar.style.height=Math.max(1,number(d)/peak*100)+'%';bar.title=d.date+' · '+(byValue?money(number(d)):fmtCount(number(d)));bar.tabIndex=0;bar.setAttribute('aria-label',bar.title);plot.append(bar);}
 const axis=el('div',undefined,'chart-axis');axis.append(el('span',values[0].date),el('span',values.at(-1).date));
 const top=el('div',undefined,'chart-top');top.append(el('span','Peak daily '+(byValue?'value':'count')),el('strong',byValue?money(peak):fmtCount(peak)));
 const detail=el('details');detail.append(el('summary','View exact daily values'));const table=el('table');const head=el('thead');const tr=el('tr');for(const k of ['Trade date','Purchases','Reported value'])tr.append(el('th',k));head.append(tr);table.append(head);const body=el('tbody');for(const d of values){const row=el('tr');for(const v of [d.date,fmtCount(d.count),money(d.value)])row.append(el('td',v));body.append(row);}table.append(body);const wrap=el('div',undefined,'table-wrap');wrap.append(table);detail.append(wrap);chart.append(top,plot,axis,el('p','Only dates with matching purchases are plotted; bars are not equally spaced calendar dates.','fine'),detail);
}
async function loadAlerts(source){
 const id=++alertRequest;const status=document.querySelector('#alert-status');const stats=document.querySelector('#alert-stats');const rows=document.querySelector('#alert-rows');status.textContent='Loading alert history…';stats.replaceChildren();rows.replaceChildren();
 try{const response=await fetch('/api/alerts?source='+encodeURIComponent(source));if(!response.ok)throw Error('Alert history unavailable (HTTP '+response.status+')');const d=await response.json();if(id!==alertRequest)return;
 for(const [label,v] of [['Recorded alerts',d.total],['Email submitted',d.sent],['Not marked sent',d.pending]]){const card=el('div',undefined,'metric');card.append(el('span',label),el('strong',v));stats.append(card);}
 status.textContent=(source==='demo'?'Fictional demo':'SEC')+' · showing '+d.alerts.length+' of '+d.total+' stored alerts';
 for(const a of d.alerts){const row=el('tr');for(const v of [a.ticker+' · '+a.company,a.signal_date,a.insider_count,money(a.purchase_value),a.score+'/100'])row.append(el('td',v));const cell=el('td');const state=el('span',a.sent_at?'Submitted':'Not sent',a.sent_at?'state sent':'state pending');if(a.sent_at)state.title=a.sent_at;cell.append(state);row.append(cell);rows.append(row);}
 if(!d.alerts.length){const row=el('tr');const cell=el('td','No recorded alerts for this source.');cell.colSpan=6;row.append(cell);rows.append(row);}
 }catch(e){if(id===alertRequest)status.textContent=e.message;}
}
function onData(d){drawActivity(d);loadAlerts(d.source);document.querySelector('#refresh-state').textContent='Refreshed '+new Date().toLocaleTimeString();}
document.addEventListener('dashboard-loaded',e=>onData(e.detail));document.addEventListener('dashboard-failed',()=>{drawActivity(null);++alertRequest;document.querySelector('#alert-stats').replaceChildren();document.querySelector('#alert-rows').replaceChildren();document.querySelector('#alert-status').textContent='Dashboard unavailable; refresh to retry.';});
metric.addEventListener('change',()=>drawActivity(lastDashboard));document.querySelector('#refresh').addEventListener('click',()=>form.requestSubmit());document.querySelector('#refresh-alerts').addEventListener('click',()=>loadAlerts(lastDashboard?.source||form.elements.source.value));
if(lastDashboard)onData(lastDashboard);
