"""Paired passes over the same uninterrupted Binance streams. No threshold search."""
import argparse
from collections import Counter
import json
from pathlib import Path

from core.structure import RESET
from studies.adjacent import MONTH_LIST,SYMBOLS,streams,build,run
from studies.adjacent import OUT as PREVIOUS
import feeds

OUT=Path("交付/原著校准")
MODES={"classic":"原版","timing":"分型提前确认","pen":"再按修订成笔","calibrated":"再校正趋势判别"}
KINDS=("走势","中枢","一买","一卖","二买","二卖","三买","三卖")


def evidence(layer):
    data={k:{} for k in KINDS}
    for a,b in zip(layer.points,layer.points[1:]):
        if b.note!=RESET:
            data["走势"][a.i,b.i]=(b.i,b.at)
    for z in layer.zones:
        data["中枢"][z["i"],z["baseEnd"],z["zd"],z["zg"]]=(z["baseEnd"],z["at"])
    for s in layer.signals:
        if s["kind"] in ("1","2","3"):
            data[s["label"]][s["i"],s["price"]]=(s["i"],s["at"])
    return data


def diff(old,new):
    same=old.keys() & new.keys()
    delta=Counter(old[k][1]-new[k][1] for k in same)
    return dict(common=len(same),added=len(new)-len(same),lost=len(old)-len(same),
                early=sum(v for k,v in delta.items() if k>0),late=sum(v for k,v in delta.items() if k<0),
                earlier=Counter({k:v for k,v in delta.items() if k>0}))


def experiment(code,bars,end):
    previous=baseline=None
    result=dict(code=code,start=bars[0].t,end=end,n=len(bars),models={})
    for name in MODES:
        levels=build(bars,name)
        stats=run(code,bars,end,levels)
        current=[evidence(l) for l in levels]
        stats["signals"]=[]
        stats["reviews"]=[]
        for n,layer in enumerate(levels):
            for k,events in current[n].items():
                cells=dict(level=n,kind=k,total=len(events),lag=Counter(at-i for i,at in events.values()))
                if previous is not None:
                    cells["change"]=diff(previous[n][k],events)
                if name=="calibrated":
                    cells["base"]=diff(baseline[n][k],events)
                stats["signals"].append(cells)
            filters=Counter((s["side"],s["kind"],s["why"]) for s in layer.review)
            stats["reviews"].append(dict(cuts=sum(p.note==RESET for p in layer.points),
                promoted=sum(p["accepted"] for p in layer.promotions),
                blocked=sum(not p["accepted"] for p in layer.promotions),
                withheld=[[side,k,why,count] for (side,k,why),count in filters.items()]))
        if name=="classic":
            baseline=current
        if name=="calibrated":
            result["changes"]=[]
            for n,points in enumerate(current):
                for k in KINDS[2:]:
                    if n==0 and k!="一卖":
                        continue
                    old,new=baseline[n][k],points[k]
                    for key in sorted(old.keys()|new.keys()):
                        i,price=key
                        ta=old.get(key,(0,None))[1]
                        tb=new.get(key,(0,None))[1]
                        if ta==tb:
                            continue
                        result["changes"].append([n,k,bars[i].t,price,
                                bars[ta].t if ta!=None else "",bars[tb].t if tb!=None else "",
                                ta-tb if ta!=None and tb!=None else "新增" if ta==None else "仅旧版"])
        previous=current
        result["models"][name]=stats
        del layer,levels
    return result


def verify_reference(runs):
    path=PREVIOUS/"独立区间.json"
    if path.exists():
        old=json.loads(path.read_text(encoding="utf8"))
        assert len(old)==len(runs)
        for a,r in zip(old,runs):
            assert all(v==r["models"]["classic"][k] for k,v in a.items()),r["start"]
        print("Previous ledgers identical",len(old))


def main():
    if not __debug__:
        raise RuntimeError("核对需要打开断言")
    ap=argparse.ArgumentParser()
    ap.add_argument("--report",action="store_true")
    ap.add_argument("--resume",action="store_true",help="reuse partial runs of this exact calibration")
    args=ap.parse_args()
    OUT.mkdir(exist_ok=True,parents=True)
    path=OUT/"逐段对照.json"
    if args.report:
        runs=json.loads(path.read_text(encoding="utf8"))
    else:
        cache=feeds.LOCAL/"calibrated"
        cache.mkdir(exist_ok=True,parents=True)
        runs=[]
        for code in SYMBOLS:
            for j,(bars,end) in enumerate(streams(code,MONTH_LIST)):
                partial=cache/f"{code}-{j}.json"
                if args.resume and partial.exists():
                    r=json.loads(partial.read_text(encoding="utf8"))
                    assert (r["start"],r["end"],r["n"])==(bars[0].t,end,len(bars))
                else:
                    r=experiment(code,bars,end)
                    partial.write_text(json.dumps(r,ensure_ascii=False,allow_nan=False),encoding="utf8")
                runs.append(r)
                print(len(runs),code,r["start"],r["n"],[m["rows"][0]["count"] for m in r["models"].values()],flush=True)
                del bars
        path.write_text(json.dumps(runs,ensure_ascii=False,allow_nan=False),encoding="utf8")
    verify_reference(runs)
    from studies.calibration_report import report
    report(runs,OUT)


if __name__=="__main__":
    main()
