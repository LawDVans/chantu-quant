"use strict";
function showPrecision(){
 const cards=[];
 for(const [name,side] of [["顶部","top"],["底部","bottom"]]){
  const {raw,firm}=D.second.stats[side];
  cards.push('<div><span>'+name+'端点确认率</span><b>'+win(raw.precision)+' → '+win(firm.precision)+'</b><small>原始 '+raw.closed+' 次 · 加强 '+firm.closed+' 次已结束</small></div>');
  cards.push('<div><span>'+name+'平均提前根数</span><b>'+fmt(raw.lead,1)+' → '+fmt(firm.lead,1)+'</b><small>仅统计最终锁定的预警</small></div>');
 }
 $("contrast").innerHTML=cards.join("");
}
function renderSecond(){
 const rows=D.second.rows,base=rows.find(r=>r.kind==="2"&&r.rule==="raw");
 const alerts=D.second.stats.top;
 const actual=D.signals.filter(s=>s.level===0&&s.kind==="2"&&s.side>0);
 const tiles=[
  ["严格二买",actual.length+" 次","原始顶预警同根冲突 "+base.conflicts+" 次"],
  ["二买 · 原始预警退出",win(base.win),"平仓 "+base.count+" 笔 · 净盈利率 "+pct(base.total)],
  ["顶部端点确认率",win(alerts.raw.precision)+" → "+win(alerts.firm.precision),"已结束 "+alerts.raw.closed+" 次 → "+alerts.firm.closed+" 次"],
  ["顶部平均提前根数",fmt(alerts.raw.lead,1)+" → "+fmt(alerts.firm.lead,1),"原始预警 → 加强预警"]
 ];
 $("contrast").innerHTML=tiles.map(([k,v,d])=>"<div><span>"+k+"</span><b>"+v+"</b><small>"+d+"</small></div>").join("");
 $("summary").textContent="笔级入场 · 单边费用 "+D.fee+" bp / 滑点 "+D.slip+" bp · 点击方案查看逐笔成交。端点确认率与交易胜率分开统计。";
 table("results",["入场","退出与附加条件","过滤","同根冲突","已平仓","胜率","累计净盈利率","平均每笔","期末"],rows,
  r=>["<b>"+(r.kind==="2"?"严格二买":"三买对照")+"</b>",r.name,r.filtered,r.conflicts,r.count,win(r.win),ratio(r.total),ratio(r.avg),r.position?"持有":"空仓"],showFills);
}
function showFills(row){
 const trades=[...row.trades].reverse();
 if(row.position)trades.unshift(row.position);
 table("trades",["信号","确认时刻","开仓","买入价","触发退出","平仓","卖出价","净收益"],trades,
  t=>[t.signal,stamp(t.original),t.start,fmt(t.entry),t.trigger?'<button data-sell>'+t.trigger+'</button>':"持有",t.end||"—",fmt(t.exit),ratio(t.ret)],
  (t,el)=>{
   let s=D.signals.find(a=>!a.level&&a.at===t.original&&a.side>0&&a.kind===row.kind);
   if(el.closest("[data-sell]")){
    const w=D.warnings.find(a=>a.at===t.source&&a.side<0);
    if(t.trigger.includes("预警")&&w){
     s={...w,at:t.sellAt,label:t.trigger,reason:"原始预警 "+stamp(t.source)+"，退出决定 "+stamp(t.sellAt)};
    }else s=D.signals.find(a=>!a.level&&a.at===t.sellAt&&a.label===t.trigger);
   }else if(s&&t.at!==t.original){
    s={...s,at:t.at,label:t.signal,reason:"二买确认 "+stamp(t.original)+(row.rule==="wait"?"，随后收盘回落至中点以内":"，随后收盘收复首次反弹高点")};
   }
   if(s){selectEvent(s);$("chart").scrollIntoView({block:"center"})}
  });
 $("trades").insertAdjacentHTML("afterbegin","<h2>"+(row.kind==="2"?"二买":"三买")+" · "+row.name+"　交易明细</h2>");
 $("trades").scrollIntoView({block:"nearest"});
}
function renderEntry(){
 if(!D.entry){$("summary").textContent="请重启 2.0 服务以加载入场对照。";$("results").innerHTML="";return}
 const {rows,cases}=D.entry;
 const median=values=>{
  if(!values.length)return null;
  const a=[...values].sort((x,y)=>x-y),i=Math.floor(a.length/2);
  return a.length%2?a[i]:(a[i-1]+a[i])/2;
 };
 const cards=[["严格二买",cases.length+" 次"],["确认间隔中位数",fmt(median(cases.map(c=>c.delay)),1)+" 根"],
  ["确认收盘距极值中位数",pct(median(cases.map(c=>c.distance)))],
  ["等待后满足",cases.filter(c=>c.state==="回落后满足").length+" 次"]];
 $("contrast").innerHTML=cards.map(([title,n])=>"<div><span>"+title+"</span><b>"+n+"</b></div>").join("");
 $("summary").textContent="原始顶预警退出 · 中点取首次反弹高点与二买极值的均价。点击方案看成交，点击下方信号定位确认时刻。";
 table("results",["入场条件","触发","平仓","胜率","累计净盈利率","每笔均值","开盘超中点","期末"],rows,
  r=>[r.name,r.raw,r.count,win(r.win),ratio(r.total),ratio(r.avg),r.trades.filter(t=>t.gapAbove).length,r.position?"持有":"空仓"],showFills);
 table("trades",["确认收盘时间","二买极值","中点","确认收盘价","间隔根数","等待结果","最早开盘"],[...cases].reverse(),
  c=>[stamp(c.at),fmt(c.price),fmt(c.mid),fmt(c.close),c.delay,c.state,c.trigger==null?"—":openTime(c.trigger+1)],
  c=>{selectEvent(D.signals.find(s=>!s.level&&s.at===c.at&&s.side>0&&s.kind==="2"));$("chart").scrollIntoView({block:"center"})});
}
function renderLinks(){
 const rows=[...D.promotions].reverse();
 const count=key=>rows.filter(r=>r.source===key).length;
 $("summary").textContent=(D.checked?"校验下级中枢":"原版方向递归")+" · 已有中枢 "+count("已有中枢")+" 段 · 内部重合 "+count("内部三段重合")+" 段 · 缺少完整中枢 "+count("无完整中枢")+" 段。点击记录查看下级结构。";
 table("results",["目标层","起点","终点","可见时刻","下级段数","依据","处理"],rows,
  r=>[names[r.level],openTime(r.first),openTime(r.i),stamp(r.at),r.parts,r.source,r.accepted?"连接":"断开重起"],
  r=>{
   $("scope").value=r.level-1;showLayer(false);
   const z=r.children[0];
   const p=D.layers[r.level-1].find(x=>x.i===r.first),q=D.layers[r.level-1].find(x=>x.i===r.i);
   plot.jump({from:r.first,i:r.i,at:r.at,p0:p.p,p1:q.p,zoneBox:z});
   $("status").textContent=names[r.level];
   $("inspect").innerHTML="<h2>"+r.source+"</h2><p>本段包含 "+r.parts+" 个下级单元，"+(r.accepted?"按当前规则连接。":"断开连接，从末端重新起算。")+"</p>"+
    "<dl><dt>起点</dt><dd>"+openTime(r.first)+"</dd><dt>终点</dt><dd>"+openTime(r.i)+"</dd><dt>当时可见</dt><dd>"+stamp(r.at)+"</dd>"+
    (z?"<dt>首个重合区间</dt><dd>"+fmt(z.zd)+" – "+fmt(z.zg)+"</dd><dt>重合可见</dt><dd>"+stamp(z.at)+"</dd>":"")+"</dl>";
   $("chart").scrollIntoView({block:"center"});
  });
}
