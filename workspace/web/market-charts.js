(function(){
 'use strict';
 const NS='http://www.w3.org/2000/svg';
 const el=(name,attrs={},text)=>{const n=document.createElementNS(NS,name);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n;};
 const valid=n=>typeof n==='number'&&Number.isFinite(n);
 function spark(svg,record){
  const w=Math.max(150,svg.clientWidth),h=65,p=record.points||[];svg.replaceChildren();svg.setAttribute('viewBox',`0 0 ${w} ${h}`);
  if(!p.length){svg.append(el('text',{x:0,y:29},'分时缺测'));return;}
  const min=Math.min(0,...p.map(q=>q.v)),max=Math.max(0,...p.map(q=>q.v)),pad=Math.max(.1,(max-min)*.12),x=t=>2+t/240*(w-7),y=v=>5+(max+pad-v)/(max-min+2*pad)*43;
  svg.append(el('line',{x1:0,x2:w,y1:y(0),y2:y(0),stroke:'#c9c3ba','stroke-dasharray':'3 3'}));
  let path='';p.forEach((q,i)=>{path+=`${i===0||q.t-p[i-1].t>5?'M':'L'}${x(q.t).toFixed(2)},${y(q.v).toFixed(2)} `;});
  svg.append(el('path',{d:path,fill:'none',stroke:record.pct>=0?'#a51f34':'#19191b','stroke-width':1.5}));
  svg.append(el('text',{x:0,y:62},'09:30'),el('text',{x:w,y:62,'text-anchor':'end'},'15:00'));
  const last=p[p.length-1];svg.append(el('title',{},`真实分时截至 ${last.time}，最新 ${last.v.toFixed(2)}%；虚线为昨收`));
 }
 function breadth(history){
  const svg=document.getElementById('breadth-chart'),info=document.getElementById('breadth-history-detail');
  const rows=history?.items||[],w=Math.max(310,svg.clientWidth),h=205,left=w<500?40:48,right=9,top=21,bottom=29;
  svg.replaceChildren();svg.setAttribute('viewBox',`0 0 ${w} ${h}`);
  if(!rows.length){svg.append(el('text',{x:left,y:70},'暂无真实市场宽度历史'));info.textContent='等待真实历史记录';return;}
  const max=Math.ceil(Math.max(1000,...rows.flatMap(r=>[r.up,r.down]).filter(valid))/1000)*1000;
  const baseline=top+(h-top-bottom)/2,half=(h-top-bottom)/2,step=(w-left-right)/rows.length,y=v=>baseline-v/max*half;
  [max,max/2,0,-max/2,-max].forEach(n=>{svg.append(el('line',{x1:left,x2:w-right,y1:y(n),y2:y(n),stroke:n===0?'#9e9992':'#e7e3dc','stroke-width':.7}),el('text',{x:left-6,y:y(n)+3,'text-anchor':'end'},Math.abs(n)));});
  const tick=Math.max(1,Math.ceil(rows.length/(w<500?4:8)));
  rows.forEach((r,i)=>{const x=left+step*i+step*.15,bw=step*.7;
   if(valid(r.up)&&valid(r.down)){svg.append(el('rect',{x,y:y(r.up),width:bw,height:baseline-y(r.up),fill:'#a51f34',opacity:.8}),el('rect',{x,y:baseline,width:bw,height:y(-r.down)-baseline,fill:'#19191b',opacity:.78}));}
   else svg.append(el('text',{x:x+bw/2,y:baseline-5,'text-anchor':'middle'},'缺'));
   if(i%tick===0&&i<rows.length-Math.ceil(tick/2)||i===rows.length-1)svg.append(el('text',{x:x+bw/2,y:h-10,'text-anchor':i===rows.length-1?'end':'middle'},r.date.slice(5).replace('-','/')));
  });
  svg.append(el('text',{x:left,y:12},'上涨 ↑ / 下跌 ↓ · 家'));
  const guide=el('line',{y1:top,y2:h-bottom,stroke:'#77736e','stroke-dasharray':'3 3'});svg.append(guide);
  const show=i=>{const r=rows[i],at=r.observed_at||r.as_of;guide.setAttribute('x1',left+step*(i+.5));guide.setAttribute('x2',left+step*(i+.5));info.textContent=`${r.date} · ${valid(r.up)&&valid(r.down)?r.provisional?'盘中':'收盘':'缺测'} · 上涨 ${r.up??'缺测'} / 下跌 ${r.down??'缺测'} / 平盘 ${r.flat??'—'}${at?' · 统计 '+at.slice(11,16):''}`;};
  svg.onpointermove=e=>{const box=svg.getBoundingClientRect();show(Math.max(0,Math.min(rows.length-1,Math.floor(((e.clientX-box.left)*w/box.width-left)/step))));};
  svg.onpointerleave=()=>show(rows.length-1);svg.onclick=svg.onpointermove;show(rows.length-1);
  document.getElementById('breadth-history-source').textContent=`最近${rows.length}个交易日 · 历史为真实收盘统计，最新日保留原始统计时间 · ${history.missing||0}日缺测。`;
 }
 window.MarketCharts={render(snapshot){breadth(snapshot.breadth_history);document.querySelectorAll('.index-spark').forEach((svg,i)=>spark(svg,(snapshot.sections?.indices?.items||[])[i]||{}));}};
})();
