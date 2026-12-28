"use strict";
const detailTabs=[...layers,"中枢","分型"];
let detailRows=[],detailHeads=[],detailType=1;
$("detailTabs").innerHTML=detailTabs.map((v,i)=>'<button data-k="'+i+'">'+v+'</button>').join("");
function openDetails(kind){
 if(!D)return;
 detailType=kind;
 const k=+$("scope").value,t=i=>D.bars[i].t,close=i=>D.meta.closedAt[i];
 const title=kind===4?layers[k]+"中枢":detailTabs[kind];
 $("detailName").textContent=D.item.name+" · "+periods[D.period]+" · "+title;
 activate("#detailTabs",$("detailTabs").children[kind]);
 const rows=[];
 if(kind<4){
  const pts=D.layers[kind];
  detailHeads=["序号","方向","起点","起价","终点","终价","幅度","确认时间","确认依据"];
  for(let j=pts.length-1;j>0;j--){
   const a=pts[j-1],b=pts[j];if(b.note==="递归断点")continue;
   const reason=kind===0?"分型中心间隔 "+(b.k-a.k)+" 根":b.note;
   rows.push({cols:[j,b.d>0?"向上":"向下",t(a.i),fmt(a.p),t(b.i),fmt(b.p),pct(a.p?(b.p-a.p)/Math.abs(a.p):null),close(b.at),reason],
    target:{i:b.i,at:b.at,from:a.i,p0:a.p,p1:b.p,layer:kind}})
  }
  $("detailHelp").textContent=(kind===0?"笔端点在下一次有效反向成笔时锁定。":"每段上级走势须包含完整下级中枢。递归断点两端不连线。")+" 点击行可在图上核对起点、终点和确认时间。";
 }else if(kind===4){
  detailHeads=["序号","起点","形成确认","ZG 上沿","ZD 下沿","GG 最高","DD 最低","段数","状态","离开确认"];
  const zones=D.zones.filter(z=>z.level===k);
  for(let j=zones.length-1;j>=0;j--){
   const z=zones[j];
   rows.push({cols:[j+1,t(z.i),close(z.at),fmt(z.zg),fmt(z.zd),fmt(z.gg),fmt(z.dd),z.n,z.state,z.brokenAt?close(z.brokenAt):"—"],
    target:{i:z.i,at:z.at,zoneBox:z}})
  }
  $("detailHelp").textContent="取当前结构级别最初三段的重叠区间。外沿会随延伸更新。点击行可查看中枢对应的价格区间。";
 }else{
  detailHeads=["序号","类型","极值时间","极值价","合并 K 线高","合并 K 线低","确认时间","力度"];
  for(let j=D.fx.length-1;j>=0;j--){
   const f=D.fx[j];
   rows.push({cols:[j+1,f.d>0?"顶分型":"底分型",t(f.i),fmt(f.p),fmt(f.hi),fmt(f.lo),close(f.at),f.note],target:{i:f.i,at:f.at,p1:f.p}})
  }
  $("detailHelp").textContent="第三根独立 K 线收盘时确认分型。分型通过成笔条件后才会成为笔端点。";
 }
 detailRows=rows;
 $("saveDetails").disabled=!rows.length;
 $("detailTable").innerHTML=rows.length?table(detailHeads,rows.map((r,i)=>tr(r.cols.map(esc),'data-id="'+i+'"'))):'<div class="empty">当前区间内还没有已确认的'+title+'</div>';
 $("detailTable").scrollTop=0;
 if(!$("inspector").open)$("inspector").showModal()
}
$("detail").onclick=()=>openDetails(+$("scope").value);
$("detailTabs").onclick=e=>{if(e.target.dataset.k!=null)openDetails(+e.target.dataset.k)};
$("saveDetails").onclick=()=>csv(D.item.code+"-"+D.period+"-"+detailTabs[detailType],[detailHeads,...detailRows.map(r=>r.cols)]);
$("detailTable").onclick=e=>{
 const row=e.target.closest("[data-id]");if(!row)return;
 const target=detailRows[+row.dataset.id].target;
 $("inspector").close();chart.jump(target);events()
};

