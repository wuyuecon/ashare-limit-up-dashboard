(function(){
 'use strict';
 const $=id=>document.getElementById(id),e=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const num=x=>typeof x==='number'&&Number.isFinite(x),p=x=>num(x)?`${x>0?'+':''}${x.toFixed(2)}%`:'缺测';
 let data=null,initialized=false,config={...OpeningRules.defaults},modeTouched=false,themeCode='',themeName='';
 try{config={...config,...JSON.parse(localStorage.getItem('first-board-opening-template-v1')||'{}')};}catch{}
 const fields=['firstBy','maxBreaks','minCap','maxCap','minOpen','maxOpen','needIndustry','minPeers','needBreadth','minBreadth'];
 function init(){if(initialized)return;initialized=true;
  for(const name of fields){const input=$('rule-'+name);if(input.type==='checkbox')input.checked=!!config[name];else input.value=config[name];input.addEventListener(input.type==='checkbox'?'change':'input',()=>{const value=input.type==='checkbox'?input.checked:input.type==='number'?input.valueAsNumber:input.value;config[name]=value;try{localStorage.setItem('first-board-opening-template-v1',JSON.stringify(config));}catch{}render();});}
  $('opening-mode').onchange=()=>{modeTouched=true;render();};$('opening-frame').onchange=render;$('opening-filter').onchange=render;
  $('rules-reset').onclick=()=>{config={...OpeningRules.defaults};for(const name of fields){const input=$('rule-'+name);if(input.type==='checkbox')input.checked=!!config[name];else input.value=config[name];}try{localStorage.removeItem('first-board-opening-template-v1');}catch{}render();};
 }
 function reason(check){
  if(check.status==='pending')return `${check.label}：待开盘`;
  if(check.status==='unknown')return `${check.label}：当时数据缺失`;
  if(check.key==='first')return `首封 ${check.value}`;
  if(check.key==='breaks')return `炸板 ${check.value}次`;
  if(check.key==='cap')return `流通 ${check.value.toFixed(1)}亿`;
  if(check.key==='open')return `开盘 ${p(check.value)}`;
  if(check.key==='industry')return `${themeCode?'题材':'行业'} ${p(check.value.pct)} / 其他封板 ${check.value.peers}家`;
  return `上涨占比 ${check.value.toFixed(1)}%`;
 }
 function render(){
  if(!data)return;init();const opening=data.opening||{},frames=opening.frames||[];
  if(!modeTouched)$('opening-mode').value=opening.live_available?'opening':data.phase==='最近交易日快照'?'prepare':'opening';
  const mode=$('opening-mode').value,select=$('opening-frame'),old=select.value;
  select.innerHTML=(opening.live_available?'<option value="live">当前开盘快照</option>':'')+frames.map((f,i)=>`<option value="${i}">${e(f.captured_at.slice(11,19))} 实际留档</option>`).join('')+(!frames.length&&!opening.live_available?'<option value="review">无开盘留档</option>':'');
  if([...select.options].some(o=>o.value===old))select.value=old;else if(!opening.live_available&&frames.length)select.value=String(frames.length-1);
  select.disabled=mode==='prepare';
  let list=[],sectors=[],context={mode,pointInTime:false},note='',themeView=data.analytics?.themes;
  if(mode==='prepare'){
   list=data.analytics?.today_firsts||[];
   note=`首板日 ${data.trade_date||'待核验'} · 下一交易日准备。仅用首板当日已知条件缩小范围，次日开盘与环境条件保持待观察。${data.phase!=='最近交易日快照'?'今日尚未收盘，首板池仍会变化。':''}`;
  }else{
   const frame=select.value==='live'?opening.live:frames[Number(select.value)];
   if(frame){list=frame.analytics.candidates||[];sectors=frame.analytics.sectors||[];themeView=frame.analytics.themes;context={mode,pointInTime:true,breadth:frame.breadth};note=`首板基准 ${frame.previous_date} → ${frame.trade_date} 开盘 · 实际留档 ${frame.captured_at.slice(11,19)}。条件判断只使用这份快照；可切换其他已记录时点。`;}
   else{list=data.analytics?.candidates||[];note=`${data.trade_date||'当前日期'} 未保存09:25–09:35快照。当前仅能核对昨日条件和开盘价；当时行业、市场宽度缺失，不生成完整匹配结果。`;}
  }
  if(themeCode){list=list.filter(s=>(themeView?.memberships?.[s.code]||[]).includes(themeCode));context.groupLabel='开盘题材配合';note+=` 聚焦题材：${themeName}。${mode==='prepare'?'次日题材配合待开盘观察。':context.pointInTime?'题材配合仅使用所选早盘快照。':'当前归属只用于整理名单，不能证明早盘题材配合。'}${!themeView?'该时点没有题材归属留档。':''}`;}
  $('opening-note').textContent=note;
  const validConfig=fields.filter(k=>typeof OpeningRules.defaults[k]==='number').every(k=>Number.isFinite(config[k])&&config[k]>= (['minOpen','maxOpen'].includes(k)?-20:0))&&config.minCap<=config.maxCap&&config.minOpen<=config.maxOpen&&config.maxOpen<=20&&config.minBreadth<=100&&Number.isInteger(config.maxBreaks)&&Number.isInteger(config.minPeers)&&/^([01]\d|2[0-3]):[0-5]\d$/.test(config.firstBy);
  if(!validConfig){$('opening-note').textContent='参数范围无效：请检查上下限、时间和非负整数数量。';$('opening-funnel').innerHTML='';$('opening-result-count').textContent='参数无效，暂不筛选';$('opening-results').innerHTML='';return;}
  const selectedTheme=themeCode?themeView?.items?.find(t=>t.code===themeCode):null;
  const rows=list.map(stock=>({stock,assessment:OpeningRules.assess(stock,themeCode?selectedTheme:sectors.find(s=>s.name===stock.industry),context,config)}));
  const quality=rows.filter(r=>r.assessment.quality),open=rows.filter(r=>r.assessment.openPassed),matched=rows.filter(r=>r.assessment.allPassed);
  $('opening-funnel').innerHTML=[['首板样本',list.length],['首板条件匹配',quality.length],['开盘条件匹配',mode==='prepare'?'待开盘':open.length],['全部条件匹配',context.pointInTime?matched.length:'待验证']].map(([label,n])=>`<div><span>${label}</span><strong>${n}</strong></div>`).join('');
  const filter=$('opening-filter').value,visible=rows.filter(r=>filter==='all'||filter==='quality'&&r.assessment.quality||filter==='complete'&&r.assessment.allPassed);
  visible.sort((a,b)=>Number(b.assessment.allPassed)-Number(a.assessment.allPassed)||Number(b.assessment.quality)-Number(a.assessment.quality)||String(a.stock.first||'99').localeCompare(b.stock.first||'99'));
  $('opening-result-count').textContent=`显示 ${visible.length} / ${list.length} 只 · 按条件匹配情况、首封时间排列`;
  $('opening-results').innerHTML=visible.length?visible.map(({stock:r,assessment:a})=>`<tr><td><a href="https://quote.eastmoney.com/${r.code.startsWith('6')?'sh':'sz'}${r.code}.html" target="_blank" rel="noopener">${e(r.name)}</a><small>${e(r.code)} · ${e(r.industry)}</small></td><td>${a.checks.slice(0,3).map(c=>`<div class="rule-evidence ${c.status}">${c.status==='pass'?'✓':c.status==='fail'?'×':'?'} ${e(reason(c))}</div>`).join('')}</td><td>${mode==='prepare'?'待次日开盘':p(r.quote?.open_pct)}</td><td>${a.checks.slice(4).map(c=>`<div class="rule-evidence ${c.status}">${e(reason(c))}</div>`).join('')||'未启用环境条件'}</td><td><span class="tag ${a.allPassed?'':'neutral'}">${e(a.label)}</span><small>${a.failed.map(c=>e(c.label)+'不符').join('；')||a.unknown.map(c=>e(c.label)+'待核验').join('；')||(mode==='prepare'?'首板准备名单，不是买入信号':'条件匹配不代表可成交或高胜率')}</small></td></tr>`).join(''):'<tr><td colspan="5" class="empty">当前没有满足所选条件的股票。可切换“全部样本”查看具体排除原因，不强行凑名单。</td></tr>';
 }
 window.OpeningDesk={render(snapshot){data=snapshot;render();},setTheme(code,name){themeCode=code;themeName=name;render();}};
})();
