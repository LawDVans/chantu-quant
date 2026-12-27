"use strict";
(()=>{
 const panel=$("ashPanel"),kind=$("ashKind"),code=$("ashCode"),result=$("ashResult");
 let busy=false,poll=null,revision=0,mode="",payload=null;
 const count=x=>Number(x).toLocaleString("zh-CN");
 const labels={thscode:"股票代码",ticker:"证券代码",name:"名称",last_price:"最新价",price_change:"涨跌额",
  price_change_ratio_pct:"涨跌幅 %",prev_price:"昨收",open_price:"开盘",high_price:"最高",low_price:"最低",
  volume:"成交量（股）",turnover:"成交额",pe_ttm:"市盈率 TTM",pe_mrq:"市盈率 MRQ",ps_ttm:"市销率 TTM",
  pb_mrq:"市净率 MRQ",pcf_ttm:"市现率 TTM",date:"交易日",date_ms:"日期",currency:"币种",period:"报告类型",
  fiscal_year:"年度",fiscal_period:"报告期",report_date_ms:"公告日期",period_end_ms:"期末日期",
  operating_income:"营业收入",operating_costs:"营业成本",net_profit:"净利润",total_assets:"资产总额",
  total_liabilities:"负债总额",ability:"分类",index_id:"指标",value:"数值",continue_day_cnt:"连板天数",
  seal_money:"封单金额",limit_up_time:"涨停时间"};
 function reset(){
  revision++;
  const v=kind.value,pool=v.includes("-pool");
  $("ashDateLabel").hidden=!pool;
  $("ashReportLabel").hidden=v!=="indicators";
  code.disabled=pool||v==="calendar"||v==="facts";
  $("ashHint").textContent=v==="events"?"读取本机事件库":v==="facts"?"显示前 100 只，可导出本地全量":pool?"按交易日读取前 200 条":"使用官方在线接口";
  $("ashLookup").textContent=["forward","backward"].includes(v)?"添加并查看":"查询";
  result.replaceChildren();$("ashExport").hidden=true;
 }
 const toDay=ms=>new Date(Number(ms)+28800000).toISOString().slice(0,10);
 function showRows(data){
  let rows=data.item||[];
  if(data.abilities)rows=data.abilities.flatMap(a=>(a.indicators||[]).map(i=>({报告期:data.report,ability:a.ability,...i})));
  if(!rows.length){result.textContent="该查询暂无数据，请核对交易日或报告期。";return}
  const keys=Array.from(new Set(rows.flatMap(r=>Object.keys(r))));
  const clean=(k,v)=>v==null?"—":k.endsWith("_ms")&&Number(v)>0?toDay(v):typeof v==="object"?JSON.stringify(v):String(v);
  const heads=keys.map(k=>labels[k]||k),values=rows.map(r=>keys.map(k=>clean(k,r[k])));
  const cols=rows.length===1?["项目","数值"]:heads;
  const records=rows.length===1?heads.map((h,i)=>[h,values[0][i]]):values;
  const title=document.createElement("p");
  title.textContent=rows.length+" 条记录"+(data.timestamp?"　接口时间 "+new Date(data.timestamp).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai"}):"");
  const box=document.createElement("div");box.className="ashScroll";
  box.innerHTML=table(cols.map(esc),(kind.value==="facts"?records.slice(0,100):records).map(r=>tr(r.map(esc))));
  result.replaceChildren(title,box);
  $("ashExport").hidden=false;
  $("ashExport").onclick=()=>csv("A股-"+kind.value+"-"+(code.disabled?"市场":code.value),[heads,...values]);
 }
 $("ashLookup").onclick=async()=>{
  reset();const token=revision,v=kind.value;
  $("ashLookup").disabled=true;result.textContent="正在读取…";
  try{
   if(["forward","backward"].includes(v)){
    const d=await api("add",{provider:"ht-"+v,code:code.value,market:"A股",base:"1d",withData:true,rules});
    if(token!==revision)return;
    await catalog();navigate("view");panel.close();await show(d.item.id,null,false,null,d);
    return;
   }
   const data=await api("ashare/lookup",{kind:v,code:code.value,report:$("ashReport").value,date:$("ashDate").value});
   if(token===revision)showRows(data);
  }catch(e){if(token===revision)result.textContent=e.message}
  finally{$("ashLookup").disabled=false}
 };
 kind.onchange=code.oninput=$("ashDate").onchange=$("ashReport").oninput=reset;
 async function status(action=""){
  clearTimeout(poll);
  const controls=[$("ashUpdate"),$("ashFull"),$("ashFacts")];
  controls.forEach(b=>b.disabled=true);
  try{
   const s=await api(action?"ashare/sync":"ashare/status",action?{mode:action}:{});
   const a=s.info,x=a.exchanges||{};
   $("ashAuth").textContent=s.configured?"已配置本机密钥　·　"+(a.time?"最近同步 "+a.time:"等待首次同步"):"填写 .local/同花顺API密钥.txt 后重新打开本页。离线数据不需要密钥。";
   $("ashStats").innerHTML=[["股票目录",a.count],["沪市",x.SH],["深市",x.SZ],["北交所",x.BJ]].map(([t,n])=>"<div><small>"+t+"</small><b>"+count(n||0)+"</b></div>").join("");
   const summary=a.rows?a.first+" 至 "+a.last+"　·　"+count(a.rows)+" 根日线\n"+count(a.coverage)+" 只有日线　·　"+count(a.ready)+" 只可分析　·　"+count(a.actions)+" 条除权除息事件":"首次使用请点击全量同步";
   $("ashStatus").textContent=[summary,s.stage,s.error].filter(Boolean).join("\n");
   $("ashStatus").classList.toggle("ashWarn",!!s.error);
   $("ashUse").disabled=!a.count;
   $("ashUpdate").disabled=!a.rows||s.running||!s.configured;
   $("ashFacts").disabled=!a.rows||s.running||!s.configured;
   const latest=s.latest;
   $("ashLatest").textContent=(latest?latest.time+" 采集完成　·　有价格 "+count(latest.prices)+" 只　·　有估值 "+count(latest.valuations)+" 只。":"尚未同步快照。")+"每 100 只一批，约 "+(2*Math.ceil((a.count||0)/100))+" 次请求。快照不参与回测。";
   $("ashFull").disabled=s.running||!s.configured;
   if(!mode&&a.last){$("ashDate").value=a.last;$("ashReport").value=(Number(a.last.slice(0,4))-1)+"-4";mode=a.last}
   if(s.running){busy=true;poll=setTimeout(status,1600)}
   else if(busy){
    busy=false;
    if(!s.error){
     await catalog();
     if(D?.item.provider==="hithink"&&items.some(i=>i.id===D.item.id))await show(D.item.id,D.period,true);
     toast(s.stage||"A 股数据已更新");
    }
   }
   const missing=items.filter(i=>i.provider==="hithink"&&i.n<2);
   $("ashMissing").hidden=!missing.length;
   $("ashMissing").querySelector("p").textContent=missing.map(i=>i.code+" "+i.name+"（"+i.n+" 根）").join("　");
  }catch(e){$("ashStatus").textContent=e.message;controls.forEach(b=>b.disabled=false)}
 }
 $("ashUse").onclick=async e=>{
  e.stopPropagation();
  panel.close();navigate("view");
  $("find").value="";focusOnly=false;$("star").classList.remove("active");$("market").value="ashare";
  $("universe").value="ashare";symbols();
  if(D?.item.provider!=="hithink"){
   const stock=items.find(i=>i.id==="ash-600519.SH")||items.find(i=>i.provider==="hithink"&&i.n>1);
   if(stock)await show(stock.id,"1d");
  }
  if(window.innerWidth<=1130)document.querySelector("aside").classList.add("show");
 };
 $("ashFull").onclick=()=>status("full");
 $("ashFacts").onclick=()=>status("facts");
 $("ashUpdate").onclick=()=>status("update");
 $("ashOpen").onclick=()=>{
  const c=D?.item.code||"";
  code.value=/^\d{6}\.(SH|BJ|SZ)$/.test(c)?c:"600519.SH";
  reset();panel.showModal();status();
 };
 panel.onclose=()=>{revision++};
})();
