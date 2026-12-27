"use strict";
function nestedCards(items){
 $("contrast").innerHTML=items.map(([name,number,hint])=>"<div><span>"+name+"</span><b>"+number+"</b><small>"+hint+"</small></div>").join("");
}
function renderNested(tab){
 const obj=D.nested;
 if(!obj){$("summary").textContent="请重新启动 2.0 服务。";$("results").textContent="";return}
 const early=tab==="early";
 if(early){
  $("subFetch").hidden=!obj.missing||D.options.offline;
  $("showAlerts").hidden=!obj.available;
  $("nestedState").textContent=obj.available?"已核对 "+obj.eligible+" 段回调的分钟行情":obj.reason+(D.options.offline&&obj.missing?"，请切换到在线窗口。":"");
  if(!obj.available){
   $("results").textContent="";$("summary").textContent="回调内的分钟数据完整后才计算提前方案。";return
  }
  nestedCards(["tip","locked"].flatMap(key=>{
   const alerts=obj.alerts.filter(s=>s.rule===key);
   const closed=alerts.filter(s=>s.resolved!=null),hit=alerts.filter(s=>s.lead!=null);
   const title=key==="tip"?"底分型":"锁笔";
   return [[title+" · 匹配正式二买",win(closed.length?hit.length/closed.length:null),hit.length+" 次匹配 / "+closed.length+" 次已结束"],
     [title+" · 平均提前",hit.length?fmt(hit.reduce((n,s)=>n+s.lead,0)/hit.length,1)+" 根":"—","同一极值 "+hit.filter(s=>s.sameLow).length+" 次"]]
  }));
  $("summary").textContent="用回调内部的分钟笔作观察，结构递归另见完整回测。提前提示含失败样本，下一根开盘成交，按原始顶预警退出。";
 }else{
  const all=obj.cases;
  nestedCards([["严格二买",all.length+" 次","含影线不破一买低点"],["强反弹",all.filter(s=>s.speed>=1).length+" 次","速度不低于前一笔下跌"],["浅回调",all.filter(s=>s.depth<=.5).length+" 次","回吐不超过反弹的一半"],["同根冲突",all.filter(s=>s.conflict).length+" 次","原始顶预警优先退出"]]);
  $("summary").textContent="四类互斥 · 各自独立回测 · 同一原始顶预警退出 · 点击分型核对信号，点击成交查看买卖时点。";
 }
 table("results",[early?"入场方式":"二买类型","触发","冲突","平仓","胜率","累计净盈利率","平均每笔","期末"],early?obj.early:obj.rows,
  r=>[r.name,r.raw,r.conflicts,r.count,win(r.win),ratio(r.total),ratio(r.avg),r.position?"持有":"空仓"],r=>{
   if(early)nestedTrades(r);else typeCases(r)
  });
 if(early)nestedAlerts();else typeCases(obj.rows.at(-1));
}
function typeCases(row){
 const list=D.nested.cases.filter(s=>row.rule==="formal"||s.style===row.rule).reverse();
 const fills=new Map([...row.trades,...(row.position?[row.position]:[])].map(t=>[t.at,t]));
 table("trades",["二买类型","确认时刻","反弹速度比","回吐","极值","开仓时间","平仓时间","净收益"],list,
  s=>{const t=fills.get(s.at);return [s.style,stamp(s.at),fmt(s.speed,2)+" 倍",win(s.depth),fmt(s.price),s.conflict?"顶预警冲突":t?.start||"未开仓",t?.end||"—",ratio(t?.ret)]},
  s=>{selectEvent({...s,reason:s.style+"，反弹速度 "+fmt(s.speed,2)+" 倍，回吐 "+win(s.depth)+"。"+s.reason});$("chart").scrollIntoView({block:"center"})});
}
function nestedTrades(row){
 const list=[...row.trades].reverse();
 if(row.position)list.unshift(row.position);
 table("trades",["信号","决定时刻","买入价","开仓","卖出价","平仓","净收益"],list,
  t=>[t.signal,stamp(t.at),fmt(t.entry),t.start,fmt(t.exit),t.end||"持有",ratio(t.ret)],t=>{
    const alert=D.nested.alerts.find(a=>a.at===t.at&&a.label===t.signal);
    if(alert){inspectAlert(alert);return}
    const s=D.nested.cases.find(a=>a.at===t.original);
    if(s){selectEvent({...s,at:t.at,label:t.signal,reason:t.at===t.original?s.reason:"同根冲突后收盘突破预警高点"});$("chart").scrollIntoView({block:"center"})}
  });
}
function inspectAlert(s){
 const details=s.vertices?s.pattern+"，分钟端点 "+s.turn+"，中枢 "+fmt(s.zd)+" – "+fmt(s.zg):"一买后的首次回调进入观察";
 selectEvent({...s,reason:details+"。结果为"+s.state+"。",status:"提前候选",ended:null});
 $("inspect").querySelector("dl").innerHTML="<dt>一买低点</dt><dd>"+fmt(s.floor)+"</dd><dt>首次决定</dt><dd>"+stamp(s.at)+"</dd><dt>结果</dt><dd>"+s.state+"</dd><dt>结果可见</dt><dd>"+(s.resolved!=null?stamp(s.resolved):"观察中")+"</dd>"+
 (s.vertices?"<dt>下探幅度比</dt><dd>"+fmt(s.force.ratios.move,2)+"</dd><dt>下探速度比</dt><dd>"+fmt(s.force.ratios.speed,2)+"</dd><dt>分钟证据所在 K 线</dt><dd>"+s.seen.slice(0,16)+"</dd>":"");
 $("chart").scrollIntoView({block:"center"});
}
function nestedAlerts(){
 const rows=D.nested.alerts.filter(s=>s.rule!=="arm").sort((a,b)=>b.at-a.at);
 table("trades",["提前提示","可见时刻","内部结构","低点","结果","提前根数","同低点","开盘价差"],rows,
  s=>[s.label,stamp(s.at),s.pattern,fmt(s.price),s.state,s.lead??"—",s.lead==null?"—":s.sameLow?"是":"否",pct(s.earlierPrice)],inspectAlert);
}
