"""Static review of paired structural runs, with endpoint-based signal checks."""
import csv
from collections import Counter
import json
from studies.adjacent_report import score
from studies.second_report import table
from studies.calibrate import MODES,KINDS


def header(title):
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · 缠图 2.0</title>
<style>
body{{background:#0b1017;color:#e4ebf5;font:15px/1.8 'Microsoft YaHei',sans-serif;margin:auto;padding:28px 18px;max-width:1160px}}
h1{{font-size:26px;margin:8px 0}}h2{{font-size:18px;margin-top:28px}}p{{color:#b7c7db}}
small,h2,summary{{color:#5addc8}}b{{color:#ffda44}}summary{{cursor:pointer;padding:15px 0}}
div{{overflow:auto;border:1px solid #243244;border-radius:10px;max-height:650px}}
table{{width:100%;border-collapse:collapse;background:#101823;font-size:14px;white-space:nowrap;font-variant-numeric:tabular-nums}}
th,td{{text-align:right;padding:9px 13px;border-bottom:1px solid #243244}}
th{{color:#becfe3;background:#17273a;position:sticky;top:0}}th:first-child,td:first-child{{text-align:left}}
tr:hover{{background:#183436}}</style>
<small>缠图 2.0　/　BTCUSDT 与 ETHUSDT　·　币安现货公开行情</small><h1>{title}</h1>
<p>归档月份为 UTC 2019 年 1 月至 2026 年 5 月。表内时间为 UTC+8。遇行情缺口独立起算，持仓不跨缺口。单边手续费 0.03%，滑点 0.02%，收盘确认后下一开盘模拟成交。</p>"""


HEAD="市场|二买信号|平仓|未平仓|胜率|每笔均值|每笔中位数|平仓累计|含末值累计"
NOTE="""<p>每个品种分别连乘净收益。含末值累计将未平仓按末收盘价估值，不扣假设退出费。胜率只统计已平仓且扣费后的结果。两币合计按交易笔数统计，未合并资金。历史样本只供研究。</p>"""


def scores(runs,select):
    return [score([select(r) for r in runs if code=="两币逐笔" or code==r["code"]],code)
            for code in ("BTCUSDT","ETHUSDT","两币逐笔")]


def export(path,caption,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(caption.split("|"))
        w.writerows(rows)


def describe(rows,key):
    hist=Counter()
    for r in rows:
        hist.update({int(k):n for k,n in r["lag"].items()})
    n=sum(hist.values())
    def quantile(q):
        seen=0
        for lag,count in sorted(hist.items()):
            seen+=count
            if seen>=q*n:
                return lag
        return "—"
    return [n,*(sum(c[key][k] for c in rows) for k in ("common","added","lost","early","late")),
            quantile(.5),quantile(.9)]


def report(runs,folder):
    parts=[header("六类买卖点校准与逐段复核"),
           f"<p>共 {sum(r['n'] for r in runs):,} 根一分钟 K 线，{len(runs)} 个连续区间。每段输入相同，分步改变分型确认、成笔间距和趋势判别，保留每一步的对照结果。</p>",
           """<h2>哪些点会画在图上</h2>
<p>按第 17、20、21、24、33、35、62、65、83、101 课及 2007 年 9 月 18 日修订笔法核对。分型第三根独立 K 线收盘即可辨认。笔端仍须反向成笔才能锁定。中枢取连续三段交集，先固定上下沿，回到中枢后才纳入离开段的波动范围。</p>
<p>一类点要求两个同向分离的中枢、新极值和动力衰减。二类点只看一类点后首次反向运动完成后的第一次回试。三类点核对离开后第一次回试与中枢边界。可以同点兼具不同类别。比较至确认前的影线、动力衰减量化及笔代最低级走势均属程序约定。确认间隔反映等待时间，不能按极值价假设成交。</p>"""]
    check=folder/"信号复核.json"
    if check.exists():
        records=json.loads(check.read_text(encoding="utf8"))
        if [(r["code"],r["start"],r["end"]) for r in runs]!=[(r["code"],r["start"],r["end"]) for r in records]:
            raise ValueError("核对与回测区间不同，请重新运行 studies.verify_calibration")
        rows=[]
        for level in range(4):
            stats=sum((Counter(r["checks"][level]) for r in records),Counter())
            rows.append(["L"+str(level),stats["boxes"],stats["signals"],stats["yellow"],stats["rejected"]-stats["yellow"]])
        count=sum(r[3] for r in rows)
        parts.extend([f"""<p><b>黄色二买共 {count:,} 个</b>。首次回调端点严格低于对应的一买低点时标黄，相等时仍须检查影线。黄色只供观察，未计入正式信号或成交。逐点依据见同目录《黄色二买复核.csv》。</p>
<h2>由锁定端点重建六类信号</h2><p>按端点序列重新核对中枢区间、动力比较、越界及确认时间，并比对交易账本。一致性校验共用底层端点和力度计算，不能证明与人工划分完全一致。</p>""",
            table("结构层|中枢|正式六类点|黄色二买|其他未通过的二三类候选",rows)])
    parts.append("<h2>校准版与原版的同点比较</h2><p>按品种、区间、结构层、类别、极值时间和价格配对。提前和延后只统计两版共有的记录，末两列为校准后从极值到确认相隔的一分钟 K 线根数。新增或消失表示口径改变，不能直接当作原版漏标或误标。</p>")
    caption="类别|校准后|共同|新增|仅旧版|提前|延后|间隔中位数|间隔 P90"
    cells=[s for r in runs for s in r["models"]["calibrated"]["signals"]]
    for level in (None,0,1,2,3):
        rows=[[k,*describe([s for s in cells if s["kind"]==k and level in (None,s["level"])],"base")] for k in KINDS]
        if level is None:
            parts.append(table(caption,rows))
            print(rows)
        else:
            parts.append(f"<details><summary>展开 L{level} 明细</summary>"+table(caption,rows)+"</details>")
    parts.append("<h2>分步对照 · 每一步与上一步相比</h2>")
    for name,label in list(MODES.items())[1:]:
        cells=[s for r in runs for s in r["models"][name]["signals"]]
        parts.append("<details><summary>"+label+"</summary>"+table(caption,
            [[k,*describe([s for s in cells if s["kind"]==k],"change")] for k in KINDS])+"</details>")
    parts.append("<h2>结构分级回测 · L1 二买进入，L0 一卖退出</h2><p>本表从一分钟走势递归，与一小时买入的时间周期方案分别统计。</p>")
    for name,label in MODES.items():
        data=scores(runs,lambda r:r["models"][name]["rows"][0])
        print(label,data)
        parts.append("<p>"+label+"</p>"+table(HEAD,data))
    parts.append(NOTE+"<p>同目录《信号变化.csv》列出 L0 一卖及 L1 至 L3 全六类的变化。正数代表提前的分钟数，负数代表推迟。确认列为对应 K 线的开盘时间，实际决定在收盘时。</p></html>")
    (folder/"六类买卖点校准.html").write_text("".join(parts),encoding="utf8")
    export(folder/"信号变化.csv","品种|层号|类别|极值时间|价格|原确认K线|新确认K线|提前分钟数或变化",
           ([r["code"],*s] for r in runs for s in r["changes"]))
