"use strict";
const $=id=>document.getElementById(id), up="#ff7079",dn="#36c69a",gold="#f0bd71",blue="#81adff",teal="#5addc8",muted="#8c9db1";
const fmt=(n,d=Math.abs(n)<.01?8:Math.abs(n)<2?5:Math.abs(n)<10?4:2)=>n==null?"—":Number(n).toFixed(d);
const vol=x=>x>=1e8?fmt(x/1e8,2)+"亿":x>=1e4?fmt(x/1e4,1)+"万":!Number.isInteger(x)&&Math.abs(x)<100?String(Number(x.toPrecision(5))):fmt(x,0);
const pct=x=>x==null?"—":(x>0?"+":"")+fmt(x*100,2)+"%";
const color=x=>x>=0?"up":"dn", dateShort=t=>t.length>10?t.substring(5,16):t;
const layers=["L0 笔","L1 走势","L2 走势","L3 走势"];
const overlayDefs={fx:["分型","#a3b4ca"],bi:["笔",gold],seg:["L1",blue],high:["L2 / L3","#bd9aff"],zs:["中枢",teal],bs:["买卖点","#ff959a"],ext:["类买卖点","#e3a0ec"],div:["背驰","#ffaf76"],tmp:["未完成","#8896aa"]};
let overlays={fx:false,bi:true,seg:true,high:true,zs:true,bs:true,ext:true,div:false,zone:false,tmp:true};
function fit(canvas){
 const w=canvas.clientWidth,h=canvas.clientHeight,r=window.devicePixelRatio||1;
 if(canvas.width!==Math.round(w*r)||canvas.height!==Math.round(h*r)){canvas.width=Math.round(w*r);canvas.height=Math.round(h*r)}
 const c=canvas.getContext("2d");c.setTransform(r,0,0,r,0,0);c.clearRect(0,0,w,h);return [c,w,h];
}
function line(c,x1,y1,x2,y2,col,w=1,d=[]){
 c.beginPath();c.strokeStyle=col;c.lineWidth=w;c.setLineDash(d);c.moveTo(x1,y1);c.lineTo(x2,y2);c.stroke();c.setLineDash([]);
}
function label(c,t,x,y,col=muted,align="left",size=11){
 c.font=size+'px "Segoe UI", "Microsoft YaHei", sans-serif';c.fillStyle=col;c.textAlign=align;c.textBaseline="middle";c.fillText(t,x,y);
}
function box(c,x,y,w,h,fill,border=""){
 c.beginPath();c.roundRect(x,y,w,h,4);c.fillStyle=fill;c.fill();if(border){c.lineWidth=1;c.strokeStyle=border;c.stroke()}
}
const limit=(v,a,b)=>Math.max(a,Math.min(b,v));
const weakYellow="#ffda44";
const markColor=s=>s.weak?weakYellow:s.side>0?up:dn;
function labelPeers(s,confirm){
 return (s.peers||[]).filter(p=>!confirm||p.confirmed<=s.confirmed)
}
function signalTitle(s,confirm=$("anchor").value==="confirm"){
 const multi=s.peers?.length&&(confirm?s.multiAtClose:true);
 return (multi?"多级别":s.source||"")+s.label;
}
class Plot{
 constructor(){
  this.el=$("chart");this.n=145;this.end=0;this.cursor=null;this.osc="macd";this.target=null;
  new ResizeObserver(()=>this.paint()).observe(this.el);
  this.el.onwheel=e=>{if(this.data?.timeline)return;e.preventDefault();this.zoom(e.deltaY>0?1.2:.82,e.offsetX)};
  this.el.onpointerdown=e=>{if(this.data?.timeline)return;this.el.setPointerCapture(e.pointerId);this.drag={x:e.clientX,end:this.end}};
  this.el.onpointermove=e=>{
   if(!this.data)return;
   if(this.drag){this.end=this.drag.end+Math.round((this.drag.x-e.clientX)/this.step);this.cursor=null}
   else this.cursor={x:e.offsetX,y:e.offsetY};this.paint()
  };
  this.el.onpointerup=e=>{if(this.hits&&this.drag&&Math.abs(this.drag.x-e.clientX)<4){
    const hit=this.hits.find(b=>Math.abs(b.x-e.offsetX)<b.w/2+3&&Math.abs(b.y-e.offsetY)<14);
    if(hit)selectEvent(hit.s);
    else if(this.zoneHits&&typeof inspectCenter==="function"){
     const z=this.zoneHits.findLast(t=>e.offsetX>=t.x&&e.offsetX<=t.end&&e.offsetY>=t.y-4&&e.offsetY<=t.bottom+4);
     if(z)inspectCenter(z.zone)
    }
   }this.drag=null};
  this.el.onpointercancel=()=>this.drag=null;
  this.el.onpointerleave=()=>{this.cursor=null;this.paint()};
  this.el.ondblclick=()=>this.reset();
 }
 load(data,reset=true){
  let follow=!this.data||this.end===(this.data.preview||this.data).bars.length;this.data=data;
  if(reset)this.reset();else{this.target=null;if(follow)this.end=(data.preview||data).bars.length;this.paint()}
 }
 reset(){if(!this.data)return;this.n=limit(Math.round(this.el.clientWidth/5.3),65,245);this.end=(this.data.preview||this.data).bars.length;this.target=null;this.cursor=null;this.paint()}
 firstBuy(s){
  if(!s?.weak)return;
  const D=this.data.preview||this.data;
  return (D.anchorBuys||D.signals).find(p=>p.source===s.source&&p.kind==="1"&&p.side===1&&p.price===s.retest.anchor&&
    (s.firstTime?p.turn===s.firstTime:p.i===s.retest.first))
 }
 jump(s){
  if(this.data.timeline){this.data.timeline=false;if(this.data.preview)this.data.preview.timeline=false;renderHeader()}
  this.target=s;this.cursor=null;
  const start=s.windowFrom??s.spanFrom??s.from??this.firstBuy(s)?.i??s.i,finish=s.spanTo??Math.max(s.at,s.zoneBox?.brokenAt??s.zoneBox?.end??0);
  this.n=Math.min((this.data.preview||this.data).bars.length,Math.max(70,Math.min(200,this.n),finish-start+Math.max(36,Math.round((finish-start)*.16))));
  this.end=Math.min((this.data.preview||this.data).bars.length,finish+Math.round((this.n-finish+start)*.5));
  this.paint()
 }
 zoom(mult,x){if(!this.data)return;const old=this.n;this.n=limit(Math.round(this.n*mult),Math.min(18,(this.data.preview||this.data).bars.length),(this.data.preview||this.data).bars.length);
 if(x!=null)this.end+=Math.round((this.n-old)*(1-limit((x-12)/(this.step*old),0,1)));this.cursor=null;this.paint()}
 paint(){
  const [c,w,h]=fit(this.el),D=this.data?.preview||this.data;
  if(!D||w<50||h<50)return;
  if(D.timeline){drawIntraday(this,c,w,h,D);return}
  this.hits=[];this.zoneHits=[];$("tip").textContent="";
  const bars=D.bars,N=bars.length;
  this.n=Math.min(this.n,N);this.end=limit(this.end,this.n,N);
  const a=this.end-this.n,b=this.end-1,arr=bars.slice(a,b+1),last=bars[b];
  const left=13,right=w-(Math.abs(last.c)<2?84:72),top=15,bt=Math.round(h*.73)-5,lower=bt+36,bottom=h-27;
  const step=this.step=(right-left)/(this.n+Math.min(this.n*.08,3)),x=i=>left+(i-a+.5)*step;
  const hi=Math.max(...arr.map(v=>v.h)),lo=Math.min(...arr.map(v=>v.l)),room=Math.max(hi-lo,Math.abs(hi)*.001,1e-9);
  const max=hi+room*.13,min=lo-room*.13, y=p=>bt-(bt-top)*(p-min)/(max-min);
  const grid="#202937",num=limit(Math.floor((bt-top)/51),3,9);
  for(let i=0;i<=num;i++){let p=min+(max-min)*i/num;let yy=Math.round(y(p))+.5;line(c,left,yy,right,yy,grid);label(c,fmt(p),right+9,yy)}
  const dates=Math.min(this.n,Math.max(2,Math.floor((right-left)/110))),intra=arr[0].t.slice(0,10)===last.t.slice(0,10);
  for(let i=0;i<dates;i++){
   let j=a+Math.floor(i*this.n/dates);line(c,x(j),top,x(j),bottom,grid,1,[2,4]);
   let t=bars[j].t;label(c,intra&&t.length>10?t.slice(11,16):dateShort(t),x(j),h-11,muted,i||step>=80?"center":"left")
  }
  const scope=Number($("scope").value||0);
  c.save();c.beginPath();c.rect(left-3,0,right-left+4,bt+5);c.clip();
  const selected=this.target?.zoneBox;
  const zones=D.zones.filter(z=>z.level===scope&&z.i<=b).map(z=>selected?.proof&&selected.level===z.level&&selected.i===z.i?selected:z);
  if(overlays.zs&&this.showLower)for(const z of D.zones){
   if(z.level!==scope-1||z.i>b||z.end<a)continue;
   c.setLineDash([4,3]);c.strokeStyle="#90aaca95";c.lineWidth=1;
   c.strokeRect(x(z.i),y(z.zg),x(z.end)-x(z.i),Math.max(1,y(z.zd)-y(z.zg)));c.setLineDash([]);
  }
  if(overlays.zs)for(const z of zones){
   const end=z.proof?z.end:z.brokenAt==null?N-1:z.end;if(end<a)continue;
   const col=z.proof?teal:[teal,blue,"#c299ff",gold][scope];
   const xx=x(z.i),ww=x(end)-xx,yy=y(z.zg),hh=y(z.zd)-yy;
   if(z.proof){
    this.zoneHits.push({x:xx,end:x(end),y:yy,bottom:yy+hh,zone:z});
    c.fillStyle=col+"16";c.fillRect(xx,yy,x(z.baseEnd)-xx,hh);
    if(z.baseEnd<end)line(c,x(z.baseEnd),yy,x(z.baseEnd),yy+hh,col+"a8",1,[3,3]);
   }
   c.fillStyle=col+"10";c.fillRect(xx,yy,ww,hh);c.strokeStyle=col+(z.proof?"dc":"88");c.lineWidth=z.proof?1.5:1;c.strokeRect(xx,yy,ww,Math.max(1,hh));
   line(c,xx,yy+hh/2,xx+ww,yy+hh/2,col+"55",1,[4,5]);
   if(Math.min(right,x(end))-Math.max(left,xx)>85&&!this.pair){
    label(c,"ZG "+fmt(z.zg),Math.max(left,xx)+4,yy-9,col);if(hh>23)label(c,"ZD "+fmt(z.zd),Math.max(left,xx)+4,yy+hh+10,col)}
  }
  const width=Math.max(1,Math.min(36,Math.floor(step*.68)));
  for(let i=a;i<=b;i++){
   const t=bars[i],col=t.c>=t.o?up:dn,xx=Math.round(x(i))+.5;
   if(D.meta?.live&&i===N-1){c.fillStyle="#e8bf731a";c.fillRect(xx-step/2,top,step,bt-top)}
   line(c,xx,y(t.h),xx,y(t.l),col);c.fillStyle=col;
   c.fillRect(xx-width/2,Math.min(y(t.o),y(t.c)),width,Math.max(1,Math.abs(y(t.c)-y(t.o))))
  }
  if(overlays.fx)for(const f of D.fx){if(f.i<a||f.i>b)continue;
   label(c,f.d>0?"▾":"▴",x(f.i),y(f.p)-f.d*8,f.d>0?dn:up,"center",13)}
  D.layers.forEach((pts,j)=>{
   if(this.pair?(j!==scope&&j!==scope-1):!overlays[["bi","seg","high","high"][j]])return;
   let col=[gold,blue,"#c699ff","#f3f4ff"][j];
   for(let i=1;i<pts.length;i++){
    const p=pts[i-1],q=pts[i];if(q.i<a||p.i>b||q.note==="递归断点")continue;
    const secondary=this.pair&&j===scope-1;
    line(c,x(p.i),y(p.p),x(q.i),y(q.p),secondary?col+"aa":col,secondary?1:1.45+j*.68);
   }
   if(overlays.tmp&&pts.length){
    const p=pts.at(-1),q=(j===0?D.tail:D.layers[j-1].slice(p.k+1).filter(v=>v.d!==p.d).reduce((best,v)=>!best||v.d*(v.p-best.p)>0?v:best,null));
    if(q)line(c,x(p.i),y(p.p),x(q.i),y(q.p),col+"be",1.4+j*.5,[5,4]);
    if(j===0&&q&&q.i<N-1){
     const r=bars.slice(q.i+1).reduce((best,t,k)=>{let v=q.d>0?t.l:t.h;return !best||q.d*(v-best.p)<0?{i:q.i+1+k,p:v}:best},null);
     line(c,x(q.i),y(q.p),x(r.i),y(r.p),col+"88",1.3,[3,4])
    }
   }
  });
  const group=new Map(),confirmation=$("anchor").value==="confirm";
  const first=this.firstBuy(this.target)??(D.anchorBuys?.includes(this.target)?this.target:null);
  const extra=first&&!D.signals.includes(first)?[first]:[];
  if(first&&first!==this.target&&!confirmation&&first.i<=b&&this.target.i>=a){
   line(c,x(first.i),y(first.price),x(this.target.i),y(first.price),up+"c0",1,[5,4]);
   line(c,x(this.target.i),y(first.price),x(this.target.i),y(this.target.price),weakYellow+"b0",1,[4,4])
  }
  for(const s of [...D.signals,...(D.weakBuys||[]),...(overlays.tmp?D.candidates:[]),...extra]){
   const position=confirmation?s.at:s.i;
   if(position<a||position>b)continue;
   if(this.pair){
    if(s!==first&&!(s.level===scope&&s.kind==="2"&&s.side>0||s.level===scope-1&&s.kind==="1"&&s.side<0))continue;
   }else if(s.level!==scope)continue;
   let show=s.kind==="Z"?overlays.zone:s.kind==="P"?overlays.div:s.kind.length===1&&"123".includes(s.kind)?overlays.bs:overlays.ext;
   if(!show&&s!==this.target)continue;
   const id=s.source?[position,s.side,s.kind,!!s.weak,s.price,s.pivot,s.ambiguous?s.source:""].join("/"):position+"/"+s.side;
   if(!group.has(id))group.set(id,[]);
   group.get(id).push(s);
  }
  if(overlays.div&&!confirmation)for(const d of D.divs)if(d.level===scope&&d.i>=a&&d.i<=b&&d.label==="趋势背驰"){
    label(c,"背驰",x(d.i),y(d.price)+d.side*42,gold,"center",11)
  }
  const prioritized=[...group.values()].reverse().sort((u,v)=>Number(v.includes(this.target))-Number(u.includes(this.target)));
  const lanes=[];
  for(const ss of prioritized){
   const s=ss.includes(this.target)?this.target:ss[0],col=markColor(s);
   const i=confirmation?s.at:s.i,py=y(confirmation?(s.side>0?bars[i].l:bars[i].h):s.price);
   const t=s.source?(D.candidates.includes(s)?"? ":"")+signalTitle(s,confirmation):this.pair?(s.side>0?"本级二买":"次级一卖"):(D.candidates.includes(s)?"? ":"")+[...new Set(ss.map(q=>q.label.replace("中枢","")))].join("·");
   c.font='12px "Segoe UI","Microsoft YaHei",sans-serif';
   const tw=Math.ceil(c.measureText(t).width)+14,xx=limit(x(i),left+tw/2,right-tw/2);
   const pos=[23,46,69,-23,-46,92,-69,115,-92].map(v=>py+s.side*v).find(v=>v>12&&v<bt-8&&!lanes.some(q=>Math.abs(xx-q.x)<(tw+q.w)/2+2&&Math.abs(v-q.y)<22));
   if(pos==null){box(c,x(i)-2,py-2,4,4,col);continue}
   line(c,x(i),py,xx,pos,col);box(c,xx-tw/2,pos-10,tw,20,s.weak?"#433512":s.side>0?"#41252d":"#12342c",col+"99");
   label(c,t,xx,pos,col,"center",12);lanes.push({x:xx,y:pos,w:tw,s,title:t})
  }
  this.hits=lanes;
  if(this.target){
   const s=this.target;
   if(s.zoneBox){
    const z=s.zoneBox;
    c.strokeStyle="#8cf3e2";c.lineWidth=2;c.strokeRect(x(z.i),y(z.zg),x(z.end)-x(z.i),y(z.zd)-y(z.zg))
    if(z.proof)z.proof.forEach((part,k)=>{
     const pts=D.layers[z.level],q=pts[z.start+k],r=pts[z.start+k+1];
     line(c,x(q.i),y(q.p),x(r.i),y(r.p),"#fff2b8",2.6);
     const mx=(x(q.i)+x(r.i))/2,my=(y(q.p)+y(r.p))/2;
     box(c,mx-8,my-9,16,18,"#10202f","#fff2b8");
     label(c,"ABC"[k],mx,my,"#fff2b8","center",12);
    });
   }
   if(s.from!=null)line(c,x(s.from),y(s.p0),x(s.i),y(s.p1),"#ffffff",2.5);
   if(s.p1!=null)box(c,x(s.i)-4,y(s.p1)-4,8,8,"#ffffff");
   const marks=s.spanTo!=null?[[s.at,"二买确认"]]:[[s.i,s.zoneBox?"起点":s.from!=null?"终点":"极值"],[s.at,D.candidates.includes(s)?"观察":"确认"]];
   if(s.pairSale)marks.push([s.pairSale.at,"一卖确认"]);
   if(s.from!=null)marks.unshift([s.from,"起点"]);
   let lastX=-100;
   for(const [i,str] of marks)if(i>=a&&i<=b){line(c,x(i),top,x(i),bt,"#e7eef6aa",1,[4,5]);label(c,str,x(i),x(i)-lastX<32?25:9,"#f2f4f9","center");lastX=x(i)}
  }
  c.restore();
  const cy=y(last.c),col=last.c>=last.o?up:dn;
  line(c,x(b),cy,right,cy,col,1,[3,3]);box(c,right+2,cy-10,w-right-5,20,col);label(c,fmt(last.c),right+(w-right)/2,cy,"#091219","center",12);
  line(c,0,bt+12,w,bt+12,"#25303e");
  const cur=this.cursor?limit(a+Math.round((this.cursor.x-left)/step-.5),a,b):b;
  const row=bars[cur],prev=bars[cur-1]?.c??row.o;
  $("legend").innerHTML=[row.t+(D.meta?.live&&cur===N-1?" · "+(D.meta.previewLabel||"未收盘"):""),"开 "+fmt(row.o),"高 "+fmt(row.h),"低 "+fmt(row.l),"收 "+fmt(row.c),D.meta?.previewLabel&&cur===N-1&&D.period==="1d"?"":pct(prev?row.c/prev-1:null),"量 "+vol(row.v)].map((v,i)=>'<span class="'+(i>0&&i<6?color(row.c-prev):'')+'">'+v+'</span>').join("");
  $("range").textContent=arr[0].t.slice(0,10)+" — "+last.t.slice(0,10)+" · "+this.n+" 根";
  let matrix,caption;
  if(this.osc==="macd"){
   matrix=D.macd.slice(a,b+1);caption=["MACD (12, 26, 9)","DIF  "+fmt(D.macd[cur][0],3),"DEA  "+fmt(D.macd[cur][1],3),"柱  "+fmt(D.macd[cur][2],3)]
  }else if(this.osc==="vol"){matrix=arr.map(k=>[null,null,k.v]);caption=["VOL   "+vol(row.v)]}
  else {
   matrix=arr.map(()=>[null,null,0]);
   for(const z of zones)for(const [i,m] of z.mid){if(i>=a&&i<=b)matrix[i-a][2]=m-(z.zg+z.zd)/2}
   caption=["中枢震荡   Zn − Z  ·  "+layers[scope],"正值偏强 / 负值偏弱"]
  }
  let upper=0,lowerVal=0;
  for(const [v1,v2,v3] of matrix){upper=Math.max(upper,v1,v2,v3);lowerVal=Math.min(lowerVal,v1,v2,v3)}
  const sy=p=>bottom-(p-lowerVal)/(upper-lowerVal||1)*(bottom-lower);
  let offset=left;caption.forEach((s,k)=>{label(c,s,offset,bt+26,[muted,gold,blue,teal][k]);offset+=c.measureText(s).width+18});
  line(c,left,sy(0),right,sy(0),grid);
  for(const v of new Set([upper,lowerVal]))label(c,this.osc==="vol"?vol(v):fmt(v,3),right+8,sy(v));
  matrix.forEach((r,i)=>{
   const col=(this.osc==="vol"?arr[i].c>=arr[i].o:r[2]>=0)?up:dn;
   c.fillStyle=col+"b0";c.fillRect(x(i+a)-width/2,sy(0),width,sy(r[2])-sy(0));
   if(i&&this.osc==="macd"&&r[0]!=null)for(let j=0;j<2;j++)line(c,x(i+a-1),sy(matrix[i-1][j]),x(i+a),sy(r[j]),j?blue:gold,1.3)
  });
  if(this.cursor){
   const {x:cx,y:yy}=this.cursor,xx=x(cur);
   line(c,xx,top,xx,bottom,"#aabbcc99",1,[4,4]);line(c,left,yy,right,yy,"#aabbcc99",1,[4,4]);
   if(yy<bt){box(c,right,yy-10,w-right,20,"#384758");label(c,fmt(max-(yy-top)/(bt-top)*(max-min)),right+6,yy,"white")}
   const tagX=limit(xx,56,w-56);box(c,tagX-54,bottom+2,108,22,"#384758");label(c,dateShort(row.t),tagX,bottom+13,"white","center");
   const hit=this.hits.find(q=>Math.abs(q.x-cx)<q.w/2+4&&Math.abs(q.y-yy)<12);
   if(hit){
    let t=$("tip"),s=hit.s;t.style.left=limit(cx+20,5,w-280)+"px";t.style.top=limit(yy+19,0,h-145)+"px";
    const peers=labelPeers(s,confirmation);
    t.innerHTML=hit.title+" · "+fmt(s.price)+"<br>极值 "+(s.pivot||bars[s.i].t)+"<br>"+(peers.length>1?peers.map(p=>p.source+" 确认 "+p.confirmed.slice(0,16)).join("<br>"):D.candidates.includes(s)?"候选，可能失效":"确认 "+(s.confirmed||D.meta?.closedAt[s.at]||bars[s.at].t))+"<br>"+s.reason;
   }
  }
 }
}

