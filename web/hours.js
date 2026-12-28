"use strict";
let hourOptions=null,hoursBusy=false;
const hourPanel=$("hoursPanel");
function hoursItem(){return items.find(i=>i.id===$("hoursSymbol").value)}
function hoursPeriod(){return D?.item.id===$("hoursSymbol").value?D.period:hoursItem().base}
function hoursValue(){
 const kind=$("hoursKind").value;
 return kind==="auto"?{kind}:{kind,windows:$("hoursWindows").value.trim(),roll:$("hoursRoll").checked,closed:$("hoursClosed").value.trim()}
}
function setupHours(){
 const item=hoursItem();
 const current=item.id===D?.item.id?D.hours:null;
 const setting=current?.selected||item.hours||{kind:"auto"};
 $("hoursKind").value=setting.kind;
 $("hoursWindows").value=setting.windows||current?.windows||"09:30-11:30,13:00-15:00";
 $("hoursRoll").checked=!!setting.roll;
 $("hoursClosed").value=setting.closed||"";
 updateHours();
 if(current)renderDays(current,true);
}
function updateHours(){
 const value=hoursValue(),custom=value.kind==="custom",auto=value.kind==="auto";
 $("hoursError").textContent="";
 $("customWindows").hidden=!custom;
 $("closedLabel").hidden=auto;
 const preset=hourOptions[value.kind];
 const windows=custom?value.windows:preset?.windows;
 $("hoursHint").textContent=auto?"自动 · 优先采用本机接口配置，其次按市场处理":(windows||"请填写交易时段").replaceAll(",","   /   ")+((custom?value.roll:preset?.roll)?"  ·  周末顺延":"");
 $("hoursSummary").innerHTML='<p class="hoursEmpty">选择「预览效果」查看'+periods[hoursPeriod()]+'数据。预览不会保存设置。</p>';
}
function renderDays(h,current=false){
 const badge=current?"当前生效":"尚未保存";
 const groups=[["原始 K 线",h.original],["时段外",h.filtered],["时段内缺口",h.gaps],["跳过合成组",h.omitted]];
 const rows=h.recent.map(r=>tr([esc(r.day),esc(dateShort(r.start)),esc(dateShort(r.end)),r.count]));
 const desc=h.intraday?"时间为每根 K 线起点。缺口统计同一交易日内不连续的区间，休息时段不计入。":h.original&&h.base!==hoursPeriod()?"仅显示已合成的完整周期。":"源站已提供该周期，切换到分钟线可检查日内划分。";
 $("hoursSummary").innerHTML='<div class="row space"><strong>'+esc(h.name)+' · '+periods[hoursPeriod()]+'</strong><span>'+badge+' · '+h.output+' 根</span></div>'+
    '<div class="hourWindow">'+esc(h.origin)+'　'+esc(h.windows.replaceAll(",","   /   "))+'</div>'+
    '<div class="hourStats">'+groups.map(([name,value],i)=>'<div><small>'+name+'</small><b class="'+(i&&value?"gold":"")+'">'+value+'</b></div>').join("")+'</div>'+
    '<div class="hourTable">'+table([h.intraday?"交易日":"日期","首根","末根","根数"],rows)+'</div>'+
    (h.gaps?'<details class="gapList"><summary>查看最近 '+h.gapSamples.length+' 处缺口前后的时间</summary>'+
      h.gapSamples.map(g=>'<div>'+esc(g.before)+' → '+esc(g.after)+'</div>').join("")+'</details>':"")+'<p>'+desc+'</p>'
}
$("hoursButton").onclick=async()=>{
 if(!items.length)return toast("请先读取行情列表");
 try{
  if(!hourOptions)hourOptions=await api("hour-options");
  $("hoursSymbol").innerHTML=items.filter(i=>i.provider!=="binance").map(i=>opt(i.id,i.name+" · "+i.code)).join("");
  $("hoursKind").innerHTML=opt("auto","自动匹配")+Object.entries(hourOptions).map(([k,v])=>opt(k,v.name)).join("")+opt("custom","自定义时段");
  $("hoursSymbol").value=D?.item.id||items[0].id;
  setupHours();hourPanel.showModal()
 }catch(e){toast(e.message)}
};
$("hoursSymbol").onchange=setupHours;
$("hoursKind").onchange=updateHours;
for(const k of ["hoursWindows","hoursRoll","hoursClosed"])$(k).oninput=updateHours;
$("hoursClose").onclick=()=>hourPanel.close();
hourPanel.oncancel=e=>{if(hoursBusy)e.preventDefault()};
async function applyHours(action){
 if(hoursBusy)return;
 const item=hoursItem(),period=hoursPeriod(),timeline=D?.timeline&&D.item.id===item.id;
 const btn=action==="save"?$("hoursSave"):action==="reset"?$("hoursReset"):$("hoursPreview");
 const label=btn.textContent;
 $("hoursError").textContent="";
 hoursBusy=true;btn.textContent="处理中…";
 const controls=Array.from($("hoursForm").elements);controls.forEach(el=>el.disabled=true);
 try{
  const result=await api("hours",{id:item.id,period,action,hours:hoursValue()});
  if(action==="preview"){renderDays(result);return}
  item.hours=action==="reset"?{kind:"auto"}:result.hours.selected;
  hourPanel.close();
  scanResults=[];scanning=false;$("scanRows").innerHTML="";$("scanInfo").textContent="交易时段已更新，请重新扫描";
  clearTest();
  const ok=await show(item.id,timeline?"time":period,false,null,action==="reset"?null:result);
  if(ok)toast(action==="reset"?"已恢复自动匹配":"已保存该品种的交易时段")
 }catch(e){$("hoursError").textContent=e.message}
 finally{hoursBusy=false;btn.textContent=label;controls.forEach(el=>el.disabled=false)}
}
$("hoursPreview").onclick=()=>applyHours("preview");
$("hoursReset").onclick=()=>applyHours("reset");
$("hoursForm").onsubmit=e=>{e.preventDefault();applyHours("save")};

