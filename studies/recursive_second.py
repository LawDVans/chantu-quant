"""Independent test: two adjacent structural levels built from the SAME minute tape."""
import argparse
import json
from bisect import bisect_right
from core.structure import Layer,RESET
from core.dynamics import changes
from core.nested import classify,STYLES
from engine import Bar,fractals,macd
from market.archive import read,stamp,SYMBOLS,MONTHS,EARLIER,BRIDGE,fetch_months
from strategies.compare import simulate
from studies.nested_study import OUT
from studies.second import verify_returns

NAMES={"formal":"上级正式二买","arm":"上级首次回调可见","lower":"次级别首个底背驰",
       "trend":"首个为趋势背驰","range":"首个为盘整背驰",
       "after":"提前有背驰 · 等上级确认","other":"提前无背驰 · 等上级确认",
       **{k:k for k in STYLES}}


def streams(code,months):
    """Three calendar months per run to cap memory. Never bridge missing minutes."""
    bars=[]
    previous=None
    for month in months:
        for t,last,o,h,l,c,v in read(code,month,"1m"):
            if previous is not None and t<=previous:
                raise ValueError("分钟线时间倒序")
            if (previous is not None and previous+60000!=t) or last!=t+59999:
                if len(bars)>=2:
                    yield bars,stamp(previous+60000)
                bars=[]
            previous=t
            if t+59999==last:
                bars.append(Bar(stamp(t),o,h,l,c,v))
    if len(bars)>=2:
        yield bars,stamp(previous+60000)


def layers(bars):
    merged,fr=fractals(bars)
    del merged
    osc=macd(bars)
    low=Layer(0,bars,osc,require_center=True)
    for _,lock in changes(fr):
        if lock:
            low.feed(lock)
    high=Layer(1,bars,osc,require_center=True)
    for p in low.up:
        high.feed(p)
    return low,high


def decide(bars,low,high):
    points=high.points
    ones={s["at"] for s in high.signals if s["kind"]=="1" and s["side"]>0}
    formal={s["at"]:dict(s) for s in high.signals if s["kind"]=="2" and s["side"]>0}
    sells={d["at"]:d for d in low.divs if d["side"]<0}
    observed=[d['at'] for d in low.divs]
    early,control,alerts={},{},[]
    prices=[dict(o=b.o,c=b.c,l=b.l,t=b.t) for b in bars]
    for j,p in enumerate(points[:-1]):
        peak=points[j+1]
        if p.at not in ones or peak.note==RESET:
            continue
        armed=peak.at
        stop=points[j+2].at if j+2<len(points) else len(bars)
        breach=next((i for i in range(p.i+1,min(stop+1,len(bars))) if bars[i].l<p.p),None)
        if breach is not None and breach<=armed:
            continue
        control[armed]=dict(i=peak.i,at=armed,label="上级回调可见",level=1,kind="2")
        if stop in formal:
            info=classify([dict(i=t.i,p=t.p) for t in points],j,prices,stop)
            formal[stop].update(info)
        for d in low.divs[bisect_right(observed,peak.i):bisect_right(observed,stop-1)]:
            # The entire entering leg, center and departure must fit inside the retest.
            if d["side"]!=1 or d["entering"]<peak.i:
                continue
            at=max(armed,d['at'])
            if breach is not None and breach<=at:
                break
            if min(b.l for b in bars[d['i']:at+1])<d['price']:
                continue
            early[at]=dict(i=d['i'],at=at,label=d["label"],level=0,kind="2")
            match=stop in formal
            alerts.append(dict(first=p.i,peak=peak.i,armed=armed,at=at,lowAt=d['at'],low=d['i'],
                               price=d['price'],label=d['label'],entering=d['entering'],conflict=at in sells,
                               confirmed=stop if match else None,lead=stop-at if match else None,
                               earlierPrice=bars[at+1].o/bars[stop+1].o-1 if match and stop+1<len(bars) else None,
                               sameLow=match and d["price"]==formal[stop]["price"],
                               state="正式确认" if match else "跌破一买" if breach is not None else
                                     "结构断开" if stop<len(bars) else "观察中"))
            break
    if any('style' not in s for s in formal.values()):
        raise ValueError("找不到上级二买对应的一买")
    sets={"formal":formal,"arm":control,"lower":early}
    sets.update({k:{t:s for t,s in early.items() if s["label"]==name}
                 for k,name in (("trend","趋势背驰"),("range","盘整背驰"))})
    # At formal confirmation, only earlier evidence tied to this first buy counts.
    seen={s["first"]:s["at"] for s in alerts}
    for t,s in formal.items():
        s["prior"]=s["first"] in seen and seen[s["first"]]<t
    for key,prior in (("after",True),("other",False)):
        sets[key]={t:s for t,s in formal.items() if s["prior"]==prior}
    sets.update({name:{k:s for k,s in formal.items() if s['style']==name} for name in STYLES})
    rows=[]
    for key,buys in sets.items():
        r=simulate(prices,buys,sells)
        for t in r['trades']+([r["position"]] if r["position"] else []):
            t['original']=t["at"]
        rows.append(dict(r,rule=key,name=NAMES[key],conflicts=len(buys.keys()&sells.keys())))
    return dict(firsts=len(ones),alerts=alerts,rows=rows,cases=list(formal.values()))


def run(bars,end,code,batch):
    low,high=layers(bars)
    result=decide(bars,low,high)
    del low,high
    for row in result['rows']:
        verify_returns(row,bars)
    # Truncate at each actual advance notice. Its later fate must be unknown.
    checks=0
    for a in result['alerts']:
        n=a["at"]+1
        if n<len(bars):
            before=decide(bars[:n],*layers(bars[:n]))
            assert before['alerts'][-1]["state"]=="观察中"
            for key in ("first","peak","armed","at","lowAt","low","price","entering"):
                assert a[key]==before['alerts'][-1][key]
            for old,new in zip(before['rows'],result['rows']):
                assert old["trades"]==[t for t in new["trades"] if t["sellAt"]+1<n]
                if old['position']:
                    ledger=new["trades"]+([new['position']] if new['position'] else [])
                    assert any(all(t[k]==v for k,v in old['position'].items()) for t in ledger)
            assert before["cases"]==[s for s in result["cases"] if s["at"]<n]
            checks+=1
    for s in result['alerts']:
        for k in ('first','peak','armed','at','lowAt','low','entering','confirmed'):
            if s[k] is not None:
                s[k+"Time"]=bars[s[k]].t
        for k in ("at","confirmed"):
            i=s[k]
            if i is not None:
                s[k+"Close"]=bars[i+1].t if i+1<len(bars) else end
    for s in result['cases']:
        s.update(firstTime=bars[s["first"]].t,turnTime=bars[s['i']].t,
                 confirmTime=bars[s['at']+1].t if s['at']+1<len(bars) else end)
    return dict(result,checks=checks,code=code,batch=batch,start=bars[0].t,end=end,n=len(bars))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--online',action='store_true')
    args=p.parse_args()
    if args.online:
        fetch_months(MONTHS+EARLIER+BRIDGE,'1m')
    all_runs=[]
    OUT.mkdir(parents=True,exist_ok=True)
    for batch,months in (("原研究月份",MONTHS),("较早月份",EARLIER),
                         ("补充核对",BRIDGE[:1]),("补充核对",BRIDGE[1:])):
        for i in range(0,len(months),3):
            group=months[i:i+3]
            for code in SYMBOLS:
                for bars,end in streams(code,group):
                    all_runs.append(run(bars,end,code,batch))
            print(group[0],len(all_runs),sum(len(x['alerts']) for x in all_runs),flush=True)
    (OUT/"同源递归.json").write_text(json.dumps(all_runs,ensure_ascii=False,allow_nan=False),encoding="utf8")
    print("total",len(all_runs),sum(r['n'] for r in all_runs))
    if (OUT/"逐笔数据.json").exists():
        from studies.nested_report import report
        report(json.loads((OUT/"逐笔数据.json").read_text(encoding="utf8")),OUT)


if __name__=="__main__":
    main()
