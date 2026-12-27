"""Static, independent runs. Do not pool capital across markets."""
import csv
from math import prod
from statistics import mean,median
from studies.second_report import table,pct


def score(rows,code):
    trades=[t for row in rows for t in row["trades"]]
    vals=[t["ret"] for t in trades]
    n=len(vals)
    return [code,sum(s["raw"] for s in rows),n,sum(bool(s["position"]) for s in rows),
            pct(sum(v>0 for v in vals)/n if n else None),pct(mean(vals) if n else None),
            pct(median(vals) if n else None),pct(prod(1+v for v in vals)-1 if n and code!="两币逐笔" else None),
            pct(prod(1+(s["total"] or 0) for s in rows)-1 if code!="两币逐笔" and any(
                s["total"] is not None for s in rows) else None)]


def report(runs,folder):
    html=["""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>缠图 · 本级二买与次级一卖</title><style>
body{margin:auto;max-width:1160px;padding:32px 18px;background:#0b111b;color:#e8eff7;font:15px/1.75 'Microsoft YaHei',sans-serif}
h1{font-size:26px}h2{font-size:18px;margin-top:28px}p{color:#b5c6d4}small,h2,summary{color:#69decb}
summary{cursor:pointer;padding:12px 0}div{overflow:auto;border:1px solid #29394b;border-radius:10px}
table{border-collapse:collapse;min-width:100%;background:#111c28;font-size:14px;white-space:nowrap;font-variant-numeric:tabular-nums}
td,th{padding:10px;text-align:right;border-bottom:1px solid #253242}th{color:#bccfe3;background:#182636}
td:first-child,th:first-child{text-align:left}tr:hover{background:#153439}</style>
<small>缠图 2.0　/　币安现货　·　BTCUSDT 与 ETHUSDT</small>
<h1>本级二买入场，次级别首次一卖退出</h1>
<p>同一条分钟走势递归分级。L0 以锁定笔为基础。每一条升级走势内部均需有下级中枢。首组三段重叠固定中枢上下沿，离开后回试完全脱离才结束。信号以实际可见收盘为准，下一分钟开盘成交。</p>
<p>本级一买后的首次反弹、首次回调依次完成，至确认时影线不破一买低点。买入后只等下一层的首次正式一卖，要求上升趋势创新高且离开动力衰减。盘整背驰、预警及其他卖点均不退出。遇同根冲突优先退出，持仓不叠加。</p>"""]
    html.append(f"""<p>UTC 2019 年 1 月至 2026 年 5 月，{sum(r['n'] for r in runs):,} 根分钟线，{len(runs)} 个连续区间。按行情缺口重置，不在月末或季末重置。单边费用假设 0.03%，滑点 0.02%。表内时间为 UTC+8。</p>""")
    ledger=[]
    for n in (1,2,3):
        rows=[r["rows"][n-1] for r in runs]
        data=[score([r["rows"][n-1] for r in runs if r["code"]==code],code) for code in ("BTCUSDT","ETHUSDT")]
        total=score(rows,"两币逐笔")
        print(n,data,total)
        html.append(f"<h2>L{n} 本级二买 → L{n-1} 次级一卖</h2>")
        if not total[1]:
            html.append("<p>没有出现本级二买，无法估计胜率或收益。</p>")
            continue
        html.append(table("市场|二买信号|平仓|未平仓|胜率|单笔均值|单笔中位数|仅平仓累计|含末值累计",data+[total]))
        html.append("<p>仅平仓累计按同一币种已完成交易的净值因子连乘。含末值累计另计断档或期末持仓按末收盘价估值，不假定卖出，未扣假设退出费。跨币种只看逐笔统计。没有次级一卖的持仓不计胜率。</p>")
        for run,s in zip(runs,rows):
            for t in s["trades"]+([s["position"]] if s["position"] else []):
                ledger.append([run["code"],f"L{n} → L{n-1}",t["first"],t["firstLow"],t["high"],t["turn"],t["low"],
                               t["start"],round(t["entry"],6),t.get("sellTurn","—"),t.get("top","—"),t.get("end","未平仓"),
                               round(t["exit"],6) if "exit" in t else "—",pct(t.get("ret")),run["end"]])
    titles="品种|本级 → 次级|一买极值时间|一买低点|反弹高点|二买极值时间|二买低点|确认后开仓|买入价|一卖极值时间|一卖高点|确认后平仓|卖出价|净收益|区间结束"
    html.append("<h2>逐笔核对</h2><p>按开仓时间排序。左右滚动查看结构极值和可成交时间。网页研究台中选择「买卖图例」可核对各币的首笔成交。</p>")
    ledger.sort(key=lambda t:t[7])
    html.append(table(titles,ledger))
    html.append("<details><summary>各段起止时间、信号与持仓</summary>"+table(
        "品种|开始|结束（不含）|分钟数|L0 中枢|L1 中枢|L1 二买|L0 一卖|平仓|未平仓",
        [[r["code"],r["start"],r["end"],r["n"],*r["boxes"][:2],s["raw"],s["sellCount"],s["count"],int(bool(s["position"]))]
         for r in runs for s in r["rows"][:1]])+"</details>")
    html.append("<p>本级与次级来自同一条走势的结构关系。最低层采用笔，走势完成及动力比较属于程序判据。以上为历史模拟，无下单功能，不代表未来收益。</p></html>")
    (folder/"本级二买次级一卖.html").write_text("".join(html),encoding="utf8")
    with (folder/"买卖明细.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(titles.split("|"))
        writer.writerows(ledger)
