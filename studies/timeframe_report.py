"""Fixed-clock comparison. Keep the two instruments' capital separate."""
from datetime import datetime
import json
from statistics import mean,median
from studies.calibration_report import header,table,HEAD,NOTE,scores,export
from studies.second_report import pct
from strategies.timeframe import PERIODS


def result(run,m,key="rows"):
    return next(row for row in run[key] if row["minutes"]==m)


def report(runs,folder):
    parts=[header("1 小时二买后，等哪个周期的一卖"),
           f"""<p>共 {len(runs)} 个连续区间，{sum(r["hours"] for r in runs):,} 根完整小时线。用相同的一分钟行情聚合出 15、30、60 分钟 K 线，舍弃不完整的时间桶。三个周期各按自己的笔和中枢生成信号。这里的周期是时间长度，与同一条走势的结构递归分开计算。</p>
<p>同一组 1 小时严格二买，持仓后只等指定周期首次正式一卖。空仓时同一收盘同时出现买卖则跳过，持仓不加仓。没有增加其他交易条件。<b>黄色二买不入场。</b></p>"""]
    ledger=[]
    clocks={}
    for m in PERIODS:
        title="1 小时（对照）" if m==60 else f"{m} 分钟"
        data=scores(runs,lambda run:result(run,m))
        print(title,data)
        parts.append("<h2>"+title+"一卖退出</h2>"+table(HEAD,data))
        clocks[m]={}
        waits=[]
        for run in runs:
            row=result(run,m)
            for t in row["trades"]+([row["position"]] if row["position"] else []):
                if "end" in t:
                    clocks[m][run["code"],t["start"]]=t
                    waits.append((datetime.fromisoformat(t["end"])-datetime.fromisoformat(t["start"])).total_seconds()/86400)
                ledger.append([run["code"],m,t["buyTurn"],t["buyLow"],t["start"],round(t["entry"],6),
                               t.get("sellTurn","—"),t.get("sellTop","—"),t.get("end","未平仓"),
                               round(t["exit"],6) if "exit" in t else "—",pct(t.get("ret")),run["end"]])
        if waits:
            parts.append(f"<p>平仓交易持有天数中位数 {median(waits):.1f} 天，最长 {max(waits):.1f} 天。</p>")
    parts.append(NOTE)
    common=sorted(clocks[30].keys() & clocks[15].keys(),key=lambda key:key[1])
    pairs=[(clocks[30][k]["ret"],clocks[15][k]["ret"]) for k in common]
    if common:
        caption="品种|同一小时入场|30 分钟退出|30 分钟净收益|15 分钟退出|15 分钟净收益"
        data=[[code,start,clocks[30][code,start]["end"],pct(a),clocks[15][code,start]["end"],pct(b)]
              for (code,start),(a,b) in zip(common,pairs)]
        parts.append(f"""<h2>同一次入场的配对比较</h2>
<p>退出时刻会改变下一次能否买入。限定品种、开仓时间相同且两种方案都已平仓，共 {len(common)} 对。其中 30 分钟净收益较高 {sum(a>b for a,b in pairs)} 对，15 分钟较高 {sum(a<b for a,b in pairs)} 对。两组平均每笔分别为 {pct(mean(a for a,b in pairs))} 和 {pct(mean(b for a,b in pairs))}。样本少且排除了未平仓记录，不能据此认定某个周期长期更好。</p>""")
        parts.append(table(caption,data))
        export(folder/"同笔对照.csv",caption,data)
    parts.append("<h2>校准前 · 同一时间周期对照</h2>")
    for m in PERIODS:
        parts.append("<p>"+str(m)+" 分钟退出</p>"+table(HEAD,scores(runs,lambda r:result(r,m,"classic"))))
    caption="市场|一卖周期（分）|二买极值时间|二买低点|开仓|开仓价|一卖极值时间|一卖高点|平仓|平仓价|净收益|区间结束"
    ledger.sort(key=lambda t:t[4])
    parts.append("<h2>全部入场明细</h2>"+table(caption,ledger))
    checks=folder/"截断复核.json"
    if checks.exists():
        counts=json.loads(checks.read_text(encoding="utf8"))
        parts.append(f"<p>截断复核涉及 {sum(counts.values())} 个去重后的实际触发时刻。分别在确认前一根和确认当根重算，对照是否已经出现。完整样本也重新核对每一笔成交。</p>")
    parts.append("</html>")
    export(folder/"交易明细.csv",caption,ledger)
    (folder/"小时二买对照.html").write_text("".join(parts),encoding="utf8")
