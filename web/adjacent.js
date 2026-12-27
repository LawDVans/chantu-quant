"use strict";
function renderAdjacent(level){
 if(!D.canonical){
  $("summary").textContent="请在结构联立中选择「三段中枢校验」，用相邻两个结构层计算。";
  $("results").textContent="";return
 }
 const r=D.adjacent[level-1];
 if(r){
  nestedCards([["本级 L"+level+" · 二买",r.raw+" 次","已开仓 "+r.opened+" 次 · 同根冲突 "+r.conflicts+" 次"],
   ["次级 L"+r.lower+" · 一卖",r.sellCount+" 次","持仓后首次一卖退出"],
   ["平仓胜率",win(r.win),r.count+" 笔已平仓"],
   ["区间净收益",pct(r.total),r.exitWaiting?"一卖已确认 · 等开盘":r.waiting?"二买已确认 · 等开盘":r.position?"仍持有 · 末收盘估值":"当前空仓"]]);
 }
 $("summary").textContent=!r?"L0 是笔级基准，下方没有可计算的次级别。点击下方任一级别组合查看。":
  "本级首次回调守住一买低点，次级首次正式一卖退出。均在确认后下一根开盘成交。"+
  (r.raw?"点成交行看两端，点「二买」或「一卖」单看依据。":"当前窗口没有本级二买，可打开买卖图例核对。");
 table("results",["买入 → 卖出","二买","开仓","平仓","胜率","平均每笔","区间净收益","状态"],D.adjacent,
  a=>["L"+a.level+" 二买 → L"+a.lower+" 一卖",a.raw,a.opened,a.count,win(a.win),ratio(a.avg),ratio(a.total),a.position?"持有":"空仓"],
  a=>{$("scope").value=a.level;showLayer()});
 if(!r)return;
 $("results").querySelectorAll("tbody tr")[level-1].classList.add("active");
 const fills=[...r.trades].reverse();
 if(r.position)fills.unshift(r.position);
 table("trades",["本级","确认时间","买入时间","买入价","次级","确认时间","卖出时间","卖出价","净收益"],fills,
  t=>['<button data-jump="buy">二买</button>',stamp(t.at),t.start,fmt(t.entry),
    t.sellAt!=null?'<button data-jump="sell">一卖</button>':"等待一卖",t.sellAt!=null?stamp(t.sellAt):"—",t.end||"持有",fmt(t.exit),ratio(t.ret)],
  (t,target)=>showPair(t,true,target.dataset.jump));
}
function showPair(t,scroll=true,which){
 const buy=D.signals.find(s=>s.level===t.level&&s.at===t.at&&s.kind==="2"&&s.side===1);
 const sell=D.signals.find(s=>s.level===t.level-1&&s.at===t.sellAt&&s.kind==="1"&&s.side===-1);
 if(!buy)return;
 if(which){
  const s=which==="sell"?sell:buy;
  if(s===sell){
   const recent=D.zones.filter(z=>z.level===s.level&&z.at<=s.at).slice(-2);
   $("lowerZones").checked=true;plot.showLower=true;
   inspector(s);plot.jump({...s,windowFrom:recent[0]?.i??s.i});
   $("inspect").querySelector("dl").insertAdjacentHTML("beforeend",recent.map((z,i)=>'<dt>次级中枢 '+(i+1)+'</dt><dd>'+fmt(z.zd)+' – '+fmt(z.zg)+'</dd>').join(""));
  }else{
   inspector(s);plot.jump({...s,windowFrom:s.retest.first});
   $("inspect").querySelector("dl").insertAdjacentHTML("beforeend",'<dt>一买确认</dt><dd>'+stamp(s.retest.firstAt)+'</dd><dt>反弹确认</dt><dd>'+stamp(s.retest.bounceAt)+'</dd>');
  }
  $("status").textContent="L"+s.level+" · "+(s===sell?"次级一卖":"本级二买");
 }else{
  plot.jump({...buy,spanFrom:buy.i,spanTo:sell?.at??D.bars.length-1,pairSale:sell});
  $("status").textContent="L"+t.level+" → L"+(t.level-1);
  $("inspect").innerHTML='<h2>本级二买 · 次级一卖</h2><p>竖线标出收盘确认，成交使用下一开盘价。</p><dl>'+
   '<dt>一买低点</dt><dd>'+fmt(buy.retest.anchor)+'</dd><dt>二买低点</dt><dd>'+fmt(buy.price)+'</dd><dt>二买确认</dt><dd>'+stamp(t.at)+'</dd><dt>买入价</dt><dd>'+fmt(t.entry)+'</dd>'+
   '<dt>一卖确认</dt><dd>'+(sell?stamp(sell.at):"待确认")+'</dd><dt>卖出价</dt><dd>'+fmt(t.exit)+'</dd><dt>净收益</dt><dd>'+ratio(t.ret)+'</dd></dl>';
 }
 if(scroll)$("chart").scrollIntoView({block:"center"});
}
function renderCenters(n){
 const zones=D.zones.filter(z=>z.level===n).reverse();
 $("summary").textContent="L"+n+" · "+zones.length+" 个已确认中枢。点击行核对 A、B、C 三段与确认时刻。上下沿固定，延伸只改变右端。";
 table("results",["三段方向","起点","第三段终点","形成确认","实框右端","ZD 下沿","ZG 上沿","段数","状态"],zones,
  z=>[z.direction>0?"上 · 下 · 上":"下 · 上 · 下",openTime(z.i),openTime(z.baseEnd),stamp(z.at),openTime(z.end),fmt(z.zd),fmt(z.zg),z.n,z.state],z=>inspectCenter(z));
 if(zones.length)centerEvents(zones[0]);
}
function centerEvents(z){
 const items=D.events.filter(e=>e.zone===z.i&&e.level===z.level&&e.zd!=null);
 table("trades",["结构事件","事件端点","当时可见","当时实框右端","DD 最低","GG 最高"],items,
  e=>[e.action,openTime(e.i),stamp(e.at),openTime(e.end),fmt(e.dd),fmt(e.gg)],
  e=>plot.jump({i:z.i,at:e.at,zoneBox:{...z,end:e.end,brokenAt:null}}));
}
function inspectCenter(z,scroll=true){
 if(!z.proof)return;
 $("status").textContent="L"+z.level+" · "+z.state;
 $("inspect").innerHTML='<h2>ZD '+fmt(z.zd)+'　ZG '+fmt(z.zg)+'</h2><p>下沿取三段最低价中的最高值，上沿取三段最高价中的最低值。</p><dl>'+
 z.proof.map((s,i)=>'<dt>'+("ABC"[i])+(s.d>0?" ↑":" ↓")+'</dt><dd>'+fmt(s.low)+' – '+fmt(s.high)+'</dd>').join("")+
 '<dt>形成确认</dt><dd>'+stamp(z.at)+'</dd><dt>右端极值</dt><dd>'+openTime(z.end)+'</dd><dt>右端可见</dt><dd>'+stamp(z.confirmedEnd)+'</dd>'+
 (z.brokenAt!=null?'<dt>终止确认</dt><dd>'+stamp(z.brokenAt)+'</dd>':"")+'</dl>';
 plot.jump({i:z.i,at:z.at,zoneBox:z});
 if(tab==="centers")centerEvents(z);
 if(scroll)$("chart").scrollIntoView({block:"center"});
}
