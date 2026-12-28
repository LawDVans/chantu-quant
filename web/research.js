"use strict";
$("kind").innerHTML=opt(baseKinds,"标准三类")+opt(moreKinds,"扩展信号")+opt("*","全部信号")+opts(kinds);
$("scanPeriod").innerHTML=opt("","各自基础周期")+opts(periods);
$("entry").innerHTML=$("exit").innerHTML=opt(baseKinds,"标准三类")+opt("1,2","一、二类")+opt("2,3","二、三类")+opt(allKinds,"全部信号")+opts(kinds);
$("scanlevel").innerHTML=$("testlevel").innerHTML=opts(layers)+opt("-1","所有层级");
const heads=["名称","代码","市场","周期","级别","信号","极值价","极值时间","确认时间","确认交易日","距末根","行情截至"];
const scanRow=r=>[r.item.name,r.item.code,r.item.market,periods[r.period],layers[r.hit.level],r.hit.label,fmt(r.hit.price),r.hit.turn,r.hit.date,r.hit.tradingDay,r.hit.age,r.last];
let scanning=false;
$("goScan").onclick=async()=>{
 if(scanning){scanning=false;$("goScan").disabled=true;$("goScan").textContent="正在停止";return}
 const u=$("universe").value,period=$("scanPeriod").value;
 if(!u||u===cryptoMarket||u==="star"){
  try{await loadSpots()}catch(e){if(u===cryptoMarket)return toast(e.message);toast("币安目录暂不可用")}
 }
 const pool=items.filter(i=>u==="local"?i.provider==="file":u==="star"?favorites.includes(i.id):marketMatch(i,u));
 const ids=pool.filter(i=>(i.provider!=="hithink"||i.n>=2)&&(!period||possible(i,period))).map(i=>i.id);
 if(!ids.length)return toast("当前范围没有符合周期条件的品种");
 let filter={level:+$("scanlevel").value,group:$("kind").value,side:$("side").value,age:+$("age").value};
 if(!Number.isInteger(filter.age)||filter.age<1||filter.age>60000)return toast("请设置 1 至 60000 之间的整数");
 scanResults=[];let errors=[],count=0;
 scanning=true;$("goScan").textContent="停止扫描";$("scanRows").innerHTML="";
 try{
  for(let i=0;i<ids.length&&scanning;i+=10){
   const data=await api("scan",{ids:ids.slice(i,i+10),period,filter});
   if(!scanning)break;
   for(const r of data){count++;if(r.error)errors.push(r.id+" · "+r.error);else if(r.hit)scanResults.push(r)}
   scanResults.sort((a,b)=>b.hit.date.localeCompare(a.hit.date));
   $("scanInfo").innerHTML='<p>已检查 '+count+' / '+ids.length+'　匹配 '+scanResults.length+'　读取失败 '+errors.length+(ids.length<pool.length?'　周期不兼容或日线不足 '+(pool.length-ids.length):"")+'</p>'+(errors.length?'<details><summary>查看失败原因</summary>'+errors.map(esc).join("<br>")+'</details>':"");
   $("scanRows").innerHTML=table(heads,scanResults.map((r,n)=>tr(scanRow(r).map((k,j)=>j===5?'<span class="'+color(r.hit.side)+'">'+esc(k)+'</span>':esc(k)),'data-id="'+n+'"')))
  }
 }catch(e){toast(e.message)}
 finally{scanning=false;$("goScan").disabled=false;$("goScan").textContent="开始扫描"}
};
$("scanRows").onclick=async e=>{
 const row=e.target.closest("tr[data-id]");if(!row)return;
 const r=scanResults[+row.dataset.id];navigate("view");await show(r.item.id,r.period,false,r.hit)
};
$("scanExport").onclick=()=>scanResults.length?csv("信号筛选",[heads,...scanResults.map(scanRow)]):toast("暂无匹配结果");
let testRevision=0;
function syncTest(){
 const allowed=backtestable(D);
 $("run").disabled=!allowed;
 $("tradeExport").disabled=!test||!allowed;
 for(const button of $("pairs").querySelectorAll("button"))button.classList.toggle("active",allowed&&button.dataset.pair===D.item.code);
 if(!allowed){
  $("testTitle").textContent="选择 BTC 或 ETH 开始回测";
  $("performance").innerHTML='<div class="empty">当前行情仅供看盘和信号筛选。回测范围为币安 BTCUSDT、ETHUSDT 现货。</div>'
 }
}
$("pairs").onclick=async e=>{
 const code=e.target.dataset.pair;if(!code)return;
 await changeMarket(cryptoMarket,"web-"+code,"60m");syncTest()
};
function clearTest(){
 testRevision++;
 test=null;$("performance").innerHTML='<div class="empty">请运行回测。仅使用选定规则下的确认信号。</div>';syncTest()
}
document.querySelector("#test .toolbar").onchange=clearTest;
const columns=["买入信号","确认时间","开仓时间","开仓交易日","买入价","卖出信号","确认时间","平仓时间","平仓交易日","卖出价","持有根数","净收益"];
const tradeRow=t=>[layers[t.level]+t.signal,t.confirmed,t.start,t.startDay,fmt(t.entry),t.trigger,t.sellAt,t.end,t.endDay,fmt(t.exit),t.hold,pct(t.ret)];
$("tradeExport").onclick=()=>test?csv(D.item.code+"-回测",[columns,...test.trades.map(tradeRow)]):toast("请先回测");
$("run").onclick=async()=>{
 if(!backtestable(D))return toast("仅开放 BTC 和 ETH 现货回测");
 if(!$("wait").hidden)return toast("正在读取行情，请加载完成后再运行回测");
 const strategy=Object.fromEntries(["level","fee","slip","size","stop"].map(k=>[k,+(k==="level"?$("testlevel"):$(k)).value]));
 for(let k of ["entry","exit"])strategy[k]=$(k).value.split(",");
 $("run").disabled=true;
 try{
  const snapshot=D,rev=testRevision;
  const t=await api("analyze",{id:D.item.id,period:D.period,strategy,revision:D.revision});
  if(snapshot!==D||rev!==testRevision)return;
  test=t;
  const metrics=[["策略收益",pct(t.total),color(t.total)],["买入持有",pct(t.benchmark)],["年化收益",pct(t.annual)],["最大回撤",pct(t.dd),"dn"],["夏普比率",fmt(t.sharpe,2)],["平仓笔数",t.count],["胜率",pct(t.win)],["盈亏比",fmt(t.ratio,2)],["均持 K 线",fmt(t.hold,1)],["连亏笔数",t.worst]];
  $("performance").innerHTML='<div class="stats">'+metrics.map(([k,v,c])=>'<div class="'+(c||'')+'"><small>'+k+'</small><b>'+v+'</b></div>').join("")+'</div><p class="padded">覆盖 '+t.tradingDays+' 个交易日　　 <span style="color:var(--cyan)">━　策略净值</span>　　 <span style="color:#849bc8">━　买入持有</span>　　 '+(t.position?"未平仓 · "+t.position.start+" "+t.position.signal:"末期空仓")+'</p><canvas id="equity"></canvas>'+
  '<p class="padded">按实际开仓信号分组 · 胜率和盈亏比仅含平仓交易。少于 90 天不年化，少于 30 个收益观测不计算夏普。</p>'+
  table(["买点","平仓笔数","平均净收益","胜率","盈亏比"],Object.entries(t.groups).map(([k,v])=>tr([kinds[k],v.count,pct(v.avg),pct(v.win),fmt(v.ratio,2)])))+
  '<p class="padded">成交明细 · 价格已计滑点，净收益已扣双边费用</p>'+table(columns,t.trades.map(t=>tr(tradeRow(t))));
  drawEquity()
 }catch(e){toast(e.message)}finally{syncTest()}
};
function drawEquity(){
 if(!test||!$("equity"))return;
 const [c,w,h]=fit($("equity")),data=test.curve;
 if(w<50)return;
 const high=Math.max(...data.map(p=>Math.max(p[0],p[1]))),low=Math.min(...data.map(p=>Math.min(p[0],p[1])));
 const y=p=>h-28-(h-46)*(p-low)/(high-low||1),x=i=>20+i/(data.length-1)*(w-100);
 for(let i=0;i<5;i++){let v=low+(high-low)*i/4;line(c,20,y(v),w-66,y(v),"#26303e");label(c,fmt(v,3),w-57,y(v))}
 for(let k of [1,0]){c.beginPath();data.forEach((r,i)=>c.lineTo(x(i),y(r[k])));c.lineWidth=k?1.3:2;c.strokeStyle=k?"#7992bf":teal;c.stroke()}
 for(let i=0;i<Math.min(7,data.length);i++){let j=Math.round((data.length-1)*i/(Math.min(7,data.length)-1));label(c,D.bars[Math.min(j,D.bars.length-1)].t.slice(0,10),x(j),h-11,muted,i?"center":"left")}
}
window.addEventListener("resize",drawEquity);
async function start(){
 try{
  await catalog();
  const stored=load("market",null),m=stored!==null&&[...$("market").options].some(o=>o.value===stored)?stored:
   items.some(i=>i.provider==="hithink"&&usable(i))?"A股":cryptoMarket;
  await changeMarket(m)
 }catch(err){toast(err.message);$("name").textContent="行情加载失败"}
}
start();
