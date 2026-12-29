"use strict";
// The book and price are snapshots. Neither can change D.bars or any confirmed signal.
const cnFeed=(()=>{
 let state=null,prices=new Map(),lastBars=0;
 const supports=i=>!!i&&(i.hybrid||i.provider==="tencent");
 const clock=()=>new Date(Date.now()+28800000).toISOString().slice(0,19).replace("T"," ");
 const short=t=>t.slice(0,10)===clock().slice(0,10)?t.slice(11):t.slice(5,10)+" "+t.slice(11,16);
 function active(){
  const time=clock(),day=new Date(time.slice(0,10)).getUTCDay(),hm=time.slice(11,16);
  return day!==0&&day!==6&&((hm>="09:15"&&hm<="11:31")||(hm>="13:00"&&hm<="15:02"))
 }
 function lookup(i){
  const q=prices.get(i.id);
  return q&&(!i.last||q.t.slice(0,10)>=i.last)?q:null
 }
 function details(i){
  const q=lookup(i),local=i.n>1&&i.close>0?i:null;
  const text=q?(q.stale?"缓存 ":"")+short(q.t):local?"本地 "+i.last.slice(5):"暂无报价";
  return {label:i.code+" · "+text,cell:q||local?quoteCell(q||local):"—",
          title:q?(q.stale?"腾讯缓存 · ":"腾讯报价 · ")+q.t+(local?" · 本地日线至 "+i.last:""):local?"同花顺本地日线 · "+i.last:"未取得腾讯报价"}
 }
 function row(i){
  const v=details(i);
  return '<button class="symbol '+(D?.item.id===i.id?"current":"")+'" data-id="'+esc(i.id)+'" data-cn title="'+esc(v.title)+'"><span><b>'+
   (favorites.includes(i.id)?'<em class="gold">★ </em>':'')+esc(i.name)+'</b><small>'+esc(v.label)+'</small></span><div>'+v.cell+'</div></button>'
 }
 function clearHeader(){
  $("depthButton").hidden=true;
  if($("depthPanel").open)$("depthPanel").close()
 }
 function book(){
  const q=lookup(D.item);
  $("depthTitle").textContent=D.item.name+" · 买卖五档";
  $("depthTime").textContent=q?(q.stale?"腾讯缓存 · ":"腾讯行情 · ")+q.t+"　昨收 "+fmt(q.prior,2):"暂无腾讯快照";
  const lines=[];
  for(const n of [4,3,2,1,0,-1,-2,-3,-4,-5]){
   const sell=n>=0,k=sell?n:-1-n,entry=(sell?q?.asks:q?.bids)?.[k];
   lines.push(tr([(sell?"卖":"买")+(k+1),entry?'<b class="'+color(entry[0]-q.prior)+'">'+fmt(entry[0],2)+'</b>':"—",
                  entry?entry[1].toLocaleString("zh-CN"):"—"]))
  }
  $("depthRows").innerHTML=table(["档位","价格","挂单量"],lines)
 }
 $("depthButton").onclick=()=>{if(supports(D?.item)){book();$("depthPanel").showModal()}};
 $("depthClose").onclick=()=>$("depthPanel").close();
 function header(){
  if(!supports(D?.item)){clearHeader();return}
  const q=lookup(D.item),button=$("depthButton");
  button.hidden=false;button.disabled=!q;
  button.textContent=q?(q.stale?"五档缓存 · ":"五档 · ")+short(q.t):"五档";
  button.title=q?"腾讯报价 "+q.t+"，点击查看买卖五档":"暂无腾讯快照";
  button.classList.toggle("oldQuote",!!q&&(q.stale||q.t.slice(0,10)!==clock().slice(0,10)));
  if($("depthPanel").open)book();
  if(!q)return;
  const delta=q.close-q.prior;
  $("price").className=color(delta);
  $("price").innerHTML="<b>"+fmt(q.close,2)+"</b><span>"+(delta>0?"+":"")+fmt(delta,2)+"　"+pct(delta/q.prior)+"</span>";
  $("price").title="腾讯"+(q.stale?"缓存":"报价")+" · "+q.t+" · 相对昨收 "+fmt(q.prior,2);
  $("quotes").innerHTML=[["今开",q.open?fmt(q.open,2):"—"],["最高",q.high?fmt(q.high,2):"—"],
    ["最低",q.low?fmt(q.low,2):"—"],["成交量（手）",vol(q.lots)]].map(v=>"<div><small>"+v[0]+"</small>"+v[1]+"</div>").join("")
 }
 function preview(d){
  let b=d.meta.cnBar,caption="未收盘";
  const q=lookup(d.item),end=d.bars.at(-1);
  if(d.item.hybrid&&d.period==="1d"&&q&&q.t.slice(0,10)>end.t&&q.lots>0&&
     q.low>0&&q.low<=Math.min(q.open,q.close)&&q.high>=Math.max(q.open,q.close)){
   b={t:q.t.slice(0,10),o:q.open,c:q.close,l:q.low,h:q.high,v:q.lots*100};
   const expected=new Date(end.t.slice(0,10)+"T00:00:00Z");
   do{expected.setUTCDate(expected.getUTCDate()+1)}while([0,6].includes(expected.getUTCDay()));
   caption="腾讯快照 · 不计信号"+(expected.toISOString().slice(0,10)<b.t?" · 请核对历史缺口":"")
  }
  if(!b){d.preview=null;return}
  const session={...b,tradingDay:b.t.slice(0,10)};
  d.preview={...d,preview:null,bars:[...d.bars,session],macd:[...d.macd,[null,null,0]],
             meta:{...d.meta,live:true,previewLabel:caption}};
  if(d.timeline)d.session=d.preview.session=sessionData(d.preview)
 }
 function select(d){
  if(!supports(d.item)){clearHeader();return}
  lastBars=Date.now();
  preview(d)
 }
 function stop(){
  if(state)clearInterval(state.timer);
  state=null;prices.clear()
 }
 function bind(){
  const market=$("market").value;
  if(market&&market!=="A股"){stop();return}
  if(state&&state.items===items&&state.market===market)return;
  stop();
  const pool=items.filter(supports);
  if(!pool.length)return;
  const s=state={items,market,byId:new Map(pool.map(i=>[i.id,i])),due:new Map(),busy:false,next:0,cursor:0};
  s.timer=setInterval(()=>poll(s),500);
  setTimeout(()=>poll(s),0)
 }
 function batch(s,time,open){
  const want=new Set();
  function add(id,ms){
   if(s.byId.has(id)&&!want.has(id)&&want.size<60&&time-(s.due.get(id)||0)>=ms)want.add(id)
  }
  if(D)add(D.item.id,open?4000:60000);
  const nodes=$("symbols").querySelectorAll("[data-cn]"),area=$("symbols").getBoundingClientRect();
  for(const el of nodes){
   const r=el.getBoundingClientRect();
   if(r.bottom>area.top&&r.top<area.bottom)add(el.dataset.id,open?12000:300000);
   if(r.top>area.bottom)break
  }
  const favoritesFirst=want.size+30;
  for(const id of favorites){if(want.size>=favoritesFirst)break;add(id,open?10000:300000)}
  for(const el of nodes){if(want.size>=55)break;add(el.dataset.id,open?60000:300000)}
  if(open&&s.market==="A股"){
   for(let n=0;n<s.items.length&&want.size<60;n++){
    const item=s.items[s.cursor];s.cursor=(s.cursor+1)%s.items.length;
    add(item.id,120000)
   }
  }
  return [...want]
 }
 function paint(s,ids){
  const touched=new Set(ids);
  for(const el of $("symbols").querySelectorAll("[data-cn]")){
   if(!touched.has(el.dataset.id))continue;
   const v=details(s.byId.get(el.dataset.id));
   el.title=v.title;el.querySelector("small").textContent=v.label;el.lastElementChild.innerHTML=v.cell
  }
  if(!D||!touched.has(D.item.id)||!supports(D.item))return;
  const follow=chart.end===(D.preview||D).bars.length;
  preview(D);if(follow)chart.end=(D.preview||D).bars.length;
  renderHeader();chart.paint()
 }
 async function poll(s){
  const time=Date.now();
  if(state!==s||document.hidden||s.busy||page!=="view"||time<s.next)return;
  const open=active();
  if(D?.item.hybrid&&D.hours.intraday&&!showPending&&time-lastBars>=15000&&
     (open||time-lastBars>=300000)&&!document.querySelector("dialog[open]")){
   lastBars=time;show(D.item.id,D.period,true)
  }
  const ids=batch(s,time,open);
  if(!ids.length)return;
  s.busy=true;
  let data={};
  try{data=await api("ashare/quotes",{ids})}catch{}
  if(state!==s)return;
  try{
   let fresh=0;
   for(const id of ids){
    const q=data[id];
    if(q&&!q.stale)fresh++;
    if(q)prices.set(id,q);else prices.delete(id);
    s.due.set(id,Date.now())
   }
   paint(s,ids);
   if(s.market==="A股"){
    $("marketState").textContent=!fresh?"腾讯暂不可用 · 请核对报价时间":
      "腾讯快照 · "+(open?"分批刷新":"非交易时段")+(fresh<ids.length?" · 部分缺报":"")
   }
   s.next=time+(fresh?500:8000)
  }finally{s.busy=false}
 }
 return {stop,bind,header,select,clearHeader,supports,row,running:()=>!!state}
})();
