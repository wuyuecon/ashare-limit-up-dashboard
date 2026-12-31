(function(){
 'use strict';
 const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const n=v=>typeof v==='number'&&Number.isFinite(v),fmt=v=>n(v)?v.toFixed(1):'—',pct=v=>n(v)?`${v>0?'+':''}${v.toFixed(2)}%`:'缺测',count=v=>n(v)?v:'—';
 const continued=r=>n(r?.up)&&n(r?.first)?r.up-r.first:null;
 let data=null,selected='',started=false,pins=new Set();
 try{pins=new Set(JSON.parse(localStorage.getItem('first-board-theme-pins')||'[]'));}catch{}
 function init(){if(started)return;started=true;
  for(const id of ['theme-mode','theme-frame','theme-scope','theme-sort','theme-pinned'])$(id).addEventListener('change',render);
  $('theme-search').addEventListener('input',render);
  $('theme-clear').onclick=()=>choose('');
  $('theme-rows').onclick=event=>{const pin=event.target.closest('[data-pin-theme]'),button=event.target.closest('[data-theme]');if(pin){const code=pin.dataset.pinTheme;pins.has(code)?pins.delete(code):pins.add(code);try{localStorage.setItem('first-board-theme-pins',JSON.stringify([...pins]));}catch{}render();}else if(button)choose(button.dataset.theme);};
 }
 function choose(code){selected=code;const item=data?.analytics?.themes?.items?.find(r=>r.code===code);window.OpeningDesk?.setTheme(code,item?.name||'');render();document.dispatchEvent(new CustomEvent('theme-selected'));}
 function render(){
  if(!data)return;init();const current=data.analytics?.themes||{},frames=(data.opening?.frames||[]).filter(f=>f.analytics?.themes),sel=$('theme-frame'),old=sel.value;
  sel.innerHTML=frames.length?frames.map((f,i)=>`<option value="${i}">${esc(f.captured_at.slice(11,19))} 实际留档</option>`).join(''):'<option value="">无题材早盘留档</option>';
  if([...sel.options].some(o=>o.value===old))sel.value=old;else if(frames.length)sel.value=String(frames.length-1);
  const mode=$('theme-mode').value,frame=frames[Number(sel.value)],early=frame?.analytics?.themes;
  sel.disabled=mode==='current'||!frames.length;
  const view=mode==='opening'?early:current;
  const c=view?.coverage||{};
  $('theme-status').textContent=mode==='current'?`${data.trade_date} · 概念行情 ${current.quote_time?.slice(11,19)||'缺测'} · 相关股票归属 ${c.mapped??0}/${c.requested??0}`:mode==='opening'?(early?`仅使用 ${frame.captured_at} 实际留档；不补入后续行情或归属`:'未保存题材早盘快照，无法还原当时强度。'):(early?`${frame.captured_at.slice(11,19)} 早盘证据 → 当前/收盘结果；结果仅用于复盘`:'没有题材早盘留档，仅展示结果，不能判断早盘是否已强。');
  $('theme-coverage').textContent=`题材指数与上涨家数覆盖全部成份；封板和首板仅统计主板非ST。归属缺测 ${c.missing?.length??current.coverage?.missing?.length??0} 只时，涉及完整分母的数量和比率留空。概念可重叠，家数不可相加。`;
  const scope=$('theme-scope').value,query=$('theme-search').value.trim().toLowerCase(),sort=$('theme-sort').value;
  const rows=(view?.items||[]).filter(r=>(!query||r.name.toLowerCase().includes(query))&&(!$('theme-pinned').checked||pins.has(r.code))&&(scope==='all'||scope==='up'&&r.leaders?.length>0||scope==='ladder'&&r.leaders?.some(s=>s.height>=2)));
  const value=r=>sort==='pct'?r.quote?.pct:sort==='height'?r.height:sort==='breadth'?r.breadth:r.up;
  rows.sort((a,b)=>(n(value(b))?value(b):-Infinity)-(n(value(a))?value(a):-Infinity)||a.name.localeCompare(b.name,'zh-CN'));
  $('theme-count').textContent=`${rows.length} 个题材 · 按所选单项指标排序，不是盈利评分`;
  $('theme-head').innerHTML=mode==='review'?'<tr><th>关注 / 题材</th><th>早盘涨幅 / 封板</th><th>当前涨幅 / 封板</th><th>早盘 → 当前高度</th><th>当前连板 / 首板</th><th>对照说明</th></tr>':'<tr><th>关注 / 题材</th><th>涨幅 / 上涨占比</th><th>封板 / 连板</th><th>最高连板</th><th>首板补充</th><th>封板率</th></tr>';
  $('theme-rows').innerHTML=rows.length?rows.map(r=>{
   const title=`<td><button data-pin-theme="${r.code}" aria-label="${pins.has(r.code)?'取消关注':'关注'}题材 ${esc(r.name)}">${pins.has(r.code)?'★':'☆'}</button><button data-theme="${r.code}" class="theme-name">${esc(r.name)}</button><small>点击查看题材内涨停个股</small></td>`;
   if(mode==='review'){const before=early?.items?.find(t=>t.code===r.code);return `<tr class="${selected===r.code?'selected':''}">${title}<td>${pct(before?.quote?.pct)}<small>封板 ${count(before?.up)}</small></td><td>${pct(r.quote?.pct)}<small>封板 ${count(r.up)}</small></td><td>${count(before?.height)}板 → ${count(r.height)}板</td><td>${count(continued(r))} / ${count(r.first)}</td><td>${before?n(before.up)&&n(r.up)?`封板变化 ${r.up-before.up>=0?'+':''}${r.up-before.up}家`:'部分数据缺测':'早盘无留档'}<small>不能用收盘排序反推早盘选择</small></td></tr>`;}
   return `<tr class="${selected===r.code?'selected':''}">${title}<td>${pct(r.quote?.pct)}<small>上涨占比 ${fmt(r.breadth)}%</small></td><td>${count(r.up)} / ${count(continued(r))}</td><td>${count(r.height)}板</td><td>${count(r.first)}</td><td>${fmt(r.seal_rate)}%<small>触板未封 ${count(r.broken)}</small></td></tr>`;
  }).join(''):'<tr><td colspan="6" class="empty">当前范围暂无题材，或所选时点数据未留存。可以切换范围或清空搜索。</td></tr>';
  $('theme-clear').hidden=!selected;
  const topic=view?.items?.find(r=>r.code===selected);
  $('theme-selection').textContent=selected?`已聚焦：${topic?.name||current.items?.find(r=>r.code===selected)?.name||selected} · 下方涨停全名单使用当前行情，首板专题同步筛选`:'点击题材聚焦涨停个股；☆可以保存关注题材';
  const focus=$('theme-focus');focus.hidden=!selected;
  if(!selected)return;
  if(!topic){focus.innerHTML='<p class="note">所选时点缺少该题材数据，不能用当前信息补齐。</p>';return;}
  const source=mode==='opening'?frame.analytics:data.analytics;
  const stocks=(source?.ladder||[]).flatMap(r=>r.items).filter(s=>(view.memberships?.[s.code]||[]).includes(selected)).sort((a,b)=>b.height-a.height||String(a.first||'99').localeCompare(b.first||'99')||a.code.localeCompare(b.code));
  focus.innerHTML=`<div class="theme-focus-head"><h3>${esc(topic.name)} · 涨停个股与连板梯队</h3><span class="muted">${mode==='opening'?'实际早盘时点':'当前/收盘结果'} · 行业作为个股辅助信息</span></div><div class="theme-leaders">已识别封板梯队：${topic.leaders.map(s=>`${esc(s.name)} ${s.height}板`).join(' / ')||'暂无有效封板数据'}</div><div class="scroll">${stocks.length?`<table><thead><tr><th>股票 / 行业</th><th>连续板数</th><th>首次 / 最后封板</th><th>炸板次数</th></tr></thead><tbody>${stocks.map(s=>`<tr><td>${esc(s.name)}<small>${esc(s.code)} · ${esc(s.industry)}</small></td><td>${s.height===1?'首板':s.height+'板'}</td><td>${esc(s.first||'缺测')} / ${esc(s.last||'缺测')}</td><td>${count(s.breaks)}</td></tr>`).join('')}</tbody></table>`:'<p class="note">该时点没有已识别的题材内涨停股，或归属/股池缺测。</p>'}</div><p class="note">来源为东方财富概念归属，并不确认每只股票当天上涨由该题材驱动。题材交叉的股票需结合公告和业务核验；归属缺测时这里只展示已识别个股。</p>`;
 }
 window.ThemeDesk={render(snapshot){data=snapshot;render();},clear(){choose('');},matches(code){return !selected||(data?.analytics?.themes?.memberships?.[code]||[]).includes(selected);},selection(){return selected;},label(){return data?.analytics?.themes?.items?.find(r=>r.code===selected)?.name||selected;}};
})();
