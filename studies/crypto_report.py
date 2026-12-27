from html import escape
import csv
from strategies.compare import EXITS


def percent(n):
    return "—" if n is None else f"{n:.2%}"


def report(results,folder):
    periods={"15m":"15 分钟","60m":"1 小时","4h":"4 小时","1d":"日线"}
    parts=["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>缠图 2.0 · BTC 与 ETH 策略实验</title>
    <style>body{margin:30px auto;padding:0 18px;max-width:1150px;font:15px/1.7 'Microsoft YaHei',sans-serif;background:#0c131c;color:#dae5ef}
    h1{font-size:26px}h2{font-size:18px;color:#7ae0cd}section{background:#111c29;overflow:auto;border-radius:12px;padding:10px 16px;margin:20px 0}
    div{overflow:auto}p{color:#b0c2d5}table{font-size:14px;border-collapse:collapse;width:100%;white-space:nowrap;font-variant-numeric:tabular-nums}
    td,th{text-align:right;padding:7px 12px;border-bottom:1px solid #283547}th{color:#a9c1d5}td:first-child,th:first-child{text-align:left}
    .gain{color:#ff9398}.loss{color:#5fd5bc}a{color:#7ae0cd}strong{color:#fff}small{color:#9eafc4}
    </style><h1>缠图 2.0　BTC 与 ETH 策略实验</h1>
    <p>币安现货 · UTC+8 · 仅已收盘 K 线 · 以严格笔为基础的结构实验</p>
    <p>每格依次显示<strong>已平仓笔数 / 胜率 / 累计净盈利率</strong>。星号表示期末仍持有，按最后收盘价计入权益。无交易时显示 —。单个品种、周期和策略独立运行，不能跨格加总。</p>
    <p>S01 用 MACD 对照 C01 的动力确认。S02 提前使用趋势衰竭预警，保留被撤销的信号。S05、S06、S07 分别对照 C01、S03、S04，检验上级向上过滤。S08 要求上一级最近的结构转折同向背驰。</p>"""]
    rows=[]
    def table(headers,body):
        return "<div><table><tr>"+"".join("<th>"+h+"</th>" for h in headers)+"</tr>"+"".join(
            "<tr>"+"".join("<td>"+str(c)+"</td>" for c in r)+"</tr>" for r in body)+"</table></div>"
    def metric(s):
        if s["total"] is None:
            return "—"
        cl="gain" if s["total"]>0 else "loss"
        return f'{s["count"]} / {percent(s["win"])} / <b class="{cl}">{percent(s["total"])}</b>'+("*" if s["position"] else "")
    def scenarios(r,key):
        return r["metrics"] if key=="all" else r["alternative"][key]
    highlights=[]
    for k,v in periods.items():
        sample=[r for r in results if r["period"]==k]
        parts.append("<section><h2>"+v+"</h2>")
        for r in sample:
            warning=r["warnings"]
            parts.append(f'<p>{r["symbol"]}　{r["first"]} — {r["until"]}　{r["size"]:,} 根　截断检查 {r["audit"]} 次通过<br>'
                         f'动力预警 {warning["total"]} 次，锁定 {warning["confirmed"]} 次，撤销 {warning["cancelled"]} 次，锁定前平均提前 {round(warning["lead"],1) if warning["lead"] else "—"} 根。'
                         +("已截去时间不连续的早期行情。" if r['gap'] else "")+"</p>")
            for key,label in EXITS.items():
                for s in scenarios(r,key):
                    rows.append([r["symbol"],k,r['first'],r['until'],r["size"],s["id"],s["name"],label,s["count"],percent(s["win"]),percent(s["total"]),percent(s["avg"]),bool(s["position"])])
        for key,label in EXITS.items():
            groups=list(zip(*(scenarios(r,key) for r in sample)))
            if key=="all":
                parts.append("<h3>基准退出 · "+label+"</h3>")
            else:
                parts.append("<details><summary style='cursor:pointer;padding:10px 0;color:#7ae0cd'>切换退出条件 · "+label+"</summary>")
            comparisons=[]
            for group in groups:
                line=[escape(group[0]["id"]+" · "+group[0]["name"]),*map(metric,group)]
                comparisons.append(line)
                if len(group)==2 and all(s['count']>=5 and s['total']>0 for s in group):
                    highlights.append([v,label,*line])
            parts.append(table(["策略",*[r['symbol'] for r in sample]],comparisons))
            if key!="all":
                parts.append("</details>")
        parts.append("</section>")
    parts.insert(1,"<section><h2>值得复核的组合</h2><p>从 4 个周期、9 种入场和 5 种退出搭配中，事后筛选两币各平仓至少 5 笔且累计净盈利率均为正的组合。5 笔只用于剔除极少交易，无法证明有效。每个周期可展开全部退出结果。截断检查覆盖结构和基准退出成交。</p>"+
                 (table(["周期","退出","策略","BTCUSDT","ETHUSDT"],highlights) if highlights else "<p>本轮没有同时符合两项条件的组合。</p>")+"</section>")
    parts.append("""<h2>读数说明</h2><p>单品种无杠杆做多，满仓，下一根开盘成交。基准退出采用任一正式一、二、三卖，其他退出各自独立。顶部动力预警一经出现即触发，即使后续被撤销。双向各收费用 3 bp、滑点 2 bp。胜率只计已平仓净盈利交易。预警的锁定表示端点确认，与盈利无直接等价关系。</p>
    <p>结构级别由相邻走势重叠、离开和回试递归构建。截断检查在固定起点上比较信号、预警状态、级别、成交明细。表内数据用于探索，未做样本外验证。交易次数很少时，胜率波动很大。历史结果不能保证未来收益。</p></html>""")
    (folder/"策略对照.html").write_text("".join(parts),encoding="utf8")
    with (folder/"策略汇总.csv").open("w",encoding="utf-8-sig",newline="") as f:
        out=csv.writer(f)
        out.writerow(["标的","周期","起始","结束","根数","策略","名称","卖出规则","已平仓","胜率","净盈利率","每笔平均","持有"])
        out.writerows(rows)
