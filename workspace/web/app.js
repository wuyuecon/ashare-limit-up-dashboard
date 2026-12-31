'use strict';
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const number=v=>v!==null&&v!==undefined&&Number.isFinite(Number(v));
const fmt=(v,d=0)=>number(v)?Number(v).toLocaleString('zh-CN',{minimumFractionDigits:d,maximumFractionDigits:d}):'—';
const pct=v=>number(v)?`${v>0?'+':''}${fmt(v,2)}%`:'—';
const color=v=>number(v)?(v>0?'pos':v<0?'neg':''):'';
const span=v=>`<span class="${color(v)}">${pct(v)}</span>`;
const money=v=>number(v)?(Math.abs(v)>=1e8?fmt(v/1e8,2)+'亿':fmt(v/1e4,0)+'万'):'—';
const shortTime=v=>v?String(v).slice(11,19):'—';
const stampText=v=>v?String(v).slice(0,19).replace('T',' '):'未提供';
const marketURL=code=>`https://quote.eastmoney.com/${code.startsWith('6')?'sh':'sz'}${code}.html`;
let snapshot=null, filtered=[], selectedCode=null, timer=60, requestBusy=false;
let watch=new Set();
try{watch=new Set(JSON.parse(localStorage.getItem('first-board-watch')||'[]'));}catch{}
function savedWatch(){try{localStorage.setItem('first-board-watch',JSON.stringify([...watch]));}catch{}}
function empty(cols,text='数据待核验'){return `<tr><td class="empty" colspan="${cols}">${esc(text)}</td></tr>`;}
function good(name){const s=snapshot?.sections?.[name];return s?.status==='ok'&&s.date===snapshot.trade_date;}
function card(title,value,sub,cls=''){return `<div class="metric"><div class="metric-label">${title}</div><div class="metric-value ${cls}">${value}</div><div class="metric-sub">${sub}</div></div>`;}
function renderMarket(){
 const s=snapshot.sections||{}, ix=s.indices||{}, br=s.breadth||{}, m=snapshot.analytics?.summary||{};
 $('market-time').textContent=`指数 ${stampText(ix.as_of)}${good('indices')?'':' · 缓存/待核验'}`;
 const rows=ix.items||[];
 $('indices').innerHTML=rows.map(r=>`<div class="index"><div class="index-name">${esc(r.name)}</div><div class="index-value ${color(r.pct)}">${fmt(r.price,2)}</div><div>${span(r.pct)}</div><svg class="index-spark" role="img" aria-label="${esc(r.name)}真实分时"></svg></div>`).join('')+`<div class="index"><div class="index-name">沪深成交额</div><div class="index-value">${number(ix.amount)?fmt(ix.amount/1e8,0):'—'}</div><div class="muted">亿元 · 非同时间比</div></div>`;
 const valid=good('breadth'), total=valid?br.up+br.down+br.flat:0, breadth=total?br.up/total*100:null;
 $('breadth').innerHTML=`<span>上涨 / 下跌 <b class="pos">${valid?fmt(br.up):'—'}</b> / <b>${valid?fmt(br.down):'—'}</b></span><span>上涨占比 <b>${number(breadth)?fmt(breadth,1)+'%':'—'}</b><span class="breadth-bar"><i style="width:${breadth||0}%"></i></span></span><span>主板封板 <b class="pos">${fmt(m.up)}</b></span><span>跌停 <b>${fmt(m.down)}</b></span><span>触板未封 <b>${fmt(m.broken)}</b></span><span>炸板率 <b>${number(m.break_rate)?fmt(m.break_rate,1)+'%':'—'}</b></span><span class="muted">宽度 ${stampText(br.as_of)}${valid?'':' · 缺测/过期'}</span>`;
 window.MarketCharts.render(snapshot);
}
function renderFeedback(){
 const a=snapshot.analytics||{}, m=a.summary||{}, list=a.candidates||[], close=snapshot.phase==='最近交易日快照';
 $('cohort-date').textContent=`首板基准 ${snapshot.previous_date||'待核验'} → 反馈 ${snapshot.trade_date||'待核验'} · 报价 ${shortTime(snapshot.sections?.quotes?.as_of)}`;
 $('feedback-cards').innerHTML=card('昨日首板全集',fmt(m.total),`有效报价 ${fmt(m.quoted)} / ${fmt(m.total)} · 缺测 ${fmt(m.missing)}`)+card(close?'封二板比例':'盘中暂封二板',number(m.promotion_rate)?fmt(m.promotion_rate,1)+'%':'—',`封二板 ${fmt(m.promoted)} / 昨日首板 ${fmt(m.total)}`,'pos')+card('中位涨幅',pct(m.median_pct),`等权平均 ${pct(m.mean_pct)}`,color(m.median_pct))+card('平均开盘溢价',pct(m.mean_open),`有效开盘样本 ${fmt(m.open_count)}`,color(m.mean_open))+card('未封板平均涨幅',pct(m.nonsealed_mean),`有效样本 ${fmt(m.nonsealed_count)} · 含负反馈`,color(m.nonsealed_mean))+card('跌幅 ≥ 5%',fmt(m.deep_loss),`占有效报价 ${number(m.quoted)&&m.quoted?fmt(m.deep_loss/m.quoted*100,1)+'%':'—'} · 红盘 ${fmt(m.red)}`,'neg');
 const defs=[['≥ +5%',q=>q>=5,''],['0% 至 +5%',q=>q>=0&&q<5,''],['−5% 至 0%',q=>q> -5&&q<0,'loss'],['≤ −5%',q=>q<=-5,'loss']];
 const counts=defs.map(([label,f,cls])=>({label,n:list.filter(r=>r.quote&&number(r.quote.pct)&&f(r.quote.pct)).length,cls}));
 counts.push({label:'缺测 / 过期',n:m.missing||0,cls:'missing'});
 $('distribution').innerHTML=a.available?counts.map(r=>`<div class="distribution-row ${r.cls}"><span>${r.label}</span><div class="track"><div class="fill" style="width:${m.total?r.n/m.total*100:0}%"></div></div><span>${r.n} 家</span></div>`).join(''):'<p class="muted">昨日首板全集尚未核验，等待数据。</p>';
 const b=snapshot.sections?.breadth, market=good('breadth')?`市场上涨 ${fmt(b.up)} 家、下跌 ${fmt(b.down)} 家。`:'市场宽度暂不可用。';
 $('observations').innerHTML=`<p>${market}主板当前涨停高度 ${fmt(m.height)} 板，今日首板 ${fmt(m.today_first)} 家。</p><p>昨日首板${number(m.mean_pct)?`平均 ${pct(m.mean_pct)}，中位 ${pct(m.median_pct)}`:'反馈待核验'}。未封板样本${number(m.nonsealed_mean)?`平均 ${pct(m.nonsealed_mean)}`:'暂无有效统计'}，结合深跌家数检查亏钱效应。</p><p>${m.missing?`有 ${m.missing} 只报价缺测，涨幅统计仅代表有效样本。`:'暂封率使用昨日首板全集作分母。'}盘中封二板会随炸板变化；同业多股走强可作配合观察，不能替代题材核验。</p>`;
}
function renderStructure(){
 const a=snapshot.analytics||{}, ladder=(a.ladder||[]).filter(r=>r.height>=2), sectors=[...(a.sectors||[])].sort((x,y)=>(y.up??-1)-(x.up??-1)||(y.height??-1)-(x.height??-1)||x.name.localeCompare(y.name,'zh-CN'));
 $('height-label').textContent=`最高 ${fmt(a.summary?.height)} 板 · 主板非ST`;
 $('ladder').innerHTML=!a.pool_ok?'<p class="empty">今日涨停池缺测或过期</p>':ladder.length?ladder.map(r=>`<div class="ladder-row"><div class="ladder-level">${r.height}<small> 板<br>${r.items.length}家</small></div><div class="chips">${r.items.map(s=>`<a class="chip" href="${marketURL(s.code)}" target="_blank" rel="noopener">${esc(s.name)}<small>${esc(s.industry)}</small></a>`).join('')}</div></div>`).join(''):'<p class="empty">当前没有主板非ST连板股票</p>';
 $('sectors').innerHTML=sectors.length?sectors.slice(0,12).map(s=>`<tr class="${$('limitup-industry').value===s.name?'selected':''}"><td><button data-industry="${esc(s.name)}">${esc(s.name)}</button></td><td>${span(s.quote?.pct)}</td><td>${fmt(s.up)} / ${fmt(number(s.up)&&number(s.first)?s.up-s.first:null)}</td><td>${fmt(s.height)}板</td><td>${fmt(s.first)}</td><td>${fmt(s.broken)}</td></tr>`).join(''):empty(6);
 $('sector-note').textContent=`按主板涨停家数展示前12个行业，同家数优先看高度；点击行业联动今日涨停全名单。行业指数覆盖全部成份。${good('industries')?'行业报价 '+stampText(snapshot.sections.industries.as_of):'行业指数行情缺测，涨幅留空；封板聚集与梯队仍可观察。'}`;
}
function updateOptions(){
 const selected=$('industry').value, names=[...new Set([...(snapshot.analytics?.candidates||[]).map(r=>r.industry),...(snapshot.analytics?.sectors||[]).map(r=>r.name)])].sort((a,b)=>a.localeCompare(b,'zh-CN'));
 $('industry').innerHTML='<option value="">全部行业</option>'+names.map(n=>`<option value="${esc(n)}">${esc(n)}</option>`).join('');
 if(names.includes(selected))$('industry').value=selected;
 const current=$('limitup-industry').value, poolNames=[...new Set([...(snapshot.analytics?.ladder||[]).flatMap(r=>r.items).map(r=>r.industry),...(snapshot.analytics?.sectors||[]).map(r=>r.name)])].sort((a,b)=>a.localeCompare(b,'zh-CN'));
 $('limitup-industry').innerHTML='<option value="">全部行业</option>'+poolNames.map(n=>`<option value="${esc(n)}">${esc(n)}</option>`).join('');
 if(poolNames.includes(current))$('limitup-industry').value=current;
}
function renderLimitups(){
 const a=snapshot?.analytics||{}, items=a.pool_ok?(a.ladder||[]).flatMap(r=>r.items):[], query=$('limitup-search').value.trim().toLowerCase(), industry=$('limitup-industry').value, level=$('limitup-level').value;
 const rows=items.filter(r=>(!query||`${r.name}${r.code}`.toLowerCase().includes(query))&&(!industry||r.industry===industry)&&(level==='all'||level==='ladder'&&r.height>=2||level==='first'&&r.height===1)&&(!window.ThemeDesk||window.ThemeDesk.matches(r.code)));
 rows.sort((x,y)=>y.height-x.height||String(x.first||'99').localeCompare(y.first||'99')||x.code.localeCompare(y.code));
 $('limitup-count').textContent=a.pool_ok?`${rows.length} / ${items.length} 家 · 连板 ${items.filter(r=>r.height>=2).length} 家${window.ThemeDesk?.selection()?' · 题材：'+window.ThemeDesk.label():''}`:'今日涨停池待核验';
 $('limitup-body').innerHTML=rows.length?rows.map(r=>`<tr><td><a href="${marketURL(r.code)}" target="_blank" rel="noopener">${esc(r.name)}</a><small>${r.code}</small></td><td><span class="tag ${r.height>=2?'':'neutral'}">${r.height===1?'首板':fmt(r.height)+'板'}</span></td><td>${esc(r.industry)}</td><td>${esc(r.first||'—')} / ${esc(r.last||'—')}</td><td>${fmt(r.breaks)}</td><td>${number(r.turnover)?fmt(r.turnover,2)+'%':'—'}</td><td>${money(r.seal_amount)}</td><td>${money(r.amount)}</td><td>${money(r.float_cap)}</td></tr>`).join(''):empty(9,!a.pool_ok?'今日涨停池缺测或过期':items.length?'没有符合当前行业、板数或题材条件的股票':'当前没有主板非ST涨停股票');
}
function renderCandidates(){
 const list=snapshot?.analytics?.candidates||[], query=$('search').value.trim().toLowerCase(), industry=$('industry').value, state=$('state').value, sort=$('sort').value;
 filtered=list.filter(r=>(!query||`${r.name}${r.code}`.toLowerCase().includes(query))&&(!industry||r.industry===industry)&&(!state||r.state===state)&&(!$('watch-only').checked||watch.has(r.code))&&(!$('hide-one').checked||!(r.quote?.one_price&&r.current))&&(!window.ThemeDesk||window.ThemeDesk.matches(r.code)));
 filtered.sort((a,b)=>{if(sort==='first')return String(a.first||'99').localeCompare(b.first||'99');const av=a.quote?.[sort],bv=b.quote?.[sort];return (number(bv)?bv:-Infinity)-(number(av)?av:-Infinity)||a.code.localeCompare(b.code);});
 $('candidate-count').textContent=`${filtered.length} / ${list.length} 家${window.ThemeDesk?.selection()?' · 题材：'+window.ThemeDesk.label():''}`;
 $('candidate-body').innerHTML=filtered.length?filtered.map(r=>{const q=r.quote||{};return `<tr class="${r.code===selectedCode?'selected':''}"><td><button class="watch" data-watch="${r.code}" aria-label="${watch.has(r.code)?'取消自选':'加入自选'} ${esc(r.name)}">${watch.has(r.code)?'★':'☆'}</button><button class="name" data-detail="${r.code}">${esc(r.name)}<small>${r.code}</small></button></td><td>${esc(r.industry)}</td><td><span class="tag ${r.state==='已封二板'?'':'neutral'}">${esc(r.state)}</span></td><td>${span(q.open_pct)}</td><td>${span(q.pct)}</td><td>${span(q.high_pct)}</td><td>${span(q.drawdown)}</td><td>${number(q.turnover)?fmt(q.turnover,2)+'%':'—'}<small>量比 ${fmt(q.volume_ratio,2)}</small></td><td>${money(q.amount)}<small>流通 ${money(q.float_cap)}</small></td><td>${esc(r.first||'—')}<small>炸板 ${fmt(r.breaks)} 次</small></td><td class="flags">${r.flags.map(esc).join(' · ')||'—'}</td></tr>`;}).join(''):empty(11,list.length?'没有符合当前筛选条件的股票':'昨日首板全集尚未核验');
 if(selectedCode)renderDetail(selectedCode);
}
function renderDetail(code){
 const r=snapshot?.analytics?.candidates?.find(r=>r.code===code);if(!r){$('detail').hidden=true;selectedCode=null;return;}
 const q=r.quote||{}, current=r.current||{}, sector=snapshot.analytics.sectors.find(s=>s.name===r.industry);
 selectedCode=code;$('detail').hidden=false;
 $('detail').innerHTML=`<div class="detail-card"><div class="detail-head"><h3>${esc(r.name)} <span class="muted">${code} / ${esc(r.industry)}</span></h3><button id="close-detail">关闭</button></div><div class="detail-grid"><div><h3>今日表现</h3><p>状态：${esc(r.state)} · 现价 ${fmt(q.price,2)}</p><p>开盘 ${span(q.open_pct)} → 当前 ${span(q.pct)}</p><p>日内高点 ${span(q.high_pct)} · 高点回撤 ${span(q.drawdown)}</p><p>报价时间：${stampText(q.as_of)}</p></div><div><h3>昨日封板质量</h3><p>首次 ${esc(r.first||'—')} · 最后 ${esc(r.last||'—')}</p><p>炸板 ${fmt(r.breaks)} 次 · 换手 ${number(r.turnover)?fmt(r.turnover,2)+'%':'—'}</p><p>昨日封单 ${money(r.seal_amount)} · 成交 ${money(r.amount)}</p><p>今日封单 ${money(current.seal_amount)} · 炸板 ${fmt(current.breaks)} 次</p></div><div><h3>行业与核验</h3><p>行业封板 ${fmt(sector?.up)} 家 · 高度 ${fmt(sector?.height)} 板</p><p>同行昨日首板晋级 ${fmt(sector?.promoted)} / ${fmt(sector?.yesterday)}</p><p>${r.flags.map(esc).join('；')||'无触发的提示项；不代表低风险。'}</p><p><a href="${marketURL(code)}" target="_blank" rel="noopener">打开行情与公告 ↗</a></p></div></div></div>`;
 $('close-detail').onclick=()=>{selectedCode=null;$('detail').hidden=true;renderCandidates();};
}
function renderToday(){
 const a=snapshot.analytics||{}, items=a.today_firsts||[];
 $('today-count').textContent=`${a.pool_ok?items.length:'—'} 家 · 当前封板`;
 $('today-body').innerHTML=items.length?items.map(r=>`<tr><td><a href="${marketURL(r.code)}" target="_blank" rel="noopener">${esc(r.name)}</a><small>${r.code}</small></td><td>${esc(r.industry)}</td><td>${esc(r.first||'—')} / ${esc(r.last||'—')}</td><td>${fmt(r.breaks)}</td><td>${number(r.turnover)?fmt(r.turnover,2)+'%':'—'}</td><td>${money(r.seal_amount)}</td><td>${number(r.seal_amount)&&r.amount>0?fmt(r.seal_amount/r.amount*100,1)+'%':'—'}</td><td>${money(r.float_cap)}</td></tr>`).join(''):empty(8,a.pool_ok?'当前没有主板非ST首板':'今日涨停池待核验');
}
function renderSources(){
 const names={indices:'指数',breadth:'市场宽度',previous:'昨日涨停全集',up:'今日涨停',broken:'今日炸板',down:'今日跌停',industries:'行业指数',quotes:'候选股报价',theme_quotes:'题材指数',theme_memberships:'个股题材归属'}, states={ok:'已获取',stale:'过期/失败缓存',unavailable:'缺测',cached:'磁盘缓存，待刷新'};
 $('sources').className='sources';
 $('sources').innerHTML=Object.entries(snapshot.sections||{}).map(([name,s])=>`<div class="source-row"><b>${names[name]||name} · ${s.cached_close?'收盘缓存':states[s.status]||s.status}</b><br>${esc(s.source||'等待接口返回')}<br>数据日期 ${esc(s.date||'—')} · 行情时间 ${stampText(s.as_of)}<br>获取时间 ${stampText(s.retrieved_at)}${s.error?'<br>异常：'+esc(s.error):''}</div>`).join('');
}
function render(){
 $('trade-date').textContent=`行情交易日 ${snapshot.trade_date||'待核验'}`;
 $('clock').textContent=shortTime(snapshot.sections?.quotes?.as_of||snapshot.sections?.indices?.as_of).slice(0,5);
 $('phase').textContent=snapshot.phase||'待核验';
 const failed=Object.entries(snapshot.sections||{}).filter(([,s])=>s.status!=='ok');
 $('status').textContent=snapshot.refreshing?'正在获取新快照，当前显示上一份数据…':`最近完成 ${stampText(snapshot.completed_at)} · ${failed.length?'有 '+failed.length+' 项缺测或缓存':'数据已获取'}`;
 const warnings=[];
 if(snapshot.error)warnings.push(snapshot.error);
 if(!snapshot.analytics?.available)warnings.push(snapshot.analytics?.reason||'昨日首板全集尚未核验');
 if(snapshot.analytics?.summary?.missing)warnings.push(`候选股 ${snapshot.analytics.summary.missing} 只报价缺测/过期，平均涨幅仅代表有效样本`);
 if(!good('up'))warnings.push('今日涨停池未取得有效快照，晋级率与高度暂不计算');
 $('warning').hidden=!warnings.length;$('warning').textContent=warnings.join('；');
 updateOptions();renderMarket();window.ThemeDesk.render(snapshot);window.OpeningDesk.render(snapshot);renderFeedback();renderStructure();renderLimitups();renderCandidates();renderToday();renderSources();
}
// live:start
async function load(){
 if(requestBusy)return;requestBusy=true;
 try{const r=await fetch('/api/snapshot',{headers:{'X-Dashboard-Visible':'1'},cache:'no-store',signal:AbortSignal.timeout(10000)});if(!r.ok)throw Error(`HTTP ${r.status}`);snapshot=await r.json();render();}
 catch(e){$('warning').hidden=false;$('warning').textContent='无法连接本机服务。当前页面为旧快照，请双击「启动涨停板看板.cmd」恢复连接。';$('status').textContent='连接中断 · 保留原行情时间';}
 finally{requestBusy=false;}
}
// live:end
for(const id of ['search','industry','state','sort','watch-only','hide-one'])$(id).addEventListener(id==='search'?'input':'change',()=>{renderCandidates();if(id==='industry')renderStructure();});
$('reset').onclick=()=>{for(const id of ['search','industry','state'])$(id).value='';$('sort').value='pct';$('watch-only').checked=false;$('hide-one').checked=false;renderCandidates();renderStructure();};
$('candidate-body').onclick=e=>{const star=e.target.closest('[data-watch]'), detail=e.target.closest('[data-detail]');if(star){const c=star.dataset.watch;watch.has(c)?watch.delete(c):watch.add(c);savedWatch();renderCandidates();}if(detail){renderDetail(detail.dataset.detail);renderCandidates();$('detail').scrollIntoView({behavior:'smooth',block:'nearest'});}};
for(const id of ['limitup-search','limitup-industry','limitup-level'])$(id).addEventListener(id==='limitup-search'?'input':'change',()=>{renderLimitups();if(id==='limitup-industry')renderStructure();});
$('limitup-reset').onclick=()=>{for(const id of ['limitup-search','limitup-industry'])$(id).value='';$('limitup-level').value='all';window.ThemeDesk?.clear();renderLimitups();renderStructure();};
$('sectors').onclick=e=>{const b=e.target.closest('[data-industry]');if(b){$('limitup-search').value='';$('limitup-level').value='all';$('limitup-industry').value=b.dataset.industry;renderLimitups();renderStructure();$('limitups').scrollIntoView({behavior:'smooth'});}};
// live:start
$('refresh').onclick=async()=>{const b=$('refresh');b.disabled=true;try{const r=await fetch('/api/refresh',{method:'POST',signal:AbortSignal.timeout(10000)});if(!r.ok)throw Error();$('status').textContent='已请求更新…';timer=60;await load();}catch{$('status').textContent='刷新失败，请检查本机服务';}finally{b.disabled=false;}};
// live:end
$('export').onclick=()=>{
 const rows=[['行情交易日','昨日首板日','代码','名称','行业','状态','开盘溢价%','当前涨幅%','高点回撤%','换手率%','行情时间','提示'],...filtered.map(r=>[snapshot.trade_date,snapshot.previous_date,r.code,r.name,r.industry,r.state,r.quote?.open_pct,r.quote?.pct,r.quote?.drawdown,r.quote?.turnover,r.quote?.as_of,r.flags.join('；')])];
 const cell=x=>'"'+String(x??'').replace(/^[=+@]/,"'$&").replaceAll('"','""')+'"';
 const blob=new Blob(['\uFEFF'+rows.map(r=>r.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`昨日首板候选_${snapshot?.trade_date||'待核验'}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
const archive=document.getElementById('limit-up-snapshot');
if(archive){
  snapshot=JSON.parse(archive.textContent);
  render();
  $('status').textContent='存档时间 '+stampText(snapshot.server_time)+' · '+(snapshot.capture.issues.join('、')||'核验通过');
}else{
// live:start
document.addEventListener('visibilitychange',()=>{if(!document.hidden){timer=60;load();}});
setInterval(()=>{if(document.hidden)return;timer--;if(timer<=0){timer=60;load();}if(snapshot?.refreshing&&timer%3===0)load();$('countdown').textContent=`${timer}秒后检查更新`;},1000);
load();
// live:end
}
document.addEventListener('theme-selected',()=>{renderCandidates();renderLimitups();});
let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{if(snapshot)window.MarketCharts.render(snapshot);},120);});
