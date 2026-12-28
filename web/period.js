"use strict";
const plot=new Plot(),query=new URLSearchParams(location.search);
let symbol=query.get("symbol")==="ETHUSDT"?"ETHUSDT":"BTCUSDT", minutes=0;
let runs=[],idx=0,chart=null,selected=null,kind="全部",exitMinutes=30,token=0,feedId=0,focus="";
const title=m=>m===60?"1小时":m+"分钟";
const confirmMode=()=>$("anchor").value==="confirm";
const badge=s=>'<b style="color:'+markColor(s)+'">'+signalTitle(s)+'</b>';
const rate=v=>v==null?"—":'<span class="'+color(v)+'">'+pct(v)+'</span>';
const short=t=>t?.slice(0,16)||"—";
const kinds=["全部","一买","二买","三买","一卖","二卖","三卖","黄色二买"];
const mark=(id,k,v)=>{for(const el of $(id).children)el.classList.toggle("selected",el.dataset[k]===String(v))};
function notice(msg=""){$("notice").hidden=!msg;$("notice").textContent=msg}
async function fetchData(options){
 const response=await fetch("/api/lab/periods",{method:"POST",headers:{"Content-Type":"application/json","X-Chan":"1"},body:JSON.stringify({symbol,...options})});
 const result=await response.json();if(!response.ok)throw Error(result.error||"读取失败");return result
}
function table(id,headers,rows,render,action){
 const el=$(id);
 el.innerHTML=rows.length?"<table><thead><tr>"+headers.split("|").map(x=>"<th>"+x+"</th>").join("")+"</tr></thead><tbody>"+rows.map((r,i)=>'<tr tabindex="0" data-row="'+i+'">'+render(r).map(v=>"<td>"+v+"</td>").join("")+"</tr>").join("")+"</tbody></table>":'<p class="empty">当前区间没有符合条件的记录。</p>';
 el.onclick=e=>{const tr=e.target.closest("tr[data-row]");if(!tr)return;el.querySelector(".active")?.classList.remove("active");tr.classList.add("active");action(rows[Number(tr.dataset.row)],e.target)};
 el.onkeydown=e=>{if(e.key==="Enter"&&e.target.tagName==="TR")e.target.click()}
}
function inspector(s){
 $("status").textContent=s?.weak?"仅观察":s?.source||"";
 if(!s){$("inspect").textContent="此窗口没有匹配信号。可调整类别、切换周期或点击前段。";return}
 const peers=labelPeers(s,confirmMode());
 const info=[["极值价",fmt(s.price)],[peers.length>1?"所选周期 K 线":"极值所在 K 线",short(s.turn)],
   [s.source+"收盘确认",short(s.confirmed)],["确认相隔",(s.at-s.i)+" 根 "+title(chart.minutes)+" K 线"]];
 if(!minutes&&s.pivot!==s.turn)info.splice(2,0,["对应 15 分钟",short(s.pivot)]);
 if(s.retest)info.push([s.side>0?"一买低点":"一卖高点",fmt(s.retest.anchor)],["一类点时间",short(s.firstTime)],["首次反向极值",fmt(s.retest.high)]);
 if(s.zone)info.push(["关联中枢",s.zone.map(v=>fmt(v)).join(" – ")]);
 if(s.force)info.push(["力度 · 幅度比",fmt(s.force.ratios.move,2)],["力度 · 速度比",fmt(s.force.ratios.speed,2)]);
 if(s.weak)info.push(["低于一买",'<b style="color:'+weakYellow+'">'+fmt((1-s.price/s.retest.anchor)*100,2)+'%</b>']);
 if(peers.length>1)for(const p of peers)if(p.source!==s.source)info.push([p.source+"收盘确认",short(p.confirmed)]);
 $("inspect").innerHTML="<h2>"+badge(s)+"　"+fmt(s.price)+"</h2><p>"+s.reason+"</p><dl>"+info.map(([k,v])=>"<dt>"+k+"</dt><dd>"+v+"</dd>").join("")+"</dl>";
}
function selectEvent(s,scroll=true){
 selected=s;focus=s.pivot;inspector(s);plot.jump(s);
 if(scroll)$("chart").scrollIntoView({block:"center"})
}
function signals(choose,near=null){
 if(!chart)return;
 const seen=new Set(),record=[];
 const filtered=[...chart.signals,...chart.weakBuys].filter(s=>kind==="全部"||s.label===kind||kind==="黄色二买"&&s.weak)
 .filter(s=>!$("multi").checked||labelPeers(s,confirmMode()).length>1)
 .sort((a,b)=>confirmMode()?b.at-a.at:b.i-a.i);
 for(const s of filtered){
  const id=[s.pivot,s.kind,s.side,s.price,s.weak,confirmMode()?s.confirmed:"",s.ambiguous?s.source:""].join("/");
  if(!seen.has(id)){seen.add(id);record.push(s)}
 }
 const data={...chart,signals:record,weakBuys:[],anchorBuys:chart.signals.filter(s=>s.kind==="1"&&s.side===1)};
 plot.load(data,true);
 table("signals","信号|极值价格|极值所在 K 线|确认时刻|涉及周期|说明",record,s=>{
  const peers=labelPeers(s,confirmMode());
  return [badge(s),fmt(s.price),short(s.turn),peers.length>1?"分别确认 · 点开查看":short(s.confirmed),peers.length>1?peers.map(p=>p.source).join(" / "):s.source,s.weak?"低于一买 · 仅观察":s.reason]
 },s=>selectEvent(s));
 const chosen=near!=null?record.reduce((best,s)=>!best||Math.abs(s.i-near)<Math.abs(best.i-near)?s:best,null):choose?record.find(choose):record[0];
 if(chosen)selectEvent(chosen,false);else{selected=null;inspector(null)}
 $("coverage").textContent="当前窗口 "+record.length+" 个标记 · "+short(chart.bars[0].t)+" 至 "+short(chart.meta.closedAt.at(-1));
}
function resetFilters(){
 kind="全部";mark("kinds","kind",kind);$("multi").checked=false
}
async function view(time="",match=null,direction=0){
 if(!runs[idx])return;
 const id=++token;$("wait").hidden=false;notice();
 $("segments").value=idx;mark("frames","min",minutes);
 try{
  const data=await fetchData({action:"chart",key:runs[idx].key,minutes,focus:time,kind,multi:$("multi").checked,confirm:confirmMode()});
  if(id!==token)return;
  chart=data;$("wait").hidden=true;
  $("prev").disabled=!chart.earlier;$("next").disabled=!chart.later;
  $("unit").textContent=minutes?title(minutes):"15 分钟底图";
  $("context").textContent=minutes?"单周期":"15 分钟 / 30 分钟 / 1 小时";
  focus=time;
  const closeBy=s=>s.pivot===time||minutes&&s.turn===time;
  const near=direction?Math.floor(data.bars.length*(direction<0 ? .25 : .75)):null;
  signals(match||(time?closeBy:null),near);
  if(time&&!selected){
   if(!direction)$("inspect").textContent=match?"此窗口未包含完整的成交信号。":"已对齐时间。当前筛选下该位置没有同一极值的标记，可点击下方记录查看其他信号。";
   plot.end=Math.min(data.bars.length,Math.max(plot.n,(near??data.center)+Math.floor(plot.n*.45)));
   plot.target=null;plot.paint()
  }
 }catch(e){if(id===token){notice(e.message);$("wait").textContent="请重新选择样本";}}
}
function renderDeals(){
 const entries=[30,15,60].map(m=>{
  const rows=runs.map((r,i)=>({...r.rows.find(x=>x.minutes===m),idx:i}));
  const closed=rows.flatMap(r=>r.trades),n=closed.length;
  const all=rows.flatMap(r=>[...r.trades,...(r.position?[r.position]:[])].map(t=>({...t,idx:r.idx}))).reverse();
  return {m,rows,all,n,raw:rows.reduce((a,r)=>a+r.raw,0),win:n?closed.filter(t=>t.ret>0).length/n:null,avg:n?closed.reduce((a,t)=>a+t.ret,0)/n:null,
   net:n?closed.reduce((a,t)=>a*(1+t.ret),1)-1:null,total:all.length?rows.reduce((a,r)=>a*(1+(r.total||0)),1)-1:null};
 });
 table("results","二买 → 一卖|原始二买|平仓|未平仓|胜率|每笔均值|平仓累计|含末值累计",entries,
  a=>["1小时 → "+title(a.m),a.raw,a.n,a.all.length-a.n,a.n?fmt(a.win*100,2)+"%":"—",rate(a.avg),rate(a.net),rate(a.total)],
  a=>{exitMinutes=a.m;renderDeals()});
 $("results").querySelectorAll("tbody tr")[entries.findIndex(a=>a.m===exitMinutes)].classList.add("active");
 table("trades","入场|二买极值|买入时间|买入价|退出|一卖极值|卖出时间|卖出价|净收益",entries.find(a=>a.m===exitMinutes).all,
  t=>['<button>1小时二买</button>',short(t.buyTurn),short(t.start),fmt(t.entry),
    t.end?'<button data-sale="1">'+title(exitMinutes)+'一卖</button>':"未平仓",short(t.sellTurn),short(t.end),fmt(t.exit),rate(t.ret)],
  async(t,target)=>{
   const sale=!!target.dataset.sale;
   idx=t.idx;minutes=sale?exitMinutes:60;resetFilters();$("anchor").value="confirm";
   await view(sale?t.sellTurn:t.buyTurn,s=>!s.weak&&s.kind===(sale?"1":"2")&&s.side===(sale?-1:1)&&s.confirmed===(sale?t.end:t.start));
   $("chart").scrollIntoView({block:"center"})
  });
}
async function load(){
 const id=++feedId;token++;notice();runs=[];chart=null;selected=null;focus="";plot.data=null;plot.paint();
 $("wait").textContent="载入已收盘行情…";$("wait").hidden=false;
 for(const k of ["signals","results","trades","inspect","legend","segments","coverage","status","range"])$(k).textContent="";
 mark("symbols","code",symbol);$("pair").textContent=symbol.slice(0,3)+" / USDT";
 try{
  const list=await fetchData({action:$("source").value});if(id!==feedId)return;
  if(!list.length)throw Error("没有连续行情");
  runs=list;idx=runs.length-1;
  $("segments").innerHTML=runs.map((r,i)=>'<option value="'+i+'">'+r.start.slice(0,10)+" 至 "+r.end.slice(0,10)+'</option>').reverse().join("");
  renderDeals();await view()
 }catch(e){if(id===feedId){notice(e.message);$("wait").textContent="未能加载，可切换行情来源"}}
}
$("kinds").innerHTML=kinds.map(k=>'<button data-kind="'+k+'">'+k+'</button>').join("");
$("kinds").lastChild.style.color=weakYellow;
function filterChanged(){
 signals();
 if(!selected&&chart&&(kind!=="全部"||$("multi").checked))view()
}
$("kinds").onclick=e=>{if(e.target.dataset.kind){kind=e.target.dataset.kind;mark("kinds","kind",kind);filterChanged()}};
$("frames").onclick=e=>{if(e.target.dataset.min!=null){minutes=Number(e.target.dataset.min);view(focus)}};
$("symbols").onclick=e=>{if(e.target.dataset.code){symbol=e.target.dataset.code;load()}};
$("prev").onclick=()=>view(chart?.earlier,null,-1);$("next").onclick=()=>view(chart?.later,null,1);
$("segments").onchange=()=>{idx=Number($("segments").value);view()};
$("tabs").onclick=e=>{const page=e.target.dataset.page;if(!page)return;mark("tabs","page",page);$("deals").hidden=page!=="deals";$("points").hidden=page!=="points"};
$("source").onchange=load;$("refresh").onclick=load;
$("multi").onchange=filterChanged;
$("anchor").onchange=()=>{
 const prior=selected;
 signals(prior?s=>s.pivot===prior.pivot&&s.kind===prior.kind&&s.side===prior.side&&!!s.weak===!!prior.weak:null);
 if(!selected)filterChanged()
};
$("stroke").onchange=()=>{overlays.bi=$("stroke").checked;plot.paint()};
$("z").onchange=()=>{overlays.zs=$("z").checked;plot.paint()};
if(query.has("second"))kind="二买";
if(query.has("yellow"))kind="黄色二买";
if(query.has("multi"))$("multi").checked=true;
if(query.has("deals"))document.querySelector('[data-page="deals"]').click();
mark("kinds","kind",kind);load();
