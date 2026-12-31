(function(root){
 'use strict';
 const defaults={firstBy:'10:30',maxBreaks:2,minCap:20,maxCap:150,minOpen:0,maxOpen:5,needIndustry:true,minPeers:2,needBreadth:true,minBreadth:50};
 const num=x=>x!==null&&x!==undefined&&x!==''&&Number.isFinite(Number(x));
 function assess(stock,sector,context,config){
  const c={...defaults,...config},checks=[];
  const add=(key,label,value,ok,known=true)=>checks.push({key,label,value,status:known?(ok?'pass':'fail'):'unknown'});
  add('first','首封时间',stock.first||'缺测',stock.first?.slice(0,5)<=c.firstBy,!!stock.first);
  add('breaks','炸板次数',stock.breaks,num(stock.breaks)&&stock.breaks<=c.maxBreaks,num(stock.breaks));
  const cap=num(stock.float_cap)?stock.float_cap/1e8:null;
  add('cap','首板日流通市值',cap,num(cap)&&cap>=c.minCap&&cap<=c.maxCap,num(cap));
  const quality=checks.every(x=>x.status==='pass');
  const opening=stock.quote?.open_pct;
  if(context.mode==='prepare')checks.push({key:'open',label:'次日开盘',value:'待开盘',status:'pending'});
  else add('open','开盘涨幅',opening,num(opening)&&opening>=c.minOpen&&opening<=c.maxOpen,num(opening));
  if(c.needIndustry){
   if(context.mode==='prepare')checks.push({key:'industry',label:context.groupLabel||'开盘行业配合',value:'待开盘',status:'pending'});
   else{
    const peers=num(sector?.up)?Math.max(0,sector.up-(stock.current?1:0)):null;
    const known=context.pointInTime&&num(sector?.quote?.pct)&&num(peers);
    add('industry',context.groupLabel||'开盘行业配合',{pct:sector?.quote?.pct,peers},sector?.quote?.pct>0&&peers>=c.minPeers,known);
   }
  }
  if(c.needBreadth){
   if(context.mode==='prepare')checks.push({key:'breadth',label:'开盘市场宽度',value:'待开盘',status:'pending'});
   else{
    const b=context.breadth,total=b?.up+b?.down+b?.flat,pct=total>0?b.up/total*100:null;
    add('breadth','开盘上涨占比',pct,pct>=c.minBreadth,context.pointInTime&&b?.status==='ok'&&num(pct));
   }
  }
  const allPassed=checks.every(x=>x.status==='pass'),failed=checks.filter(x=>x.status==='fail'),unknown=checks.filter(x=>x.status==='unknown');
  const label=!quality?'首板条件未满足':context.mode==='prepare'?'待次日开盘':!context.pointInTime?'仅作开盘价复核':allPassed?'观察条件匹配':failed.length?'开盘条件未满足':'待补当时数据';
  return {quality,openPassed:quality&&checks.find(x=>x.key==='open')?.status==='pass',allPassed:allPassed&&context.pointInTime,label,checks,failed,unknown};
 }
 const api={defaults,assess};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.OpeningRules=api;
})(typeof window==='undefined'?{}:window);
