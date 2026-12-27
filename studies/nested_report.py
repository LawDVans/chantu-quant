"""Offline summaries. Win probability is computed per closed trade."""
import csv
import json
from math import prod
from statistics import mean,median
from collections import Counter
from strategies.nested import EARLY,STYLES
from studies.second_report import table,pct

STYLE={s:s for s in STYLES}
STYLE["formal"]="全部严格二买"


def row(r,group,key):
    return next(s for s in r[group] if s["rule"]==key)


def totals(runs,group,key):
    rows=[row(r,group,key) for r in runs if group in r]
    trades=[t['ret'] for d in rows for t in d['trades']]
    n=len(trades)
    return [sum(d['raw'] for d in rows),sum(d["conflicts"] for d in rows),n,
            pct(sum(t>0 for t in trades)/n if n else None),pct(mean(trades) if n else None),
            pct(median(trades) if n else None),sum(bool(d['position']) for d in rows)]


def lead(runs,key):
    alerts=[a for r in runs for a in r.get('alerts',[]) if a['rule']==key]
    return precision(alerts)


def precision(alerts):
    resolved=[a for a in alerts if a['state']!='观察中']
    matched=[a for a in resolved if a['state']=='正式确认']
    prices=[a['earlierPrice'] for a in matched if a['earlierPrice'] is not None]
    return [len(alerts),len(matched),len(resolved)-len(matched),len(alerts)-len(resolved),
            pct(len(matched)/len(resolved) if resolved else None),
            sum(a["sameLow"] for a in matched),median(a["lead"] for a in matched) if matched else "—",
            pct(median(prices) if prices else None)]


def comparison(runs,group,names):
    return table("方案|触发|顶预警冲突|平仓|胜率|每笔均值|每笔中位数|持有",
                 [[name,*totals(runs,group,key)] for key,name in names.items()])


def chain(runs,group,key,code,tf):
    rows=[row(r,group,key) for r in runs if r['code']==code and r.get('tf','1m')==tf and group in r]
    if not any(d["total"] is not None for d in rows):
        return "—"
    n=sum(d['count'] for d in rows)
    return str(n)+" 笔 / "+pct(prod(1+(d['total'] or 0) for d in rows)-1)+("*" if any(d["position"] for d in rows) else "")


def by_market(runs,group,names):
    return table("方案|BTC 15 分钟|ETH 15 分钟|BTC 1 小时|ETH 1 小时|BTC 4 小时|ETH 4 小时",
                 [[name,*[chain(runs,group,k,code,tf) for tf in ("15m","60m","4h") for code in ("BTCUSDT","ETHUSDT")]] for k,name in names.items()])


def recursive_report(folder):
    from studies.recursive_second import NAMES
    path=folder/"同源递归.json"
    if not path.exists():
        return "<p>尚无同源递归结果。运行 python -m studies.recursive_second --online 后可查看。</p>"
    runs=sorted(json.loads(path.read_text(encoding="utf8")),key=lambda r:(r["start"],r["code"]))
    alerts=[s for r in runs for s in r['alerts']]
    cases=[s for r in runs for s in r["cases"]]
    hit=sum(s["confirmed"] is not None for s in alerts)
    coverage=pct(hit/len(cases) if cases else None)
    armed=sum(row(r,"rows","arm")["raw"] for r in runs)
    base=pct(len(cases)/armed if armed else None)
    early=totals(runs,"rows","lower")
    formal=totals(runs,"rows","formal")
    matched=precision(alerts)
    html=[f"""<h2>同一条分钟走势，次级别能否提前发现上级二买？</h2>
    <p><strong>直接在背驰后入场</strong>　{early[2]} 笔平仓，胜率 {early[3]}，平均每笔 {early[4]}。<br>
    <strong>等待正式二买</strong>　{formal[2]} 笔平仓，胜率 {formal[3]}，平均每笔 {formal[4]}。</p>
    <p>背驰提示中已有结局的样本有 {matched[4]} 后来形成二买。作为参照，全部 {armed} 个可观察回调中已有 {base} 形成二买。这个比例衡量结构匹配，与平仓胜率分开看。</p>
    <p>2019 年 1 月至 2026 年 5 月，按 UTC 月包取数。两币共 {sum(r['n'] for r in runs):,} 根分钟线，{len(runs)} 个独立片段，{sum(r['checks'] for r in runs)} 次在提示当下截断重算。按自然季度和数据缺口重新开始，2020 年末在 12 月另起一段。月份覆盖不代表始终持仓。</p>
    <p>从同一条 K 线序列的锁定笔和中枢递归出上一级，要求每条升级走势内部存在中枢。上一级出现一买，首次反弹端点可见且一买未破，才接受回调内部第一个已锁定的下级底背驰。进入段、中枢及离开段都要在回调内。首次提示时仍在其低点以上或同价，且上级二买尚未确认。</p>
    <p>上级一买 {sum(r['firsts'] for r in runs)} 次，正式二买 {len(cases)} 次。提前找到 {hit} 次，覆盖 {coverage}。命中指同一锚点后来形成正式二买。精确同价另列。提前量及开盘价差只对匹配样本取中位数。负价差表示早入场的下一开盘价较低。</p>"""]
    html.append(table("首个背驰|提示|匹配|失效|观察中|命中率|同低点|提前分钟|开盘价差",
                [[name,*precision([s for s in alerts if not label or s['label']==label])]
                 for name,label in (("全部",None),("趋势","趋势背驰"),("盘整","盘整背驰"))]))
    html.append("<p>回测统一在下一分钟开盘成交，出现下级首个锁定顶背驰即在下一分钟开盘卖出。失败提示也能触发交易。每行独立持仓，重复信号不加仓。各类型平仓数量之和可能超过合并策略。每笔均值为扣除费用和滑点后的算术平均。</p>")
    html.append("<p>等上级确认的两组以正式二买为入场信号，按之前有无背驰分组。反弹相对涨速不低于前一笔相对跌速为强，确认前回吐不超过反弹的一半为浅。分型只在正式确认时确定。</p>")
    html.append(comparison(runs,"rows",NAMES).replace("顶预警冲突","顶背驰冲突"))
    html.append(table("分币种累计|BTC 平仓 / 净盈利率|ETH 平仓 / 净盈利率",
                [[name,*[chain(runs,"rows",key,code,"1m") for code in ("BTCUSDT","ETHUSDT")]]
                 for key,name in NAMES.items()]))
    html.append("<p>按同一币种逐段链接净值。星号表示有片段结束时仍持仓，按末收盘估值。各段不跨缺口或季度续仓。成交太少的高胜率类型需要更多样本复核。</p>")
    scores=[]
    for key,name in NAMES.items():
        values=sorted(t["ret"] for r in runs for t in row(r,"rows",key)["trades"])
        scores.append([name,*[v for code in ("BTCUSDT","ETHUSDT")
                            for v in totals([r for r in runs if r["code"]==code],"rows",key)[2:5]],
                       pct(values[-1] if values else None),pct(mean(values[:-1]) if len(values)>1 else None)])
    html.append("<h3>两币表现是否一致，结果是否依靠单笔大赚？</h3>"+table(
        "方案|BTC 平仓|胜率|均值|ETH 平仓|胜率|均值|两币最高单笔|去掉最高一笔后均值",scores))
    for batch in ("原研究月份","较早月份","补充核对"):
        subset=[r for r in runs if r['batch']==batch]
        if subset:
            html.append(f"<details><summary>{batch}　{subset[0]['start'][:7]} 起，分段核对</summary>"+
                        comparison(subset,"rows",NAMES).replace("顶预警冲突","顶背驰冲突")+"</details>")
    headers="品种|一买极值时间|反弹高点时间|下级极值时间|下级极值|背驰类型|提示收盘|结果|上级确认收盘|提前分钟|同低点|开盘价差"
    lines=[[r['code'],s['firstTime'],s['peakTime'],s['lowTime'],s['price'],s['label'],s['atClose'],s['state'],
            s.get('confirmedClose','—'),s['lead'] if s['lead'] is not None else '—',
            ('是' if s['sameLow'] else '否') if s['lead'] is not None else '—',pct(s['earlierPrice'])]
            for r in runs for s in r['alerts']]
    html.append("<details><summary>逐条核对提前信号和失效记录</summary>"+table(headers,lines)+"</details>")
    ledger=[[r['code'],s['style'],s['firstTime'],s['turnTime'],s['price'],s['confirmTime'],round(s['speed'],3),pct(s['depth']),s["prior"]]
            for r in runs for s in r['cases']]
    trades=[[r['code'],d['name'],r['start'],r['end'],s['start'],s['entry'],s['end'],s['exit'],pct(s['ret'])]
            for r in runs for d in r['rows'] for s in d['trades']]
    for file,cols,rows in (("同源提前信号",headers,lines),
                        ("同源正式二买","品种|分型|一买极值时间|二买极值时间|二买价|确认收盘|反弹速度比|回吐|有提前背驰",ledger),
                        ("同源平仓明细","品种|策略|分段开始|分段结束|买入时间|买入价|卖出时间|卖出价|扣费净收益",trades)):
        with (folder/(file+".csv")).open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.writer(f)
            writer.writerow(cols.split("|"))
            writer.writerows(rows)
    return "".join(html)


def report(rs,folder):
    main=[r for r in rs if not r['batch'].startswith("较早") and r['tf']!='1d']
    earlier=[r for r in rs if r['batch'].startswith("较早")]
    daily=[r for r in rs if r["tf"]=="1d"]
    runs=main+earlier
    html=["""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>缠图 · 二买分型与次级别背驰</title><style>
    body{background:#0b121c;color:#e4ecf7;margin:32px auto;padding:0 16px;max-width:1180px;font:15px/1.75 'Microsoft YaHei',sans-serif}
    h1{font-size:26px}h2{color:#70dfcc;font-size:20px;margin:25px 0 8px}small{color:#6fe0cc;letter-spacing:2px}
    p{margin:8px 0 14px;color:#b6c3d4}summary{cursor:pointer;color:#a0caff;padding:10px 0}div{overflow:auto;border:1px solid #28394b;border-radius:10px;margin:12px 0}
    table{min-width:100%;font-size:14px;text-align:right;border-collapse:collapse;white-space:nowrap;background:#111c29;font-variant-numeric:tabular-nums}
    th,td{padding:9px 12px;border-bottom:1px solid #293848}th{background:#172638;color:#b8cce2}td:first-child,th:first-child{text-align:left}tr:hover{background:#183535}
    </style><small>缠图 2.0　/　BTCUSDT 与 ETHUSDT · 现货</small><h1>二买分型与回调内部的动力背驰</h1>
    <p>第一组在同一条走势中递归级别，第二组观察不同 K 线周期内的分钟笔。两组行情有重叠，退出信号也不同，请分开阅读。均为现货历史实验，单边费用 3 个基点，滑点 2 个基点。展示时间为 UTC+8。</p>"""]
    html.append(recursive_report(folder))
    html.append("<h2>分周期观察　用分钟笔观察回调内部</h2><p>原研究使用 15 分钟、1 小时、4 小时。较早复核取 2019 年 1 月至 2020 年 11 月的 15 分钟与 1 小时。日线单列。</p>")
    html.append(f"<p>已核对 {sum(r['eligible'] for r in runs)} 个一买后的首次回调窗口，含后续失败的情形。各组共 {sum(r['checks'] for r in rs)} 次历史截断复算。分钟资料逐段核对父 K 线开高低收，UTC+8。</p>")
    html.append("""<h2>01　哪类正式二买表现较好？</h2>
    <p>反弹与前一下跌分别按相对价格位移除以持续根数。反弹速度不低于前跌速归强，否则归弱。反弹高点到确认时最低价回吐反弹幅度不超过一半归浅，否则归深。四类互斥，使用同一原始顶预警退出。持仓不再重复买入，同根冲突优先退出。</p>""")
    for title,subset in (("合并观察",runs),("原研究",main),("较早复核",earlier)):
        html.append("<h3>"+title+"</h3>"+comparison(subset,"rows",STYLE))
        html.append(by_market(subset,"rows",STYLE))
    html.append("""<p>分市场表格显示已平仓笔数 / 分段链接净盈利率。表内同币、同周期的各段净值因子连乘。缺口不持仓，星号表示至少一段期末持仓按收盘估值，未扣假设平仓费。各币和周期不能相加。破折号表示无成交。每笔均值是逐笔净收益的算术平均。</p>
    <details><summary>查看日线单独结果</summary>"""+comparison(daily,"rows",STYLE)+"</details>")
    html.append("""<h2>02　提前多久，是否真能等到正式二买？</h2>
    <p>先等一买和反弹端点可见，首次回调持续守住一买。用反弹高点以后的分钟笔寻找两次下探和中间三笔重合。后一次创新低且动力减弱，再检验反向推动。底分型允许候选端点，锁笔要求内部端点已固定。严格早于正式二买才算先行，失效信号照样计入。内部结构是次级别的实验代理。</p>
    <p>匹配按同一一买锚点。命中率分母是已经结束的提示数。同低点要求提前判断和最终二买极值相同。提前根数及开盘价差均为匹配样本的中位数，负价差表示先行时的下一开盘价更低，不等于盈利。</p>""")
    for title,subset in (("合并观察",runs),("原研究",main),("较早复核",earlier)):
        html.append("<h3>"+title+"</h3>"+table("观察方式|提示|匹配|失效|观察中|命中率|同低点|提前根数|开盘价差",
                    [[EARLY[k],*lead(subset,k)] for k in ("arm","tip","locked")]))
        html.append(comparison(subset,"early",EARLY))
        html.append("<details><summary>查看提前方案各币种与周期盈利率</summary>"+by_market(subset,"early",EARLY)+"</details>")
    counts=sum((Counter(r["recursive"]) for r in runs),Counter())
    html.append(f"""<p>另用同一序列内的上一级一买和笔级背驰交叉检查。上一级共有 {counts['firsts']} 个一买、{counts['seconds']} 个严格二买，内部背驰先行 {counts['early']} 次、匹配 {counts['matched']} 次。单独统计以保留结构级别与采样周期的区别。</p>
    <h2>03　预警冲突与成交口径</h2>
    <p>正式二买与顶预警撞在同一根时默认跳过。解除策略保留无冲突入场，有冲突时等收盘突破该预警高点，若先跌破二买低点、再次预警或下一笔锁定则放弃。先行组合在已经触发且无冲突时用早信号，其他情况退回正式确认。每笔入场只按信号出现时的证据决定。</p>
    <p>收盘决定、下一根父 K 线开盘成交，单边费用 3 bp，滑点 2 bp。各方案独立、满仓无杠杆，未平仓不计胜率。样本之间存在相关性，较早复核属于历史对照。规则尚未独立前瞻验证，不宜将少数成交的排名当作未来收益预测。</p>""")
    html.append("</html>")
    (folder/"次级别与二买类型.html").write_text("".join(html),encoding="utf8")
    for kind in ("分组收益","提前信号","正式二买"):
        with (folder/(kind+".csv")).open("w",encoding="utf-8-sig",newline="") as f:
            out=csv.writer(f)
            fields={"分组收益":["分组","方案","触发","同根冲突","平仓","胜率","累计净盈利率","平均每笔","持有"],
                    "提前信号":["信号","一买时间","决定时刻","结构","内部低点时间","低点","同根冲突","结局","同低点","提前根数","下一开盘差"],
                    "正式二买":["一买时间","一买价","二买极值","确认时刻","反弹相对速度","回吐比例","分类","同根冲突"]}[kind]
            out.writerow(["品种","周期","批次","开始","结束"]+fields)
            for r in rs:
                head=[r[k] for k in ('code','tf','batch','start','end')]
                if kind=="分组收益":
                    for g in ("rows","early"):
                        for s in r.get(g,[]):
                            out.writerow(head+[g,s['name'],s['raw'],s['conflicts'],s['count'],pct(s['win']),pct(s['total']),pct(s['avg']),bool(s["position"])])
                elif kind=="提前信号":
                    for s in r.get('alerts',[]):
                        out.writerow(head+[s['label'],s['firstTime'],s['confirmTime'],s.get("pattern"),s.get('turn'),s['price'],s['conflict'],s['state'],s['sameLow'],s['lead'],pct(s['earlierPrice'])])
                else:
                    for s in r['cases']:
                        out.writerow(head+[s['firstTime'],s['floor'],s['price'],s['confirmTime'],s['speed'],pct(s["depth"]),s["style"],s["conflict"]])
