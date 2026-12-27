"""Compare strict B2 and B3, on the original snapshots and earlier monthly archives."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from core.lab import frozen
from core.structure import analyze
from market.archive import SYMBOLS,history
from strategies.second import compare_exits
from strategies.compare import simulate

OUT=Path("交付/二买专项研究")


def paired(data,study):
    """Same entry price, both exits known before the next paired trade can begin."""
    buys={s["at"]:s for s in data["signals"] if not s["level"] and s["kind"]=="2" and s["side"]>0}
    raw={w["at"]:w for w in data["warnings"] if w["side"]<0}
    firm={e["at"]:e for e in study["firm"] if e["side"]<0}
    last=-1
    values=[]
    for i,s in buys.items():
        if i<=last or i in raw or i in firm:
            continue
        trials=[simulate(data["bars"],{i:s},e)["trades"] for e in (raw,firm)]
        if not all(trials):
            return dict(trades=values,open=1)
        a,b=(x[0] for x in trials)
        if a["entry"]!=b["entry"]:
            raise AssertionError("不同买价")
        last=max(a["sellAt"],b["sellAt"])
        values.append(dict(start=a['start'],raw=a['ret'],firm=b['ret'],endRaw=a['end'],endFirm=b['end']))
    return dict(trades=values,open=0)


def audit(bars,data,trial,extra):
    n=len(bars)
    cuts={n//3,2*n//3,n-1}
    point=next((s["at"] for s in data['signals'] if s['kind']=="2" and s['side']>0 and not s["level"]),None)
    if point:
        cuts.update([point,point+1])
    if not extra:
        for record in (data["promotions"],trial["firm"]):
            if record:
                t=record[len(record)//2]["at"]
                cuts.update([t,t+1])
    checked=0
    for k in sorted(cuts):
        if k<2 or k>=n:
            continue
        part=analyze(bars[:k],require_center=True)
        result=compare_exits(part)
        for key in ("signals","events","promotions"):
            assert [s for s in data[key] if s["at"]<k]==part[key],(key,k)
        assert [w for w in trial["firm"] if w["at"]<k]==result["firm"]
        for a,b in zip(result["rows"],trial["rows"]):
            assert a["trades"]==[t for t in b["trades"] if t["sellAt"]+1<k],(k,b["rule"])
            if a["position"]:
                positions=b['trades']+([b["position"]] if b["position"] else [])
                assert any(all(p[key]==val for key,val in a["position"].items()) for p in positions)
        checked+=1
    return checked


def verify_returns(row,bars):
    """Reprice the decision ledger independently with explicit shares and fees."""
    wealth=1.
    wins=0
    last=-1
    for trade in row['trades']+([row["position"]] if row["position"] else []):
        assert last<trade["at"] and trade["original"]<=trade["at"]
        b=bars[trade["at"]+1]
        assert trade["start"]==b.t
        shares=wealth/(b.o*1.0002*1.0003)
        if "sellAt" in trade:
            last=trade["sellAt"]
            assert last>trade['at'] and trade["end"]==bars[last+1].t
            after=shares*bars[last+1].o*.9998*.9997
            assert abs(after/wealth-1-trade["ret"])<1e-10
            wins+=int(after>wealth)
            wealth=after
        else:
            wealth=shares*bars[-1].c
    assert row['count']==len(row["trades"])
    assert row["win"]==(wins/row["count"] if row["count"] else None)
    assert abs((row['total'] or 0)-(wealth-1))<1e-9


def study(code,tf,bars,end,batch):
    legacy=analyze(bars)
    old=compare_exits(legacy)
    oldrows=[s for s in old["rows"] if s["kind"]=="2" and s["rule"]=="parent"]
    prior=[(s["at"],s["parent"]) for s in legacy["signals"] if s["kind"]=="2" and s["side"]>0 and not s["level"]]
    del legacy,old
    data=analyze(bars,require_center=True)
    trial=compare_exits(data)
    two=[s for s in data["signals"] if s["kind"]=="2" and s["side"]>0 and not s["level"]]
    assert [s['at'] for s in two]==[t for t,_ in prior]
    parents=Counter(x["source"] for x in data["promotions"] if x["level"]==1)
    for e in data['promotions']:
        assert e['accepted']==bool(e['children'])
        assert all(e["first"]<=z["i"]<z["end"]<=e["i"] and z["at"]<=e["at"] for z in e["children"])
    for r in trial["rows"]+oldrows:
        verify_returns(r,bars)
    checks=audit(bars,data,trial,batch!="固定")
    raw={w["at"] for w in data["warnings"] if w["side"]<0}
    firm={w["at"] for w in trial["firm"] if w["side"]<0}
    ledger=[]
    for s,(_,prior_direction) in zip(two,prior):
        i,t=s['i'],s['at']
        retest=s["retest"]
        first_open=bars[t+1] if t+1<len(bars) else None
        record=dict(first=bars[retest["first"]].t,low=retest["anchor"],bounce=retest["high"],
                    extreme=retest["extreme"],turn=bars[i].t,price=s["price"],
                    confirmed=first_open.t if first_open else end,delay=t+1-i,
                    open=first_open.o if first_open else None,
                    distance=first_open.o/s["price"]-1 if first_open else None,
                    old=prior_direction,parent=s["parent"],raw=t in raw,firm=t in firm)
        ledger.append(record)
    return dict(symbol=code,period=tf,batch=batch,n=len(bars),start=bars[0].t,end=end,
                sha=sha256(repr(bars).encode()).hexdigest(),checks=checks,
                parents=parents,changed=sum(s["parent"]!=a[1] for s,a in zip(two,prior)),
                second=len(two),ledger=ledger,legacy=oldrows[0],stats=trial["stats"],rows=trial["rows"],
                paired=paired(data,trial))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive",action="store_true")
    args=p.parse_args()
    results=[]
    for period in ("15m","60m","4h","1d"):
        for symbol in SYMBOLS:
            bars,m=frozen(symbol,period)
            results.append(study(symbol,period,bars,m["closedAt"][-1],"固定"))
            print(symbol,period,len(bars),"frozen",flush=True)
            if args.archive and period in ("15m","60m"):
                for j,(earlier,end) in enumerate(history(symbol,period)):
                    assert end<=bars[0].t
                    results.append(study(symbol,period,earlier,end,"补充"+str(j+1)))
                    print(symbol,period,len(earlier),"archive",j+1,flush=True)
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/"明细.json").write_text(json.dumps(results,ensure_ascii=False,allow_nan=False),encoding="utf8")
    from studies.second_report import report
    report(results,OUT)


if __name__=="__main__":
    main()
