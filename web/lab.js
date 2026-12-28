"use strict";
const plot=new Plot(), names=["笔级","上一级","上二级","上三级"];
const periods={"1m":"1分","3m":"3分","5m":"5分","15m":"15分","30m":"30分","60m":"1时","2h":"2时","4h":"4时","1d":"日","1w":"周","1mo":"月","3mo":"季","1y":"年"};
let D=null, symbol="BTCUSDT",period="60m",tab="adjacent",generation=0,stream,timer,reconnect,lastPush=0;
const scope=()=>Number($("scope").value);
const stamp=i=>D.meta.closedAt[i]?.slice(0,16)??"待确认";
const openTime=i=>D.bars[i]?.t.slice(0,16)??"等待下一根";
const ratio=x=>x==null?"—":'<span class="'+color(x)+'">'+pct(x)+'</span>';
const win=x=>x==null?"—":fmt(x*100,1)+"%";
const side=s=>'<b style="color:'+markColor(s)+'">'+signalTitle(s)+'</b>';
const settings=()=>({symbol,period,n:Number($("window").value),offline:$("mode").value==="offline",frozen:$("mode").value==="frozen",
 fee:Number($("fee").value),slip:Number($("slip").value),exit:$("exit").value,checked:$("recursion").value!=="legacy",
 canonical:["canonical","calibrated"].includes($("recursion").value),calibrated:$("recursion").value==="calibrated",example:$("mode").value==="example"});
async function request(route,body){
 const response=await fetch("/api/lab"+route,{method:"POST",headers:{"Content-Type":"application/json","X-Chan":"1"},body:JSON.stringify(body)});
 const result=await response.json();
 if(!response.ok)throw new Error(result.error||"读取失败");
 return result;
}
function announce(msg=""){$("notice").textContent=msg;$("notice").hidden=!msg}
function mark(id,attr,key){for(const el of $(id).children)el.classList.toggle("selected",el.dataset[attr]===key)}
function connection(message,live=false){$("connection").textContent=message;$("connection").dataset.live=live?"yes":"no"}
function ticker(price,live=true){
 const prior=D.bars.at(live?-1:-2).c,move=price/prior-1;
 $("price").textContent=price.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
 $("change").innerHTML=ratio(move);
}
function preview(bar){
 if(!D.preview){
  D.preview={...D,bars:[...D.bars,bar],macd:[...D.macd,[null,null,0]]};
 }else D.preview.bars[D.bars.length]=bar;
 ticker(bar.c);
 if(plot.data===D)plot.paint();
}
function stop(){
 clearInterval(timer);clearTimeout(reconnect);
 if(stream){stream.onclose=null;stream.close();stream=null}
}
function watch(id){
 const m=D.meta;
 if(m.offline||!m.live){connection(m.example?"买卖图例 · 历史":m.frozen?"报告样本 · 已固定":"本地缓存 · 已收盘");return}
 let polling=false,backoff=2000;
 lastPush=0;
 const long=["3mo","1y"].includes(m.period);
 function connect(){
  if(id!==generation||long)return;
  const socket=stream=new WebSocket("wss://data-stream.binance.vision/ws/"+m.symbol.toLowerCase()+"@kline_"+m.wire+"@+08:00");
  socket.onmessage=e=>{
   if(id!==generation||socket!==stream)return;
   const k=JSON.parse(e.data).k;
   if(!k||k.s!==m.symbol||k.i!==m.wire)return;
   if(k.x||k.t>m.live.start){load(true);return}
   if(k.t!==m.live.start||!(Number(k.c)>0))return;
   const [o,h,l,c,v]=[k.o,k.h,k.l,k.c,k.v].map(Number);
   if(![o,h,l,c,v].every(Number.isFinite)||l<=0||l>Math.min(o,c)||h<Math.max(o,c)||v<0)return;
   backoff=2000;lastPush=Date.now();preview({t:m.live.bar.t,o,h,l,c,v});connection("实时推送 · 当前未收盘",true);
  };
  socket.onclose=()=>{if(id===generation){reconnect=setTimeout(connect,backoff);backoff=Math.min(30000,backoff*2)}};
 }
 connect();
 timer=setInterval(async()=>{
  if(polling||Date.now()-lastPush<8000||document.hidden)return;
  polling=true;
  try{
   const quote=await request("/quote",{symbol:m.symbol,period:m.period});
   if(id!==generation||Date.now()-lastPush<8000)return;
   if(!quote||quote.end!==m.live.end){load(true);return}
   preview(quote.bar);connection("行情轮询 · 当前未收盘",true);
  }catch{if(id===generation)connection("行情中断 · 正在重试")}
  finally{polling=false}
 },5000);
}
let inspected=null;
function inspector(s){
 inspected=s;
 $("status").textContent=s?(s.status||names[s.level]):"";
 if(!s){$("inspect").innerHTML=plot.pair?'<p>当前范围没有本级二买。可点击下方「打开买卖图例」，核对完整交易。</p>':'<p>当前结构层暂无正式买卖点。可切换到笔级或加载更长历史。</p>';return}
 const f=s.force, r=f?.ratios;
 const list=[["极值所在 K 线",openTime(s.i)],[s.status?"首次预警":"收盘确认",stamp(s.at)],
  ["下一根开盘",openTime(s.at+1)]];
 if(s.status)list.push(["预警结果",s.ended==null?"等待中":s.status+" · "+stamp(s.ended)]);
 if(s.zone)list.push(["关联中枢",s.zone.map(v=>fmt(v)).join(" – ")]);
 const peers=labelPeers(s,$("anchor").value==="confirm");
 if(peers.length>1)for(const p of peers)list.push([p.source,p.confirmed.slice(0,16)]);
 if(s.retest)list.push([s.side>0?"一买低点":"一卖高点",fmt(s.retest.anchor)],["一类点时间",openTime(s.retest.first)],["首次反向极值",fmt(s.retest.high)],["含影线回试极值",fmt(s.retest.extreme)]);
 if(s.weak)list.push(["低于一买",'<b style="color:'+weakYellow+'">'+fmt((1-s.price/s.retest.anchor)*100,2)+'%</b>']);
 if(s.parent!=null)list.push(["当时上级方向",s.parent>0?"向上":s.parent<0?"向下":"未明确"]);
 if(f)list.push(["幅度比 / 速度比",fmt(r.move,2)+" / "+fmt(r.speed,2)],["效率比 / 量比",fmt(r.efficiency,2)+" / "+fmt(r.volume,2)],["MACD 面积比",fmt(r.macd,2)]);
 $("inspect").innerHTML="<h2>"+side(s)+" · "+fmt(s.price)+"</h2><p>"+s.reason+"</p><dl>"+list.map(([k,v])=>"<dt>"+k+"</dt><dd>"+v+"</dd>").join("")+"</dl>";
}
function selectEvent(s){
 if(scope()!==s.level&&!(plot.pair&&scope()===s.level+1)){$("scope").value=s.level;showLayer(false)}
 inspector(s);plot.jump(s);
}
function showLayer(reset=true){
 if(!D)return;
 const n=scope();
 plot.pair=tab==="adjacent"&&D.canonical&&n>0;
 plot.showLower=$("lowerZones").checked&&n>0&&D.canonical;
 $("lowerToggle").hidden=!n||!D.canonical;
 overlays.bi=n===0||n===1;overlays.seg=n===1;overlays.high=n>=2;
 overlays.ext=$("extra").checked;overlays.zs=$("z").checked;overlays.tmp=$("warn").checked;
 $("levels").innerHTML=names.map((name,i)=>{
  const zz=D.zones.filter(z=>z.level===i),z=zz.at(-1);
  const count=Math.max(0,D.layers[i].length-1-D.layers[i].filter(p=>p.note==="递归断点").length);
  const role=plot.pair&&i===n?"本级":plot.pair&&i===n-1?"次级":name;
  return '<button class="level '+(n===i?'selected':'')+'" data-index="'+i+'"><b>L'+i+' '+role+'</b><span>'+count+' 段 · '+zz.length+' 中枢</span><span>'+(z?.state||'形成中')+'</span></button>';
 }).join("");
 if(reset){plot.target=null;inspector((["types","early","second"].includes(tab)&&D.signals.findLast(s=>s.level===n&&s.kind==="2"&&s.side>0))||D.signals.findLast(s=>s.level===n&&["1","2","3"].includes(s.kind)))}
 if(reset&&plot.pair)inspector(D.signals.findLast(s=>s.level===n&&s.side>0&&s.kind==="2"));
 plot.paint();renderRows();
}
function table(target,columns,rows,values,click){
 const root=$(target);
 root.innerHTML=rows.length?"<table><thead><tr>"+columns.map(col=>"<th>"+col+"</th>").join("")+"</tr></thead><tbody>"+rows.map((r,i)=>'<tr data-row="'+i+'" tabindex="0">'+values(r).map(v=>"<td>"+v+"</td>").join("")+"</tr>").join("")+"</tbody></table>":'<p class="empty">当前范围还没有符合条件的记录。</p>';
 root.onclick=e=>{
  const tr=e.target.closest("tr[data-row]");if(!tr)return;
  root.querySelector(".active")?.classList.remove("active");tr.classList.add("active");
  click(rows[Number(tr.dataset.row)],e.target);
 };
 root.onkeydown=e=>{if(e.key==="Enter")e.target.click()};
}
function tradeList(row){
 const trades=[...row.trades].reverse();
 if(row.position)trades.unshift(row.position);
 table("trades",["入场信号","收盘决定","开仓时间","买入价","平仓时间","卖出价","退出信号","净收益"],
  trades,t=>[t.signal,stamp(t.at),t.start,fmt(t.entry),t.end||"未平仓",fmt(t.exit),t.trigger||"—",ratio(t.ret)],
  t=>{const s=[...D.signals,...D.warnings,...D.reference].find(a=>!a.level&&a.at===t.at&&a.label===t.signal);
   if(s){selectEvent(s);$("chart").scrollIntoView({block:"center"})}});
 $("trades").insertAdjacentHTML("afterbegin","<h2>"+row.id+" · "+row.name+"　交易明细</h2>");
}
function renderRows(){
 if(!D)return;
 $("trades").innerHTML="";$("testControls").hidden=!["adjacent","types","early","second","compare","entry"].includes(tab);
 $("pairReport").hidden=tab!=="adjacent"||(!D.hasPairReport&&!D.calibrated);
 $("pairReport").href=D.calibrated?"/calibration.html":"/adjacent-report.html";
 $("example").hidden=tab!=="adjacent";
 $("childTools").hidden=tab!=="early";
 $("nestedReport").hidden=!D.hasNestedReport||!["types","early"].includes(tab);
 $("exit").parentElement.hidden=tab!=="compare";
 $("contrast").innerHTML="";
 const n=scope(),w=D.warningStats;
 if(tab==="adjacent"){renderAdjacent(n);return}
 if(tab==="centers"&&D.canonical){renderCenters(n);return}
 if(tab==="types"||tab==="early"){renderNested(tab);return}
 if(tab==="second"){renderSecond();return}
 if(tab==="entry"){renderEntry();return}
 if(tab==="links"){renderLinks();return}
 if(tab==="compare"){
  $("summary").textContent="笔级入场 · "+D.fee+" bp 费用 / "+D.slip+" bp 滑点 · 退出按"+$("exit").querySelector('[value="'+D.exit+'"]').textContent+" · 点击策略查看交易明细";
  table("results",["策略","触发次数","已平仓","胜率","累计净盈利率","平均每笔","期末状态"],D.strategies,
   r=>[r.id+"　"+r.name,r.raw,r.count,win(r.win),ratio(r.total),ratio(r.avg),r.position?"持有":"空仓"],tradeList);
 }else if(tab==="signals"){
  $("summary").textContent=names[n]+" · 点击记录定位极值和确认位置。黄色二买低于对应一买，只供观察。下表另列按影线规则排除的候选。";
  table("results",["信号","极值价格","极值所在 K 线","收盘确认","下一根开盘","判断依据"],[...D.signals,...(D.weakBuys||[])].filter(s=>s.level===n).sort((a,b)=>b.at-a.at),
   s=>[side(s),fmt(s.price),openTime(s.i),stamp(s.at),openTime(s.at+1),s.reason],selectEvent);
  if(D.calibrated)table("trades",["排除候选","极值位置","锁定时间","未入选原因"],D.review.filter(s=>s.level===n).reverse(),
   s=>[(s.kind==="2"?"二":"三")+(s.side>0?"买":"卖")+"候选",openTime(s.i),stamp(s.at),s.why],
   s=>{plot.jump(s);$("status").textContent="排除候选";$("inspect").textContent=s.why+"，未作为正式信号。"});
 }else if(tab==="warnings"){
  showPrecision();
  const upgrades=new Map(D.second.firm.map(w=>[w.source,w.at]));
  $("summary").textContent="笔级共 "+w.total+" 次 · 锁定端点 "+w.confirmed+" 次 · 撤销 "+w.cancelled+" 次 · 已结束预警撤销率 "+win(w.cancelledRate)+" · 确认平均提前 "+fmt(w.lead,1)+" 根";
  table("results",["预警","极值","首次预警","加强时刻","结果","结果时间","趋势条件","反向推动"],[...D.warnings].reverse(),
   s=>[side(s),fmt(s.price),stamp(s.at),upgrades.has(s.at)?stamp(upgrades.get(s.at)):"—",s.status,s.ended==null?"—":stamp(s.ended),s.trend?"满足":"未满足",win(s.force.reverse)],selectEvent);
 }else{
  $("summary").textContent=names[n]+" · 按实际可见时间记录中枢的形成、延伸与离开";
  table("results",["结构事件","中枢起始","发生位置","收盘可见","趋势"],D.events.filter(e=>e.level===n).reverse(),
   e=>[e.action,openTime(e.zone),openTime(e.i),stamp(e.at),e.trend===1?"向上":e.trend<0?"向下":"未明确"],
   e=>plot.jump({...e,i:e.zone,zoneBox:D.zones.find(z=>z.level===e.level&&z.i===e.zone)}));
 }
}
async function load(append=false,subFetch=false){
 const id=++generation;stop();announce();
 const opts=append?{...D.options,first:D.meta.first}:settings();
 if(!append){$("contrast").innerHTML="";D=null}
 if(!append){$("wait").hidden=false;$("wait").textContent="正在读取币安现货数据…";$("inspect").textContent="";$("levels").textContent="";$("results").textContent="";$("summary").textContent="";$("trades").textContent="";$("coverage").textContent="";$("price").textContent="—";$("change").textContent="";$("revision").textContent="";$("pair").textContent=symbol.slice(0,3)+" / USDT"}
 connection("正在读取");$("download").disabled=true;
 try{
  if(subFetch){$("wait").textContent="正在补取回调内部的一分钟行情…";$("childTools").hidden=true}
  const data=await request("",{...opts,subFetch});
  if(id!==generation)return;
  if(!data.second)throw new Error("旧服务尚未加载二买模块，请双击启动缠图2.0.cmd");
  D=data;D.options=opts;
  const m=D.meta;
  if(m.live)preview(m.live.bar);else ticker(D.bars.at(-1).c,false);
  plot.load(D,!append);showLayer();
  if(m.example&&plot.pair&&!append&&D.adjacent[scope()-1].trades.length)showPair(D.adjacent[scope()-1].trades[0],false);
  if(m.example&&tab==="centers"&&!append&&D.canonical){
   const z=D.zones.filter(z=>z.level===scope()).at(-2);if(z)inspectCenter(z,false)
  }
  $("coverage").textContent=periods[m.period]+" · "+D.bars.length.toLocaleString()+" 根已收盘 · "+openTime(0)+" 至 "+stamp(D.bars.length-1);
  $("revision").textContent="样本 "+D.revision;
  if(m.gap)announce("历史行情存在时间缺口，已截取 "+m.gap+" 起的连续区间。");
  else if(m.offline&&D.bars.length<opts.n)announce("本地仅有 "+D.bars.length+" 根连续已收盘 K 线，已按实际数量计算。");
  $("wait").hidden=true;$("download").disabled=false;
  watch(id);
 }catch(err){
  if(id!==generation)return;
  connection("读取失败");announce(err.message+"。请刷新重试，或选择本地缓存。");
  if(append){reconnect=setTimeout(()=>load(true),15000)}
  else{D=null;plot.data=null;plot.paint();$("wait").textContent="暂无行情，等待重新加载";$("legend").textContent="";$("range").textContent=""}
 }
}
$("periods").innerHTML=Object.entries(periods).map(([k,v])=>'<button data-p="'+k+'">'+v+'</button>').join("");
function refresh(){
 const fixed=$("mode").value==="frozen",example=$("mode").value==="example";
 if(example)period="1m";
 $("window").disabled=fixed||example;
 for(const b of $("periods").children)b.disabled=example?b.dataset.p!=="1m":fixed&&!["15m","60m","4h","1d"].includes(b.dataset.p);
 if(fixed&&$("periods").querySelector('[data-p="'+period+'"]').disabled)period="4h";
 mark("periods","p",period);mark("symbols","code",symbol);load();
}
$("periods").onclick=e=>{if(e.target.dataset.p){period=e.target.dataset.p;refresh()}};
$("symbols").onclick=e=>{if(e.target.dataset.code){symbol=e.target.dataset.code;refresh()}};
$("levels").onclick=e=>{const btn=e.target.closest("button");if(btn){$("scope").value=btn.dataset.index;showLayer()}};
document.querySelector(".tabs").onclick=e=>{if(e.target.dataset.tab){tab=e.target.dataset.tab;
 for(const b of document.querySelectorAll("[data-tab]"))b.classList.toggle("selected",b.dataset.tab===tab);
 if(tab==="adjacent"&&!scope())$("scope").value=1;
 if(["types","early","second","entry","compare","warnings"].includes(tab))$("scope").value=0;
 showLayer()}};
$("example").onclick=()=>{$("mode").value="example";$("scope").value=1;if(!D?.canonical)$("recursion").value="calibrated";refresh()};
$("refresh").onclick=refresh;$("window").onchange=refresh;$("mode").onchange=refresh;$("recursion").onchange=refresh;
$("runTest").onclick=refresh;
$("subFetch").onclick=()=>load(false,true);
$("showAlerts").onclick=()=>{if(D?.nested?.available)nestedAlerts()};
$("scope").onchange=()=>showLayer();
for(const k of ["extra","z","warn","lowerZones"])$(k).onchange=()=>showLayer(false);
$("anchor").onchange=()=>{
 showLayer(false);
 if(D&&inspected?.peers?.length&&(!plot.target||plot.target===inspected))inspector(inspected)
};
$("home").onclick=()=>plot.reset();
$("download").onclick=()=>{
 if(!D)return;
 const m=D.meta;
 const result={symbol:m.symbol,period:m.period,first:openTime(0),end:stamp(D.bars.length-1),timezone:"UTC+8",revision:D.revision,settings:D.options,warningStats:D.warningStats,strategies:D.strategies};
 result.second=D.second;result.promotions=D.promotions;result.entry=D.entry;result.nested=D.nested;
 result.adjacent=D.adjacent;result.centers=D.zones;result.signals=D.signals;result.weakBuys=D.weakBuys;result.review=D.review;
 const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:"application/json"}));
 const a=document.createElement("a");a.href=url;a.download=[m.symbol,m.period,D.revision].join("-")+".json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
window.addEventListener("pagehide",()=>{generation++;stop()});
window.addEventListener("pageshow",e=>{if(e.persisted)refresh()});
const q=new URLSearchParams(location.search);
if(q.get("symbol")==="ETHUSDT")symbol="ETHUSDT";
if(Object.hasOwn(periods,q.get("period")))period=q.get("period");
if(q.has("offline"))$("mode").value="offline";
if(q.has("frozen"))$("mode").value="frozen";
if(q.has("example"))$("mode").value="example";
if(q.has("types"))document.querySelector('[data-tab="types"]').click();
if(q.has("centers"))document.querySelector('[data-tab="centers"]').click();
if(q.has("checked"))$("recursion").value="checked";
if(q.has("classic"))$("recursion").value="canonical";
if(q.has("signals")){$("scope").value=0;document.querySelector('[data-tab="signals"]').click()}
if(q.get("exit")==="reverse"){$("exit").value="reverse";document.querySelector('[data-tab="compare"]').click()}
if(q.has("legacy"))$("recursion").value="legacy";
if(q.has("entry"))document.querySelector('[data-tab="entry"]').click();
if(q.has("early"))document.querySelector('[data-tab="early"]').click();
refresh();
