"use strict";
const icons={sliders:'M4 6h6m4 0h6M4 18h10m4 0h2M10 3v6m8 6v6M4 12h2m4 0h10M6 9v6',plus:'M12 4v16M4 12h16',minus:'M4 12h16',search:'M20 20l-5-5M17 10A7 7 0 1 1 3 10a7 7 0 1 1 14 0',bell:'M4 17h16c-3-3-2-5-3-9a5 5 0 0 0-10 0c-1 4 0 6-3 9M10 20q2 2 4 0',refresh:'M20 10a8 8 0 1 0 0 5M20 4v6h-6',expand:'M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5',focus:'M4 12h4m8 0h4M12 4v4m0 8v4M19 12a7 7 0 1 0-14 0 7 7 0 1 0 14 0',list:'M4 6h16M4 12h16M4 18h16',down:'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4'};
document.querySelectorAll("i[data-icon]").forEach(i=>i.innerHTML='<svg viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="'+icons[i.dataset.icon]+'"/></svg>');
const periods={"1m":"1分","3m":"3分","5m":"5分","15m":"15分","30m":"30分","60m":"1小时","2h":"2小时","4h":"4小时","1d":"日线","1w":"周线","1mo":"月线","3mo":"季线","1y":"年线"};
const kinds={"1":"一类","2":"二类","3":"三类",L1:"类一",L2:"类二",L3:"类三",P:"盘整背驰",T:"小转大候选",R:"共振",Z:"中枢震荡"};
const baseKinds="1,2,3",moreKinds="L1,L2,L3,P,T,R,Z",allKinds=baseKinds+","+moreKinds;
const esc=s=>String(s).replace(/[<>"'&]/g,x=>({"<":"&lt;",">":"&gt;","&":"&amp;",'"':"&quot;","'":"&#39;"}[x]));
const opt=(v,t)=>'<option value="'+esc(v)+'">'+esc(t)+'</option>';
const opts=o=>Object.entries(o).map(([k,v])=>opt(k,v)).join("");
const load=(key,fallback)=>JSON.parse(localStorage.getItem("chan."+key)??"null")??fallback;
const save=(key,value)=>localStorage.setItem("chan."+key,JSON.stringify(value));
let items=[],D=null,quotes={},focusOnly=false,request=0,filter="all",timer=null,logs=load("logs",[]),scanResults=[],test=null,page="view";
let favorites=load("favorites",[]),rules=load("rules",{mode:"strict",power:"macd",threshold:1,enhanced:false});
let notice;
function toast(msg){$("toast").hidden=false;$("toast").textContent=msg;clearTimeout(notice);notice=setTimeout(()=>$("toast").hidden=true,5000)}
async function api(path,body={}){
 const res=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-Chan":"1"},body:JSON.stringify(body)});
 if(!res.ok){let obj=await res.json().catch(()=>({}));throw Error(obj.error||"无法连接本地服务")}
 return res.json()
}
function csv(name,rows){
 let content=rows.map(r=>r.map(v=>{let s=String(v??"");if(typeof v==="string"&&/^\s*[=+\-@]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}).join(",")).join("\r\n");
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob(["\ufeff"+content],{type:"text/csv;charset=utf-8;"}));a.download=name+".csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
function table(heads,rows){return '<table><thead><tr>'+heads.map(t=>'<th>'+t+'</th>').join("")+'</tr></thead><tbody>'+rows.join("")+'</tbody></table>'}
function tr(cols,data=""){return '<tr '+data+'>'+cols.map(v=>'<td>'+v+'</td>').join("")+'</tr>'}
const chart=new Plot();
$("anchor").value=load("anchor","extreme");
$("anchor").onchange=()=>{save("anchor",$("anchor").value);chart.paint()};
overlays=load("overlays",overlays);
function drawTools(){
 $("overlays").innerHTML=Object.entries(overlayDefs).map(([key,[s,col]])=>'<button data-draw="'+key+'" class="'+(overlays[key]?'active':'')+'" style="--color:'+col+'">'+s+'</button>').join("")
}
drawTools();
$("overlays").onclick=e=>{const k=e.target.dataset.draw;if(k){overlays[k]=!overlays[k];save("overlays",overlays);drawTools();chart.paint()}};
$("plus").onclick=()=>chart.zoom(.8);$("minus").onclick=()=>chart.zoom(1.25);$("reset").onclick=()=>chart.reset();
$("expand").onclick=()=>$("view").classList.toggle("focus");
$("choose").onclick=()=>document.querySelector("aside").classList.toggle("show");
document.addEventListener("click",e=>{if(!e.target.closest("aside,#choose"))document.querySelector("aside").classList.remove("show")});
document.addEventListener("keydown",e=>{if(e.key==="Escape"){$("view").classList.remove("focus");document.querySelector("aside").classList.remove("show")}});
function activate(container,el){document.querySelectorAll(container+" button").forEach(b=>b.classList.toggle("active",b===el))}
$("osc").onclick=e=>{if(e.target.dataset.type){chart.osc=e.target.dataset.type;activate("#osc",e.target);chart.paint()}};
$("scope").innerHTML=opts(layers);$("scope").onchange=()=>{chart.target=null;renderInfo();chart.paint()};
$("filters").onclick=e=>{if(e.target.dataset.kind){filter=e.target.dataset.kind;activate("#filters",e.target);events()}};
function spark(q){
 const arr=q.line,min=Math.min(...arr),max=Math.max(...arr),pts=arr.map((p,i)=>i*42/(arr.length-1)+','+(21-(p-min)/(max-min||1)*19)).join(" ");
 return '<svg viewBox="0 0 44 24"><polyline points="'+pts+'" stroke="'+(q.close>=q.prior?up:dn)+'" fill="none" stroke-width="1.5"/></svg>'
}
let visibleLimit=100;
function marketMatch(i,m){return m==="bitget"?i.provider?.startsWith("bitget-"):m==="ashare"?i.provider==="hithink":!m||i.market===m}
function symbols(more=false){
 if(more!==true)visibleLimit=100;
 let m=$("market").value,text=$("find").value.trim().toLowerCase();
 const list=items.filter(i=>marketMatch(i,m)&&(!focusOnly||favorites.includes(i.id))&&(i.code+" "+i.name).toLowerCase().includes(text));
 $("cnt").textContent=list.length;
 $("symbols").innerHTML=list.slice(0,visibleLimit).map(i=>{
  let q=i.provider==="hithink"&&i.n>1?{close:i.close,prior:i.prior,t:i.last}:quotes[i.id],delta=q?.prior?q.close/q.prior-1:null;
  return '<button title="'+esc(i.source+" · "+periods[i.base]+" · "+(q?.t||"点击查看"))+'" data-id="'+esc(i.id)+'" class="symbol '+(D?.item.id===i.id?'current':'')+'"><span><b>'+(favorites.includes(i.id)?'<em class="gold">★ </em>':'')+esc(i.name)+'</b><small>'+esc(i.code===i.name?i.market:i.code)+' · '+periods[i.base]+'</small></span>'+(q?(q.line?spark(q):"")+'<span class="'+color(delta)+'">'+fmt(q.close)+'<small>'+pct(delta)+'</small></span>':'<small>'+esc(i.provider==="hithink"?(i.n?"仅 1 根":"暂无行情"):i.market)+'</small>')+'</button>'
 }).join("")||'<div class="empty">没有匹配品种</div>';
 if(list.length>visibleLimit)$("symbols").insertAdjacentHTML("beforeend",'<button class="wide" id="moreSymbols">再显示 100 只</button>');
}
async function catalog(){
 const previous=$("market").value;
 items=await api("list");
 function rank(i){return favorites.includes(i.id)?-2:i.preset?0:i.id==="demo"?1:-1}
 items.sort((a,b)=>rank(a)-rank(b));
 const hasA=items.some(i=>i.provider==="hithink");
 const markets=opt("","全部市场")+(hasA?opt("ashare","同花顺 A 股"):"")+opt("bitget","Bitget 实时")+[...new Set(items.map(i=>i.market))].map(m=>opt(m,m)).join("");
 $("market").innerHTML=markets;
 $("market").value=hasA?(previous||"ashare"):previous;
 $("universe").innerHTML=opt("star","我的自选")+opt("local","导入文件")+markets;
 $("universe").value=favorites.some(f=>items.some(i=>i.id===f))?"star":hasA?"ashare":"A股";
 symbols();
 const local=items.filter(i=>!i.id.startsWith("web-")&&i.provider!=="hithink");
 for(let i=0;i<local.length;i+=35)api("quotes",{ids:local.slice(i,i+35).map(v=>v.id)}).then(q=>{Object.assign(quotes,q);symbols()}).catch(()=>{});
}
$("market").onchange=symbols;$("find").oninput=symbols;
$("symbols").onclick=e=>{if(e.target.id==="moreSymbols"){visibleLimit+=100;symbols(true);return}let b=e.target.closest("button");if(b){const chosen=items.find(i=>i.id===b.dataset.id);if(chosen.provider==="hithink"&&chosen.n<2)return toast("该股不足两根日线，暂时无法分析");let pref=D?.timeline?"time":D?.period;show(chosen.id,pref&&possible(chosen,pref)?pref:chosen.base);document.querySelector("aside").classList.remove("show")}};
$("star").onclick=()=>{focusOnly=!focusOnly;$("star").classList.toggle("active",focusOnly);symbols()};
$("favorite").onclick=()=>{if(!D)return;let id=D.item.id;favorites=favorites.includes(id)?favorites.filter(v=>v!==id):[...favorites,id];save("favorites",favorites);renderHeader();symbols()};
$("refreshList").onclick=()=>catalog().catch(e=>toast(e.message));
$("reload").onclick=()=>D?show(D.item.id,D.period,true):start();
$("periods").onclick=e=>{if(e.target.dataset.p&&D){if(e.target.getAttribute("aria-disabled")==="true"){toast(D.item.provider?.startsWith("ht-")||D.item.provider==="hithink"?"同花顺公开接口没有分钟线。请另选分钟行情源。":"此文件没有更细周期，请导入 1 分钟行情或选择在线品种");return}show(D.item.id,e.target.dataset.p)}};
function possible(item,p){
 if(item.provider==="hithink"||item.provider?.startsWith("ht-"))return ["1d","1w","1mo","3mo","1y"].includes(p);
 if(item.id.startsWith("web-"))return true;
 let base=item.base;
 if(p==="time")return base==="1m";
 let keys=Object.keys(periods);if(keys.indexOf(base)>keys.indexOf(p))return false;
 if(base==="1w"&&p!==base)return false;
 if(base==="3m"&&p==="5m")return false;
 return true
}
function renderHeader(priceOnly=false){
 let i=D.item,b=D.live?.bar||D.bars.at(-1),a=D.bars.at(D.live?-1:-2);
 $("board").classList.toggle("timeline",D.timeline);
 $("timeGuide").hidden=$("timeCaption").hidden=!D.timeline;
 $("osc").hidden=$("overlays").hidden=D.timeline;
 for(const id of ["plus","minus","reset"])$(id).hidden=D.timeline;
 if(D.timeline){b=D.session.quote;a={c:D.session.previous}}
 let diff=b.c-a.c;
 $("favorite").textContent=favorites.includes(i.id)?"★":"☆";$("favorite").className=favorites.includes(i.id)?"gold":"";
 $("name").textContent=i.name;$("code").textContent=i.code+" · "+i.market;
 $("price").className=color(diff);$("price").innerHTML="<b>"+fmt(b.c)+"</b><span>"+(diff>0?"+":"")+fmt(diff,Math.abs(b.c)<2?5:2)+"　"+pct(a.c?diff/a.c:null)+"</span>";
 $("quotes").innerHTML=[["开盘",fmt(b.o)],["最高",fmt(b.h)],["最低",fmt(b.l)],["成交量",vol(b.v)]].map(v=>"<div><small>"+v[0]+"</small>"+v[1]+"</div>").join("");
 if(priceOnly)return;
 $("periods").innerHTML=Object.entries({time:"分时",...periods}).map(([p,v])=>'<button class="'+(p===(D.timeline?"time":D.period)?'active':'')+'" data-p="'+p+'" '+(possible(i,p)?'':'aria-disabled="true" title="需要更小周期的原始文件"')+'>'+v+'</button>').join("");
 $("source").textContent=(i.id.startsWith("web-")?"":i.source+" · ")+D.note+" · "+(D.live?"未收盘 ":"截至 ")+b.t;
 $("total").textContent=({strict:"严格笔",raw:"新笔近似",fast:"宽松笔"}[D.mode])+(rules.enhanced?" · 增强":"")+" · "+D.bars.length+(D.live?" 根已收盘":" 根 K 线");
 $("hoursButton").hidden=!!D.live;
 $("auto").title=D.live?"行情自动更新，启用监控后记录已收盘 K 线的信号变化":"每 60 秒检查当前品种，网页打开时有效";
 $("hoursButton").title=D.hours.name+" · "+D.hours.windows+" · 时段内缺口 "+D.hours.gaps;
 $("hoursButton").classList.toggle("hasGaps",D.hours.gaps>0);
 if(D.hours.intraday&&D.hours.overnight)$("source").textContent+=" · 交易日 "+D.bars.at(-1).tradingDay;
 $("testTitle").textContent=i.name+"  "+i.code+"  /  "+periods[D.period]+"  /  "+D.bars[0].t+" — "+D.bars.at(-1).t;
 if(i.base===D.period&&!D.timeline)quotes[i.id]={close:b.c,prior:a.c,t:b.t,line:D.bars.slice(-22).map(k=>k.c)}
}
function renderInfo(){
 if(!D)return;
 const level=+$("scope").value,z=D.zones.filter(z=>z.level===level),last=z.at(-1),pts=D.layers[level];
 $("structure").innerHTML='<div class="row space"><span style="color:var(--cyan)">'+(last?(last.brokenAt?last.state+" · 已离开":last.trend>0?"上升结构":last.trend<0?"下降结构":"中枢震荡"):"结构形成中")+'</span><small>全区间</small></div><div class="metric">'+[["笔",D.layers[0].length-1],["线段",D.layers[1].length-1],["中枢",z.length]].map(([t,v])=>'<div><small>'+t+'</small><b>'+Math.max(0,v)+'</b></div>').join("")+'</div>'+(last?'<div class="bound"><div class="row space">最近'+layers[level]+'中枢 · '+last.state+'<b>'+last.n+' 段</b></div><div class="row space"><span>ZG　<b>'+fmt(last.zg)+'</b></span><span>ZD　<b>'+fmt(last.zd)+'</b></span></div><div class="row space"><span>GG　<b>'+fmt(last.gg)+'</b></span><span>DD　<b>'+fmt(last.dd)+'</b></span></div></div>':'<small>当前层级暂无已确认中枢</small>');
 $("frames").innerHTML=[{...D.summary,period:D.period},...D.higher].map(f=>'<button data-period="'+f.period+'" class="row" title="切换至'+periods[f.period]+' · 末根 '+f.last+' · 最近三类信号 '+(f.recent?.when||'暂无')+'"><span>'+periods[f.period]+'</span><span>'+f.trend+'</span><span class="'+(f.recent?color(f.recent.side):'')+'">'+(f.recent?.label||'—')+'</span></button>').join("");
 events()
}
$("frames").onclick=e=>{const b=e.target.closest("[data-period]");if(b&&D)show(D.item.id,b.dataset.period)};
function selectEvent(s){
 if(filter==="note"||filter==="base"&&!baseKinds.split(",").includes(s.kind)||filter==="more"&&!moreKinds.split(",").includes(s.kind)){
  filter="all";activate("#filters",$("filters").firstElementChild)
 }
 chart.jump(s);events();$("events").querySelector(".active")?.scrollIntoView({block:"nearest"})
}
function events(){
 if(!D)return;const el=$("events");
 if(filter==="note"){el.innerHTML=logs.map(l=>'<div class="event"><small>'+esc(l.time)+'</small><div>'+esc(l.msg)+'</div></div>').join("")||'<p>开启监控后记录当前品种的信号变化。</p>';return}
 const ss=D.signals.concat(D.candidates).reverse().filter(s=>s.level===+$("scope").value&&(filter==="all"||((filter==="base"?baseKinds:moreKinds).split(",").includes(s.kind))));
 el.innerHTML=ss.map((s,i)=>{
  const picked=s===chart.target||(!chart.target&&!i),t=D.candidates.includes(s);
  return '<button class="event '+(picked?'active':'')+'" data-j="'+i+'"><div class="row space"><span class="badge '+color(s.side)+'">'+s.label+'</span><b>'+fmt(s.price)+'</b><small>'+(t?'候选':s.pass?'已确认':'已过滤')+'</small></div><small>'+(t?'观察 ':'确认 ')+dateShort(D.bars[s.at].t)+(D.bars[s.at].tradingDay!==D.bars[s.at].t.slice(0,10)?" · 交易日 "+D.bars[s.at].tradingDay:"")+'</small>'+(picked?'<p>极值 '+D.bars[s.i].t+'<br>'+s.reason+(s.zone?'<br>中枢 '+fmt(s.zone[0])+' – '+fmt(s.zone[1]):'')+'</p>':'')+'</button>'
 }).join("")||'<div class="empty">此级别暂无匹配信号</div>';
 el.onclick=e=>{let b=e.target.closest("button");if(b)selectEvent(ss[b.dataset.j])};
}
function monitor(old,fresh){
 const key=(s,d)=>[d.bars[s.i].t,s.side,s.kind,s.level].join("/");
 const oldFixed=new Set(old.signals.map(s=>key(s,old))),newAll=new Set([...fresh.signals,...fresh.candidates].map(s=>key(s,fresh)));
 const notices=[];
 for(const s of fresh.signals)if(fresh.bars[s.at].t>old.bars.at(-1).t&&!oldFixed.has(key(s,fresh))&&s.pass)notices.push(layers[s.level]+s.label+" 确认 "+fresh.bars[s.at].t);
 for(const s of old.candidates)if(!newAll.has(key(s,old)))notices.push(s.label+" 候选撤销 "+old.bars[s.i].t);
 for(const s of fresh.candidates)if(!old.candidates.some(t=>key(t,old)===key(s,fresh)))notices.push(s.label+" 新候选 "+fresh.bars[s.i].t);
 for(const n of notices){let msg=fresh.item.code+" "+periods[fresh.period]+" "+n;logs.unshift({time:new Date().toLocaleString(),msg});toast(msg)}
 logs=logs.slice(0,150);save("logs",logs);
}
let showPending=false;
async function show(id,period=null,keep=false,focus=null,initial=null){
 showPending=true;
 const timeline=period==="time"||!!(keep&&D?.timeline&&period==="1m");
 if(timeline)period="1m";
 const num=++request;$("wait").hidden=keep;
 try{
  const data=initial||await api("analyze",{id,period,rules});if(num!==request)return;
  if(timer&&keep&&D&&D.item.id===id&&D.period===data.period)monitor(D,data);
  data.timeline=timeline;if(timeline)data.session=sessionData(data);
  bitgetStream.replace(data);
  D=data;save("selected",id);
  if(!keep){$("scope").value=focus?.level??0;$("events").scrollTop=0}
  if(!marketMatch(D.item,$("market").value))$("market").value=D.live?"bitget":"";
  chart.load(D,!keep);renderHeader();symbols();renderInfo();if(focus){let hit=D.signals.find(s=>s.at===focus.at&&s.kind===focus.kind&&s.level===focus.level);if(hit)selectEvent(hit)}
  clearTest();
 }catch(e){if(num===request){toast(e.message);if(!D)$("name").textContent="读取失败";return false}}
 finally{if(num===request){showPending=false;$("wait").hidden=true}}
 return true
}
$("auto").onclick=()=>{
 if(!D)return;
 if(timer){clearInterval(timer);timer=null;toast("当前品种监控已关闭")}
 else{timer=setInterval(()=>{if(D&&!D.live&&!showPending&&page==="view"&&!document.querySelector("dialog[open]"))show(D.item.id,D.period,true)},60000);toast(D?.live?"实时行情已自动连接，收盘信号变化将记入监控日志":"行情分析页每 60 秒刷新当前品种，变化记录在监控日志")}
 $("auto").classList.toggle("active",!!timer);
};

$("export").onclick=()=>{if(D)csv(D.item.code+"-信号",[['品种','周期','级别','信号','价格','极值时间','确认时间','确认交易日','通过增强过滤','说明'],...D.signals.map(s=>[D.item.code,D.period,layers[s.level],s.label,s.price,D.bars[s.i].t,D.bars[s.at].t,D.bars[s.at].tradingDay,s.pass,s.reason])])};
function navigate(next){
 page=next;for(let key of ["view","scan","test"])$(key).hidden=page!==key;
 activate("nav",document.querySelector('[data-page="'+page+'"]'));if(page==="view")chart.paint();if(page==="test"&&test)drawEquity()
}
document.querySelector("nav").onclick=e=>{if(e.target.dataset.page)navigate(e.target.dataset.page)};
$("settings").onclick=()=>{for(const k in rules)if(k==="enhanced")$(k).checked=rules[k];else $(k).value=rules[k];$("config").showModal()};
$("options").onsubmit=async e=>{e.preventDefault();let old=rules;rules={mode:$("mode").value,power:$("power").value,threshold:+$("threshold").value,enhanced:$("enhanced").checked};$("config").close();
 if(D&&!await show(D.item.id,D.timeline?"time":D.period)){rules=old;return}save("rules",rules);scanResults=[];$("scanRows").innerHTML="";$("scanInfo").textContent="分析规则已更新，请重新扫描"};
document.querySelectorAll(".dismiss").forEach(b=>b.onclick=()=>b.closest("dialog").close());
$("sample").onclick=()=>csv("K线样例",[["time","open","high","low","close","volume"],...(D?D.bars.slice(-120).map(b=>[b.t,b.o,b.h,b.l,b.c,b.v]):[["2025-01-02",10,11,9,10,500],["2025-01-03",10,12,10,11,600]])]);
function providerForm(){
 const src=$("provider").value;
 $("filebox").hidden=src!=="file";$("error").textContent="";
 $("guide").textContent={
 file:"仅保存在本机。可批量导入 CSV，含时间、开、高、低、收、成交量。要看分时，请使用 1 分钟 K 线和统一时区的起始时间。",
 custom:"在项目目录的 行情接口配置.json 中填写所选市场的 url 和鉴权参数，保存后点下方按钮即可获取行情。默认沿用配置中设置的代码格式。密钥无需填写在网页里。",
 tencent:"输入 sh600519、sz000001 或 sh000001。沪深日线优先使用前复权，分钟线使用源站原始价。开盘竞价并入首分钟。",
 yahoo:"输入 AAPL、0700.HK、GC=F 或 EURUSD=X。向 Yahoo 请求相应周期行情，保守剔除末根。",
 binance:"输入 BTCUSDT 等交易对，向 Binance 请求最近 1000 根已收盘现货 K 线，时间为 UTC。"}[src];
 const ht=src.startsWith("ht-"),bg=src.startsWith("bitget-");
 if(bg)$("guide").textContent="填写交易对，例如 BTCUSDT、ETHUSDT 或 SOLUSDT。公开行情免密钥，UTC+8 全天交易。未收盘 K 线仅作预览。";
 if(ht)$("guide").textContent="输入 600519.SH、000001.SZ、920002.BJ。按需请求官方复权日线。未复权的全市场数据在顶部「A 股数据」同步。";
 $("periodLabel").textContent=src==="file"?"文件周期":"首次显示周期";
 $("base").innerHTML=opts(ht?Object.fromEntries(Object.entries(periods).slice(-5)):periods);$("base").value="1d";
 $("newmarket").value=bg?"数字货币":ht?"A股":{file:"A股",custom:"A股",yahoo:"美股",binance:"数字货币",tencent:"A股"}[src];
 $("newmarket").disabled=bg||ht||src==="tencent"||src==="binance";
 $("symbol").value="";$("title").value="";$("symbol").placeholder=bg?"BTCUSDT":ht?"600519.SH":{file:"自动取文件名",tencent:"sh600519",yahoo:"AAPL",binance:"BTCUSDT",custom:"接口使用的代码"}[src];
 providerStatus()
}
async function providerStatus(){
 const k=$("provider").value,el=$("configured"),market=$("newmarket").value;
 el.hidden=k==="file";if(el.hidden)return;
 if(k.startsWith("bitget-")){el.textContent="Bitget 官方公开行情 · 不读取账户，不需要 API Key";return}
 if(k.startsWith("ht-")){el.textContent="同花顺专用接口 · 使用本机密钥，不经过通用 API 配置";return}
 el.textContent="正在读取本地配置…";
 try{const cfg=await api("providers");
 if(k!==$("provider").value||market!==$("newmarket").value)return;
 const available=cfg[market];
 el.textContent=available?market+" · 已启用配置接口，优先用于本市场在线品种":k==="custom"?market+" · 尚未配置。保存文件后可直接添加。":"将使用所选公开行情源";
 if(available?.length&&k==="custom"&&!available.includes($("base").value))$("base").value=available.find(p=>periods[p])||"1d"
 }catch(e){el.textContent=e.message}
}
$("newmarket").onchange=providerStatus;
$("add").onclick=()=>{$("new").reset();providerForm();$("connect").showModal()};
$("provider").onchange=providerForm;$("file").onchange=()=>{$("symbol").value=$("file").files[0]?.name.replace(/\.[^.]+$/,"")||""};
$("new").onsubmit=async e=>{
 e.preventDefault();$("submit").disabled=true;$("error").textContent="读取中…";
 const provider=$("provider").value,files=provider==="file"?Array.from($("file").files):[null];
 try{
  if(!files.length)throw Error("请选择文件");
  let added,errors=[];
  for(const f of files){
   try{
    const body={provider,code:files.length>1?f.name.replace(/\.[^.]+$/,""):$("symbol").value,name:files.length>1?"":$("title").value,base:$("base").value,market:$("newmarket").value};
    if(f){if(f.size>11*1024*1024)throw Error("文件不能超过 11 MB");
     body.raw=await new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result.split(",")[1]);r.onerror=reject;r.readAsDataURL(f)})}
    added=await api("add",{...body,withData:true,rules})
   }catch(err){errors.push((f?f.name+" ":"")+err.message)}
  }
  if(added){focusOnly=false;$("star").classList.remove("active");$("find").value="";await catalog();navigate("view");await show(added.item?.id||added.id,null,false,null,added.item?added:null)}
  if(errors.length)throw Error(errors.join(" / ").slice(0,300));$("connect").close()
 }catch(err){$("error").textContent=err.message}
 finally{$("submit").disabled=false}

};

