"""Reconstruct expected signals independently from the final immutable endpoint sequence."""
from collections import Counter
import csv
from datetime import datetime,timedelta
import json
from core.dynamics import compare
from core.structure import RESET
from studies.adjacent import build,verify_boxes,streams,SYMBOLS,MONTH_LIST,run
from studies.calibrate import OUT


def inspect(layer):
    pts=layer.points
    ranges=layer.ranges
    bars=layer.bars
    expected=set()
    yellow=set()
    counts=Counter()
    def emit(j,k):
        p=pts[j]
        expected.add((k,-p.d,p.i,p.at))
    def held(a,b,side,bound):
        return all((x.l>=bound if side==1 else x.h<=bound) for x in bars[a+1:b+1])
    i=0
    prior=None
    active=None
    block=0
    for j,p in enumerate(pts):
        if p.note==RESET:
            prior=active=None
            block=i=j
            continue
        if active is None:
            if j<i+3:
                continue
            legs=ranges[j-3:j]
            floor=max(a for a,b in legs)
            roof=min(b for a,b in legs)
            if floor>roof:
                continue
            active=j-3
            counts["boxes"]+=1
            dd=min(a for a,b in legs)
            gg=max(b for a,b in legs)
            last_inside=dd,gg
            continue
        low,high=ranges[j-1]
        side=-p.d
        boundary=roof if side>0 else floor
        outside=low>=roof and high>roof if side>0 else high<=floor and low<floor
        if outside:
            if held(pts[j-1].i,p.at,side,boundary):
                emit(j,"3")
            if low>roof or high<floor:
                prior=last_inside
                active=None
                i=j-1
                continue
        trend=0 if not prior else 1 if dd>prior[1] else -1 if gg<prior[0] else 0
        if (active>block and p.d==trend==pts[active].d
                and (p.p>gg if trend>0 else p.p<dd)):
            counts["trendExtremes"]+=1
            metric=compare(bars,layer.osc,pts[active-1],pts[active],pts[j-1],p,p.at)
            if metric["slow"]:
                emit(j,"1")
                if j+2>=len(pts):
                    counts["unfinished"]+=1
                elif pts[j+1].note==RESET or pts[j+2].note==RESET:
                    counts["reset"]+=1
                elif side>0 and pts[j+2].p<p.p:
                    yellow.add((p.i,pts[j+2].i,pts[j+2].at))
                elif side*(pts[j+2].p-p.p)>=0 and held(p.i,pts[j+2].at,side,p.p):
                    emit(j+2,"2")
        # A previous pending departure is included only after it returns.
        last_inside=dd,gg
        dd=min(dd,low)
        gg=max(gg,high)
        if floor<=p.p<=roof:
            last_inside=dd,gg
    assert counts["boxes"]==len(layer.zones)
    assert len(yellow)==len(layer.weakBuys)
    assert {(s["retest"]["first"],s["i"],s["at"]) for s in layer.weakBuys}==yellow
    counts["yellow"]=len(yellow)
    actual=[(s["kind"],s["side"],s["i"],s["at"]) for s in layer.signals if s["kind"] in ("1","2","3")]
    assert len(set(actual))==len(actual)
    assert set(actual)==expected,(layer.level,len(actual),len(expected),list(set(actual)^expected)[:4])
    counts["signals"]=len(actual)
    counts["legs"]=len(pts)
    counts["rejected"]=len(layer.review)
    counts["promotions"]=len(layer.promotions)
    for s in layer.promotions:
        assert s["accepted"]==bool(s["children"])
        assert all(s["first"]<=v["i"]<v["end"]<=s["i"] and v["at"]<=s["at"] for v in s["children"])
    return counts


def main():
    if not __debug__:
        raise RuntimeError("请启用断言核对数据")
    records=[]
    observations=[]
    reference=json.loads((OUT/"逐段对照.json").read_text(encoding="utf8"))
    for code in SYMBOLS:
        for bars,end in streams(code,MONTH_LIST):
            layers=build(bars,"calibrated")
            for layer in layers:
                verify_boxes(layer)
            checks=[inspect(l) for l in layers]
            for layer in layers:
                for s in layer.weakBuys:
                    retest=s["retest"]
                    close=datetime.fromisoformat(bars[s["at"]].t)+timedelta(minutes=1)
                    observations.append([code,"L"+str(layer.level),bars[retest["first"]].t,
                        retest["anchor"],bars[retest["bounce"]].t,retest["high"],bars[s["i"]].t,
                        s["price"],close.isoformat(" "),f'{s["price"]/retest["anchor"]-1:.4%}'])
            old=reference[len(records)]
            assert (old["code"],old["start"],old["end"])==(code,bars[0].t,end)
            assert run(code,bars,end,layers)["rows"]==old["models"]["calibrated"]["rows"]
            records.append(dict(code=code,start=bars[0].t,end=end,checks=checks))
            if len(records)%8==0:
                print(code,len(records),flush=True)
            del layers,layer,bars
    assert len(records)==len(reference)
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/"信号复核.json").write_text(json.dumps(records),encoding="utf8")
    with (OUT/"黄色二买复核.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow("品种|结构层|一买极值时间|一买低点|反弹极值时间|反弹高点|二买极值时间|二买低点|二买确认收盘|相对一买".split("|"))
        writer.writerows(sorted(observations,key=lambda row:row[6]))
    print(sum((s for r in records for s in r["checks"]),Counter()))


if __name__=="__main__":
    main()
