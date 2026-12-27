"use strict";
// Intraday is a view of the last trading date. All structure calculations use 1m bars.
function sessionData(data){
 const b=data.bars,end=b.at(-1),date=end.tradingDay||end.t.slice(0,10);
 let first=b.length-1;
 while(first>0&&(b[first-1].tradingDay||b[first-1].t.slice(0,10))===date)first--;
 const rows=b.slice(first);
 const previous=first?b[first-1].c:rows[0].o;
 let amount=0,volume=0;
 const average=rows.map(r=>{
  volume+=r.v;amount+=r.v*r.c;return volume?amount/volume:null
 });
 const quote={t:end.t,o:rows[0].o,c:end.c,v:volume,h:Math.max(...rows.map(r=>r.h)),l:Math.min(...rows.map(r=>r.l))};
 return {rows,previous,average,quote,date,hasPrev:first>0}
}

function drawIntraday(plot,c,w,h,data){
 const {rows,previous,average,quote,date,hasPrev}=data.session;
 const n=rows.length,quotes=rows.map(b=>b.c);
 const left=quote.c<2?83:68,right=w-60,top=22,bt=Math.round(h*.7),volTop=bt+38,end=h-28;
 const isCN=data.item.market==="A股";
 const cap=Math.max(...rows.map(v=>v.v),1),span=Math.max(...quotes.map(p=>Math.abs(p-previous)),Math.abs(previous)*.001,1e-9)*1.11;
 const x=i=>left+i*(right-left)/Math.max(1,n-1),y=p=>top+(bt-top)*(.5-(p-previous)/(span*2));
 const price="#70bcff",avg="#f4bd61",guide="#24303f",grid=h>430?4:2;
 const anchor=hasPrev?"前日末价":"首开";
 const crosses=rows[0].t.slice(0,10)!==date;
 plot.hits=[];$("tip").textContent="";
 $("baseLine").textContent=anchor+" "+fmt(previous);
 $("todayDate").textContent="交易日 "+date+" · "+n+" 根";
 $("todayDate").title="从 "+rows[0].t+" 至 "+rows.at(-1).t;
 $("timeCaption").textContent="成交量 · "+vol(quote.v);
 $("range").textContent="结构和信号按 1 分钟全样本计算";
 for(let j=-grid;j<=grid;j++){
  const p=previous+span*j/grid,yy=y(p);
  line(c,left,yy,right,yy,j?guide:"#889bb6",1,j?[]:[5,4]);
  const col=j===0?muted:colorOf(j);
  label(c,fmt(p),left-8,yy,col,"right",11);
  if(previous)label(c,pct((p-previous)/Math.abs(previous)),right+6,yy,col,"left",11)
 }
 function colorOf(v){return v>0?up:dn}
 let ticks=[];
 if(isCN&&n===240&&rows[0].t.slice(11,16)==="09:30"){
  ticks=[[0,"09:30"],[60,"10:30"],[119.5,"11:30 / 13:00"],[180,"14:00"],[239,"15:00"]];
  if(w<540)ticks=ticks.filter((_,j)=>!(j%2))
 }else{
  const count=Math.min(n,Math.max(2,Math.floor((right-left)/85)+1));
  for(let k=0;k<count;k++){const idx=Math.round((n-1)*k/Math.max(1,count-1));ticks.push([idx,rows[idx].t.slice(11,16)])}
 }
 for(const [i,stamp] of ticks){
  line(c,x(i),top,x(i),end,guide,1,[3,5]);label(c,stamp,x(i),h-12,muted,"center")
 }
 line(c,left,volTop,right,volTop,guide);line(c,left,end,right,end,guide);
 label(c,vol(cap),left-7,volTop,muted,"right");label(c,"成交量",left,bt+18,muted);
 const thickness=Math.max(1,Math.min(8,(right-left)/n*.72));
 for(let i=0;i<n;i++){
  const yy=end-(end-volTop)*rows[i].v/cap;
  c.fillStyle=(rows[i].c>=(i?rows[i-1].c:previous)?up:dn)+"ae";
  c.fillRect(x(i)-thickness/2,yy,thickness,end-yy)
 }
 function trace(values,col,fill){
  let start=-1;
  function finish(stop){
   if(start<0)return;
   c.strokeStyle=col;c.lineWidth=1.55;c.stroke();
   if(fill){
    c.lineTo(x(stop),bt);c.lineTo(x(start),bt);c.closePath();
    const fade=c.createLinearGradient(0,top,0,bt);fade.addColorStop(0,col+"40");fade.addColorStop(1,col+"04");c.fillStyle=fade;c.fill()
   }
   start=-1
  }
  for(let i=0;i<n;i++){
   if(rows[i].gapBefore){finish(i-1);if(fill)line(c,x(i-.5),top,x(i-.5),end,gold+"90",1,[3,4])}
   if(values[i]==null)continue;
   if(start===-1){c.beginPath();start=i;c.moveTo(x(i),y(values[i]))}else c.lineTo(x(i),y(values[i]))
  }
  finish(n-1);
 }
 trace(quotes,price,true);trace(average,avg,false);
 if(crosses){
  for(let i=1;i<n;i++){
   if(rows[i-1].t.slice(0,10)===rows[i].t.slice(0,10))continue;
   const xx=x(i-.5);
   line(c,xx,top,xx,end,teal+"85",1,[4,4]);
   label(c,rows[i].t.slice(5,10)+" "+rows[i].t.slice(11,16),limit(xx,left+32,right-32),10,teal,"center");
  }
 }
 const index=plot.cursor?limit(Math.round((n-1)*(plot.cursor.x-left)/(right-left)),0,n-1):n-1;
 const row=rows[index],yy=y(row.c),xx=x(index);
 c.fillStyle=price;c.beginPath();c.arc(xx,yy,3.5,0,2*Math.PI);c.fill();
 if(plot.cursor){
  line(c,xx,top,xx,end,"#b6cbdba0",1,[3,4]);line(c,left,yy,right,yy,"#b6cbdba0",1,[3,4]);
  box(c,xx-25,end+2,50,22,"#2f4054");label(c,row.t.slice(11,16),xx,end+13,"white","center");
  box(c,0,yy-10,left-2,20,"#2f4054");label(c,fmt(row.c),left-6,yy,"white","right")
 }
 $("legend").innerHTML=[crosses?row.t.slice(5,16):row.t.slice(11,16),"价格 "+fmt(row.c),pct(previous?(row.c-previous)/Math.abs(previous):null),"均价 "+fmt(average[index]),"量 "+vol(row.v)].map((v,i)=>'<span class="'+(i===1||i===2?color(row.c-previous):i===3?"gold":"")+'">'+v+'</span>').join("");
 $("timeGuide").querySelector(".averageLine").hidden=!quote.v;
}

