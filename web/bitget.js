"use strict";
// A transient view adds one live bar. D.bars, D.macd, signals and the backtest revision stay closed-only.
const bitgetStream=(()=>{
 let active=null;
 const badge=$("liveFlag");
 function state(s,msg,warn=false){
  if(active!==s)return;
  badge.hidden=false;badge.textContent=msg;
  badge.classList.toggle("delayed",warn);
  badge.title="Bitget "+(s.live.instType==="spot"?"现货":"USDT 合约")+" · 北京时间 · 最后一根未收盘，不进入信号筛选和回测";
 }
 function makeView(d){
  const l=d.live;
  l.bar.tradingDay=l.bar.t.slice(0,10);
  const view={...d,bars:[...d.bars,l.bar],macd:[...d.macd,[0,0,0]]};
  let f=d.bars[0].c,slow=f;
  for(const b of d.bars){f+=(b.c-f)*2/13;slow+=(b.c-slow)*2/27}
  const update=()=>{
   const price=l.bar.c,dif=f+(price-f)*2/13-(slow+(price-slow)*2/27);
   const prev=d.macd.at(-1)[1],dea=prev+.2*(dif-prev);
   view.macd[d.bars.length]=[dif,dea,2*(dif-dea)];
   view.timeline=d.timeline;
   if(d.timeline)view.session=d.session=sessionData(view);
  };
  d.preview=view;update();return update;
 }
 function stop(){
  const s=active;active=null;
  if(s){clearInterval(s.timer);if(s.ws)s.ws.close()}
  badge.hidden=true;
 }
 function reconnect(s){
  if(active!==s)return;
  s.attempt=Math.min(s.attempt+1,5);
  s.retry=Date.now()+Math.min(30000,1000*2**s.attempt);
  s.ws=null;
  state(s,"正在重连",true);
 }
 async function rollover(s){
  if(active!==s||s.loading||showPending||page!=="view"||document.hidden||Date.now()<s.nextReload)return;
  s.loading=true;s.nextReload=Date.now()+5000;
  state(s,"核对收盘",true);
  const ok=await show(s.d.item.id,s.d.timeline?"time":s.d.period,true);
  if(active===s){
   s.loading=false;
   if(!ok)state(s,"收盘待核对",true);
  }
 }
 function apply(s,ts,start,values,source){
  if(active!==s||D!==s.d||!Number.isFinite(ts)||!Number.isFinite(start))return;
  const l=s.live;
  if(start>l.start){rollover(s);return}
  if(start!==l.start||ts<l.ts||ts<start||ts>=l.end||values.length!==5||
     values.some(x=>!Number.isFinite(x)||x<0||x>=1e28))return;
  const [o,h,lo,c,v]=values,p=l.prefix;
  if(!lo||lo>Math.min(o,c)||h<Math.max(o,c))return;
  Object.assign(l.bar,{o:p?p[0]:o,h:p?Math.max(p[1],h):h,l:p?Math.min(p[2],lo):lo,c,v:v+(p?p[4]:0)});
  l.ts=ts;s.fresh=Date.now();s.due=s.fresh+l.end-ts;
  if(source==="实时"){s.lastPush=s.fresh;s.attempt=0}
  s.update();
  const time=new Date(ts+28800000).toISOString().slice(11,19);
  state(s,source+" "+time,source!=="实时");
  if(page==="view"){
   renderHeader(true);chart.paint();
  }
 }
 function open(s){
  let ws;
  try{ws=new WebSocket("wss://ws.bitget.com/v3/ws/public")}
  catch{reconnect(s);return}
  s.ws=ws;s.contact=s.ping=Date.now();
  const l=s.live,arg={instType:l.instType,topic:"kline",symbol:l.symbol,interval:l.interval};
  ws.onopen=()=>{if(s.ws===ws&&active===s)ws.send(JSON.stringify({op:"subscribe",args:[arg]}))};
  ws.onmessage=e=>{
   if(active!==s||s.ws!==ws)return;
   s.contact=Date.now();
   if(e.data==="pong")return;
   let m;try{m=JSON.parse(e.data)}catch{return}
   if(m?.event==="error"){ws.close();return}
   if(!m)return;
   if(!m.arg||Object.keys(arg).some(k=>m.arg[k]!==arg[k])||!Array.isArray(m.data))return;
   for(const r of m.data){
    if(!r||typeof r!=="object")continue;
    const values=[r.open,r.high,r.low,r.close,r.volume];
    if(values.some(v=>v==null||v===""))continue;
    apply(s,Number(m.ts),Number(r.start),values.map(Number),"实时");
   }
  };
  ws.onerror=()=>ws.close();
  ws.onclose=()=>{if(active===s&&s.ws===ws)reconnect(s)};
 }
 async function tick(s){
  if(s!==active)return;
  const now=Date.now(),ws=s.ws;
  if(ws&&now-s.contact>48000){ws.close();reconnect(s)}
  else if(ws?.readyState===1&&now-s.ping>25000){ws.send("ping");s.ping=now}
  if(!s.ws&&now>=s.retry&&!document.hidden)open(s);
  if(document.hidden||page!=="view"||s.loading||showPending)return;
  if(now>=s.due+1000){rollover(s);return}
  if(now-s.fresh>16000)state(s,"行情延迟",true);
  if(s.polling||now-s.lastPush<8000||now<s.nextPoll)return;
  s.polling=true;s.nextPoll=now+5000;
  try{
   const r=await api("bitget/latest",{id:s.d.item.id,period:s.d.period});
   apply(s,r.ts,r.start,r.values,"轮询");
  }catch{if(Date.now()-s.fresh>8000)state(s,"行情延迟",true)}
  finally{s.polling=false}
 }
 function replace(d){
  stop();
  if(!d.live)return;
  const now=Date.now(),l=d.live;
  const s=active={d,live:l,update:makeView(d),attempt:0,fresh:now,lastPush:now,
      due:now+l.end-l.ts,nextPoll:0,nextReload:0};
  state(s,"连接中",true);open(s);s.timer=setInterval(()=>tick(s),1000);
 }
 document.addEventListener("visibilitychange",()=>{if(!document.hidden&&active)tick(active)});
 window.addEventListener("pagehide",stop);
 window.addEventListener("pageshow",e=>{if(e.persisted&&D?.live)replace(D)});
 return {replace,stop};
})();
