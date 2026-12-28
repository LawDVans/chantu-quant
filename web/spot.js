"use strict";
// One all-market mini-ticker subscription, and one current chart subscription.
// Every callback belongs to the market or chart that created it.
const spotFeed=(()=>{
 const root="wss://data-stream.binance.vision/ws/";
 let list=null,current=null;
 function connect(state,path,receive){
  let retry=2000;
  function open(){
   if(state.stopped)return;
   const unicode=/[^\x00-\x7F]/.test(path);
   const sock=state.sock=new WebSocket(unicode?root.slice(0,-1):root+path);
   if(unicode)sock.onopen=()=>{
    if(!state.stopped&&state.sock===sock)sock.send(JSON.stringify({method:"SUBSCRIBE",params:[path],id:"candle"}))
   };
   sock.onmessage=e=>{
    if(state.stopped||state.sock!==sock)return;
    let value;try{value=JSON.parse(e.data)}catch{return}
    if(receive(value)){state.seen=Date.now();retry=2000}
   };
   sock.onclose=()=>{
    if(state.stopped||state.sock!==sock)return;
    state.retry=setTimeout(open,retry);retry=Math.min(30000,retry*2)
   };
   sock.onerror=()=>sock.close()
  }
  open()
 }
 function close(state){
  if(!state)return;
  state.stopped=true;clearTimeout(state.retry);clearInterval(state.timer);state.sock?.close()
 }
 function stop(){close(current);current=null;$("liveFlag").hidden=true}
 function stopList(){close(list);list=null}
 function status(text,delayed=false){
  $("liveFlag").hidden=false;$("liveFlag").textContent=text;
  $("liveFlag").classList.toggle("delayed",delayed)
 }
 function updatePrices(values,state,text){
  if(list!==state)return;
  for(const [id,q] of Object.entries(values)){
   if(state.ids.has(id)&&(!quotes[id]||quotes[id].t<=q.t))quotes[id]=q
  }
  for(const el of $("symbols").querySelectorAll("[data-spot]")){
   const q=quotes[el.dataset.spot];if(!q)continue;
   el.innerHTML=quoteCell(q);el.parentElement.title="币安现货 · 24 小时 · "+q.t
  }
  $("marketState").textContent=(state.stale?"缓存目录 · ":"")+text;
  state.fresh=Date.now()
 }
 function watchList(stale){
  stopList();
  const state=list={ids:new Set(items.filter(i=>i.provider==="binance").map(i=>i.id)),stale,seen:0,fresh:0,next:0};
  async function poll(){
   const now=Date.now();
   if(list!==state||document.hidden||state.busy||now<state.next)return;
   state.busy=true;
   try{updatePrices(await api("spot/quotes"),state,Date.now()-state.seen<9000?"币安 · 实时推送":"币安 · 24 小时报价")}
   catch{if(list===state&&Date.now()-state.fresh>10000)$("marketState").textContent="报价延迟 · 正在重连"}
   finally{state.busy=false;state.next=Date.now()+10000}
  }
  poll();
  connect(state,"!miniTicker@arr",rows=>{
   if(!Array.isArray(rows))return false;
   const data={};
   for(const r of rows){
    const id="web-"+r.s,close=+r.c,prior=+r.o;
    if(!state.ids.has(id)||!(close>0&&prior>=0&&Number.isFinite(r.E))||!Number.isFinite(close+prior))continue;
    data[id]={close,prior,t:new Date(r.E+28800000).toISOString().slice(0,19).replace("T"," ")}
   }
   updatePrices(data,state,"币安 · 实时推送");
   return true
  });
  state.timer=setInterval(()=>{if(Date.now()-state.seen>8000||Date.now()-state.next>110000)poll()},3000)
 }
 function replace(d){
  stop();
  if(!d.live)return;
  const now=Date.now(),live=d.live;
  const state=current={seen:0,next:now+5000,fresh:now,due:now+live.end-d.meta.serverTime};
  const active=()=>current===state&&D===d;
  const preview=d.preview={...d,bars:[...d.bars,live.bar],macd:[...d.macd,[null,null,0]]};
  function refresh(){
   if(!active()||showPending||state.loading||Date.now()<(state.retryAt||0))return;
   state.loading=true;
   show(d.item.id,d.period,true).finally(()=>{
    state.loading=false;state.retryAt=Date.now()+6000;
    if(active())status("等待收盘数据",true)
   })
  }
  function update(b,source){
   if(!active()||!b||![b.o,b.c,b.l,b.h,b.v].every(Number.isFinite)||b.l<=0||
      b.h<Math.max(b.o,b.c)||b.l>Math.min(b.o,b.c)||b.v<0)return;
   live.bar=preview.bars[preview.bars.length-1]={...b,tradingDay:b.t.slice(0,10)};
   if(d.timeline)d.session=preview.session=sessionData(preview);
   state.fresh=Date.now();status(source);renderHeader(true);if(page==="view")chart.paint()
  }
  status("正在连接",true);update(live.bar,"最新快照");
  if(!["3mo","1y"].includes(d.period)){
   connect(state,d.item.code.toLowerCase()+"@kline_"+d.meta.wire+"@+08:00",msg=>{
    const k=msg.k;
    if(!active()||!k||k.s!==d.item.code||k.i!==d.meta.wire||k.t<live.start)return false;
    if(k.t>live.start||k.x){refresh();return true}
    if(k.t!==live.start||k.T+1!==live.end)return false;
    update({t:live.bar.t,o:+k.o,h:+k.h,l:+k.l,c:+k.c,v:+k.v},"实时推送");return true
   })
  }
  state.timer=setInterval(async()=>{
   if(!active()||document.hidden||showPending||state.polling)return;
   const t=Date.now();
   if(t>=state.due+500){refresh();return}
   if(t-state.fresh>16000)status("行情延迟",true);
   if(t-state.seen<8000||t<state.next)return;
   state.polling=true;state.next=t+6000;
   try{
    const r=await api("spot/latest",{symbol:d.item.code,period:d.period});
    if(!active()||state.seen>=t)return;
    if(!r.live||r.live.start!==live.start){refresh();return}
    update(r.live.bar,"行情轮询")
   }catch{if(active()&&Date.now()-state.fresh>8000)status("正在重连",true)}
   finally{state.polling=false}
  },1000)
 }
 window.addEventListener("pagehide",()=>{stop();stopList()});
 window.addEventListener("pageshow",e=>{if(e.persisted)changeMarket($("market").value,D?.item.id)});
 return {replace,stop,watchList,stopList}
})();
