"""Offline report. Counts can be pooled descriptively, equity stays per run."""
import csv
from collections import Counter
from statistics import mean,median
from strategies.second import RULES


def pct(v):
    return "—" if v is None else f"{v:.2%}"


def value(row):
    return f'{row["count"]} / {pct(row["win"])} / {pct(row["total"])}'+(" *" if row['position'] else "")


def match(r,kind,rule):
    return next(s for s in r['rows'] if s['kind']==kind and s['rule']==rule)


def aggregates(rs,kind,rule):
    sample=[match(r,kind,rule) for r in rs]
    returns=[t["ret"] for r in sample for t in r["trades"]]
    n=len(returns)
    return [n,pct(sum(t>0 for t in returns)/n if n else None),
            pct(mean(returns) if n else None),sum(bool(a['total'] and a['total']>0) for a in sample),
            sum(bool(a['position']) for a in sample)]


def quality(rs,side,key):
    cells=[r['stats'][side][key] for r in rs]
    n=sum(c["closed"] for c in cells)
    success=sum(c["locked"] for c in cells)
    lead=sum(c["locked"]*(c["lead"] or 0) for c in cells)
    return [n,success,pct(success/n if n else None),round(lead/success,2) if success else "—"]


def table(labels,rows):
    return "<div><table><thead><tr>"+"".join("<th>"+l+"</th>" for l in labels.split("|"))+"</tr></thead><tbody>"+"".join(
        "<tr>"+"".join("<td>"+str(c)+"</td>" for c in row)+"</tr>" for row in rows)+"</tbody></table></div>"


def report(rs,folder):
    parts=["""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>缠图 · 二买与动力退出</title><style>
    body{max-width:1140px;margin:32px auto;padding:0 16px;background:#0b121c;color:#e4ebf4;font:15px/1.7 'Microsoft YaHei',sans-serif}
    h1{font-size:27px}h2{font-size:19px;color:#73dcca;margin-top:32px}p{color:#acbed3;margin:8px 0 12px}
    div{overflow:auto;border:1px solid #273449;border-radius:10px;background:#111c29;margin:12px 0}
    table{border-collapse:collapse;min-width:100%;white-space:nowrap;font-size:14px;text-align:right;font-variant-numeric:tabular-nums}
    th,td{padding:9px 15px;border-bottom:1px solid #213041}th{color:#b7c9dd;background:#162638}
    td:first-child,th:first-child{text-align:left}tr:hover{background:#1a3437}summary{cursor:pointer;color:#9cd6ff;padding:9px 0}
    b{color:#fff}small{color:#6fe0cc;letter-spacing:1px}</style>
    <small>缠图 2.0　/　币安现货 · BTC 与 ETH</small>
    <h1>严格二买，如何配合动力退出？</h1>"""]
    parts.append(f"<p>{len(rs)} 组分开回测 · {sum(r['n'] for r in rs):,} 根已收盘 K 线 · {sum(r['checks'] for r in rs)} 次历史截断复核 · {sum(r['second'] for r in rs)} 个笔级二买信号</p>")
    parts.append("<p>同品种不同周期、两币同期行情存在相关性。合并胜率及每笔收益仅作描述，累计净盈利率在各组分别展示。无交易显示 —，期末持有标 *。报告内的所有规则都属探索性实验。</p>")
    parts.append("<h2>01　同样退出，二买与三买谁更好？</h2>")
    parts.append(table("入场与退出|已平仓|胜率|平均每笔净收益|净盈利组数|未平仓组数",
        [[("二买" if k=="2" else "三买")+" · "+s,*aggregates(rs,k,key)] for key,s in RULES.items()
         for k in ("2","3") if k=="2" or key not in ("confirm","reclaim")]))
    parts.append("<p>同根出现买卖信号，退出优先。「避开原预警冲突」同时避开原始预警和加强预警。「收复反弹高点」等待收盘突破一买后的首次反弹高点，期间跌破二买低点、出现正式卖点或下一端点锁定即失效。</p>")
    intraday=[r for r in rs if r["period"]!="1d"]
    parts.append("<h3>去掉日线后，结论还成立吗？</h3><p>检查少数长持有交易是否主导均值。这里仅保留 15 分钟、1 小时和 4 小时样本，仍含所有亏损交易。</p>")
    parts.append(table("二买方案 · 不含日线|已平仓|胜率|平均每笔净收益|净盈利组数|未平仓组数",
        [[s,*aggregates(intraday,'2',k)] for k,s in RULES.items()]))
    ledger=[s for r in rs for s in r["ledger"]]
    distances=[s["distance"] for s in ledger if s["distance"] is not None]
    if distances:
        parts.append(f"""<h3>从二买低点到可以开仓，价格变了多少？</h3>
        <p>从极值 K 线开盘到确认收盘的间隔中位数为 {median(s['delay'] for s in ledger):g} 根。下一根开盘价相对二买极值的涨幅中位数为 {pct(median(distances))}。极值是结构参考价，不能当作历史成交价。原始顶预警与二买同根 {sum(s['raw'] for s in ledger)} 次，加强顶预警同根 {sum(s['firm'] for s in ledger)} 次。</p>""")
    parts.append("<h2>02　保持每笔二买入场完全相同，只替换退出</h2>")
    pairs=[v for r in rs for v in r["paired"]["trades"]]
    parts.append(table("成对退出|已平仓|胜率|平均每笔净收益|本次收益更高的笔数",
        [[name,len(pairs),pct(sum(v[k]>0 for v in pairs)/len(pairs) if pairs else None),
          pct(mean(v[k] for v in pairs) if pairs else None),sum(v[k]>v[alt] for v in pairs)]
          for k,alt,name in [("raw","firm","原始预警"),("firm","raw","加强预警")]]))
    parts.append(f"<p>同时避开两种预警的同根冲突，两组成交均完成以后才接下一笔。未同时平仓的 {sum(r['paired']['open'] for r in rs)} 对单列。不同退出时间会改变后续可开仓机会，因此此表只用于隔离退出对单笔交易的影响。</p>")
    parts.append("<h2>03　动力预警准不准？</h2><p>加强预警在原始预警当根或随后两根仍有效时，要求反向幅度至少达到原走势的三分之一，且收盘越过前一根的反向边界并收出同向实体。这里只统计笔端点锁定，不能解释成交易胜率。</p>")
    parts.append(table("类型|已结束|最终锁定|端点确认率|锁定前平均提前根数",
        [[name+" · "+label,*quality(rs,s,k)] for name,s in [("顶部","top"),("底部","bottom")] for k,label in [("raw","原始"),("firm","加强")]]))
    parts.append("<h2>04　中枢递归依据</h2>")
    total=sum((Counter(r["parents"]) for r in rs),Counter())
    parts.append(f"<p>第一层上级候选中，{total['已有中枢']} 段包含已识别的下级中枢，{total['内部三段重合']} 段在自身内部找到三段重叠，{total['无完整中枢']} 段缺少依据并断开递归。{sum(r['changed'] for r in rs)} 个二买的上级方向标签发生变化，基础二买时点保持一致。</p>")
    parts.append(table("上级向下时跳过二买 · 加强退出|已平仓|胜率|平均每笔净收益|盈利组数|未平仓组数",
                       [["旧递归",*aggregates([dict(r,rows=[r['legacy']]) for r in rs],"2","parent")],
                        ["核对内部中枢",*aggregates(rs,"2","parent")]]))
    parts.append("<h2>05　逐组回测与盈利率</h2><p>每格按平仓笔数 / 胜率 / 累计净盈利率排列。展开区间可核对全部规则和同根冲突。</p>")
    label=lambda r:r["symbol"][:3]+" · "+r["period"].replace("60m","1h")+" · "+r["batch"]
    parts.append(table("样本|二买 · 原始|二买 · 加强|三买 · 原始|三买 · 加强",[
         [label(r),*[value(match(r,k,t)) for k in ("2","3") for t in ("raw","firm")]] for r in rs]))
    parts.append(table("样本|直接二买 · 原始|收复后 · 原始|收复后 · 加强",[
        [label(r),*[value(match(r,'2',t)) for t in ("raw","reclaim","confirm")]] for r in rs]))
    csvrows=[]
    for r in rs:
        parts.append(f"<details><summary>{label(r)}　{r['start']} 至 {r['end']}　{r['n']:,} 根</summary>")
        lines=[]
        for s in r["rows"]:
            cells=["二买" if s["kind"]=="2" else "三买",s['name'],s['raw'],s["conflicts"],s['filtered'],s['count'],pct(s['win']),pct(s["total"]),pct(s['avg']),"持有" if s["position"] else "空仓"]
            lines.append(cells)
            csvrows.append([r[k] for k in ("symbol","period","batch","start","end")]+cells)
        fields="入场|规则|触发|同根冲突|过滤|平仓|胜率|净盈利率|平均每笔|期末"
        parts.append(table(fields,lines)+"</details>")
    parts.append("""<h2>口径与局限</h2><p>UTC+8，严格二买仅限一买后首次反弹和回调，影线也不能跌破一买。仅用当时已收盘行情，下一根开盘成交。单品种无杠杆满仓，单边费用 3 bp、滑点 2 bp，胜率只计已平仓，期末持仓按最后收盘价估值。</p>
    <p>固定为首轮冻结区间。补充为币安官方 15 分钟归档及整小时合成数据，避开 2023 年 3 月 24 日 20 至 22 时的行情缺口，前后从空仓重新起算。不能将各组收益相加，也不能把多套方案视为独立交易。未做前瞻验证，历史结果不代表未来。</p></html>""")
    (folder/"二买研究.html").write_text("".join(parts),encoding="utf8")
    with (folder/"全方案.csv").open("w",encoding="utf-8-sig",newline="") as f:
        out=csv.writer(f)
        out.writerow(["币种","周期","批次","起始","结束",*fields.split("|")])
        out.writerows(csvrows)
    with (folder/"二买信号核对.csv").open("w",encoding="utf-8-sig",newline="") as f:
        out=csv.writer(f)
        out.writerow(["币种","周期","批次","一买时间","一买低点","首次反弹高点","含影线最低","二买极值时间","二买极值","可见时刻",
                      "极值开盘至确认收盘根数","下一开盘价","开盘距极值","旧上级","校验上级","原顶预警冲突","加强顶预警冲突"])
        for r in rs:
            for s in r['ledger']:
                out.writerow([r['symbol'],r['period'],r['batch'],s['first'],s['low'],s['bounce'],s['extreme'],
                         s['turn'],s['price'],s['confirmed'],s['delay'],s['open'],pct(s['distance']),s['old'],s['parent'],s['raw'],s['firm']])
