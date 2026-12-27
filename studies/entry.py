"""Compare entry timing using the same exits across all three plans."""
import argparse
from collections import Counter
import csv
from datetime import datetime,timezone
import json
from statistics import mean,median

from core.lab import frozen
from core.structure import analyze
from market.archive import EARLIER, SYMBOLS, read, fetch_months, history, stamp, Bar
from strategies.entry import screen,NAMES
from studies.second import OUT,verify_returns
from studies.second_report import pct,table,value


def earlier(code,period):
    """Treat a missing, shortened or misaligned 15m candle as a hard boundary."""
    start=int(datetime(2019,1,1,tzinfo=timezone.utc).timestamp()*1000)
    stop=int(datetime(2020,12,1,tzinfo=timezone.utc).timestamp()*1000)
    step={"15m":900000,"60m":3600000}[period]
    samples={}
    for month in EARLIER:
        for t,last,o,h,l,c,v in read(code,month):
            if not start<=t<stop or t%900000 or t in samples:
                raise ValueError("请核对旧行情的顺序和时间")
            if last==t+899999:
                samples[t]=(o,h,l,c,v)
    bars=[]
    for t in range(start,stop,step):
        group=[samples.get(k) for k in range(t,t+step,900000)]
        if None in group:
            if len(bars)>=2:
                yield bars,stamp(t)
            bars=[]
            continue
        bars.append(Bar(stamp(t),group[0][0],max(b[1] for b in group),min(b[2] for b in group),
                        group[-1][3],sum(b[4] for b in group)))
    if len(bars)>=2:
        yield bars,stamp(stop)


def run(bars,until,code,period,source):
    data=analyze(bars,require_center=True)
    study=screen(data)
    for row in study["rows"]:
        verify_returns(row,bars)
    cuts={len(bars)//2}
    for c in study["cases"]:
        if c["trigger"] is not None and c["trigger"]>c["at"]:
            cuts.update([c["trigger"],c["trigger"]+1])
            break
    checks=0
    for n in cuts:
        if n<2 or n>=len(bars):
            continue
        old=screen(analyze(bars[:n],require_center=True))
        assert [(c['at'],c['trigger']) for c in old["cases"]]==[
            (c['at'],c['trigger'] if c['trigger'] is not None and c['trigger']<n else None)
            for c in study["cases"] if c['at']<n]
        for a,b in zip(old["rows"],study["rows"]):
            assert a['trades']==[t for t in b['trades'] if t['sellAt']+1<n]
            if a["position"]:
                candidates=b['trades']+([b["position"]] if b["position"] else [])
                assert any(all(t[k]==v for k,v in a["position"].items() if k!="source") for t in candidates)
        checks+=1
    for c in study["cases"]:
        c['turn']=bars[c['i']].t
        c['decision']=bars[c['at']+1].t if c['at']+1<len(bars) else until
        k=c["trigger"]
        c["waitOpen"]=bars[k+1].t if k is not None and k+1<len(bars) else None
    return dict(source=source,code=code,period=period,start=bars[0].t,end=until,n=len(bars),
                checks=checks,**study)


def summarize(rows):
    entries=[s for r in rows for s in r['cases']]
    result=[]
    for i,key in enumerate(NAMES):
        subset=[r['rows'][i] for r in rows]
        trades=[t for r in subset for t in r['trades']]
        n=len(trades)
        result.append([NAMES[key],n,pct(sum(t["ret"]>0 for t in trades)/n if n else None),
                       pct(mean(t["ret"] for t in trades) if n else None),
                       pct(median(t["ret"] for t in trades) if n else None),
                       sum(t['gapAbove'] for t in trades),sum(bool(r["position"]) for r in subset)])
    return result,Counter(x['state'] for x in entries)


def report(data):
    template=(OUT/'二买研究.html').read_text(encoding="utf8").split("</style>")[0]
    parts=[template.replace("二买与动力退出","二买确认与入场位置")+"</style>",
           """<small>缠图 2.0　/　严格二买</small><h1>二买确认后，等回落是否值得？</h1>
           <p>取二买极值与此前反弹高点的中点为上限。所有判断只使用当根收盘价，按下一根真实开盘成交。即使跳空高于中点也照常计入。原始顶预警同根则不入场，所有方案均按第一条原始顶预警退出。</p>
           <p>等待方案在跌破二买极值、出现顶预警或下一笔锁定时取消。两种中点方案都要求二买极值至决定时没有再创新低。比较 15 分钟和 1 小时，费用与滑点分别为单边 3 和 2 个基点。不同币种及周期分别回测，胜率按已平仓笔数统计，未平仓计入各段期末权益。</p>"""]
    for source in ("原研究","较早复核"):
        rows=[r for r in data if r["source"]==source]
        result,counts=summarize(rows)
        parts.append(f'<h2>{source} · {sum(counts.values())} 个严格二买</h2><p>共 {sum(r["n"] for r in rows):,} 根，遇时间缺口独立重启。合并笔数只作描述，各段累计净盈利率单列。</p>')
        parts.append(table("方案|平仓|胜率|每笔净收益均值|每笔中位数|成交高于中点|期末持有",result))
        parts.append("<p>"+"　".join(f"{k} {v} 次" for k,v in counts.items())+"</p>")
        parts.append(table("标的|方案|平仓|胜率|每笔均值|中位数|成交高于中点|期末持有",[
            [c[:3]+" · "+p,*s] for c in SYMBOLS for p in ("15m","60m")
            for s in summarize([r for r in rows if (r["code"],r["period"])==(c,p)])[0]]))
        parts.append("<details><summary>各连续时段的平仓笔数 / 胜率 / 累计净盈利率（* 表示期末持有）</summary>"+
            table("市场|周期|起始|结束|直接|中点|等待",[[r["code"],r["period"],r["start"],r["end"],*[value(s) for s in r["rows"]]] for r in rows])+"</details>")
    parts.append("""<h2>复核范围</h2><p>较早复核使用未纳入此前研究的 2019 年 1 月至 2020 年 11 月 UTC 归档。只对比相同周期，保留缺口两侧的完整连续时段，分别从空仓起算。历史时间在研究区间之前，这项检查无法替代前瞻验证。每笔均值不等于累计净盈利率，少量交易对结果影响很大。</p></html>""")
    (OUT/"入场时机.html").write_text("".join(parts),encoding="utf8")
    (OUT/"入场时机.json").write_text(json.dumps(data,ensure_ascii=False,allow_nan=False),encoding="utf8")
    with (OUT/"入场时机.csv").open("w",encoding="utf-8-sig",newline="") as f:
        out=csv.writer(f)
        out.writerow(["样本","交易对","周期","极值时间","确认收盘","二买极值","反弹高点","中点","确认价","等待结果","等待后开盘"])
        for r in data:
            for s in r["cases"]:
                out.writerow([r["source"],r["code"],r["period"],s["turn"],s["decision"],s["price"],s["peak"],s["mid"],s["close"],s["state"],s["waitOpen"]])


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--online",action="store_true")
    if p.parse_args().online:
        fetch_months(EARLIER)
    if not (OUT/"二买研究.html").exists():
        raise SystemExit("请先运行 python -m studies.second --archive")
    data=[]
    for code in SYMBOLS:
        for period in ("15m","60m"):
            bars,m=frozen(code,period)
            data.append(run(bars,m['closedAt'][-1],code,period,"原研究"))
            for bars,end in history(code,period):
                data.append(run(bars,end,code,period,"原研究"))
            for bars,end in earlier(code,period):
                data.append(run(bars,end,code,period,"较早复核"))
            print(code,period,"verified",flush=True)
    report(data)
    for source in ("原研究","较早复核"):
        print(source,summarize([r for r in data if r['source']==source]))
    print("prefix checks",sum(r['checks'] for r in data))


if __name__=="__main__":
    main()
