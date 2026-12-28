"""Run adjacent-level B2/S1 on each uninterrupted minute stream. No calendar resets."""
import argparse
import json
from bisect import bisect_right
from pathlib import Path

from core.dynamics import changes
from core.structure import Layer
from engine import fractals,macd
from market.archive import EARLIER,BRIDGE,MONTHS,SYMBOLS,fetch_months
from strategies.adjacent import strategy
from studies.recursive_second import streams
from studies.second import verify_returns

OUT=Path("交付/本级二买次级一卖")
MONTH_LIST=EARLIER+BRIDGE+MONTHS


class Prices:
    def __init__(self,bars):
        self.bars=bars

    def __len__(self):
        return len(self.bars)

    def __getitem__(self,i):
        b=self.bars[i]
        return dict(t=b.t,o=b.o,c=b.c)


def build(bars,mode="classic"):
    assert mode in ("classic","timing","pen","calibrated")
    calibrated=mode=="calibrated"
    merged,fx=fractals(bars,right_close=mode!="classic")
    del merged
    osc=macd(bars)
    low=Layer(0,bars,osc,canonical=True,calibrated=calibrated)
    for _,point in changes(fx,revised=mode in ("pen","calibrated")):
        if point:
            low.feed(point)
    del fx
    layers=[low]
    for level in range(1,4):
        parent=Layer(level,bars,osc,canonical=True,lower=layers[-1],calibrated=calibrated)
        for point in layers[-1].up:
            parent.feed(point)
        layers.append(parent)
    return layers


def verify_boxes(layer):
    for z in layer.zones:
        a,b,c=z["proof"]
        assert a["end"]==b["i"] and b["end"]==c["i"]
        assert a["d"]==-b["d"]==c["d"]
        assert a["at"]<b["at"]<c["at"]==z["at"]
        assert z["zd"]==max(x["low"] for x in z["proof"])
        assert z["zg"]==min(x["high"] for x in z["proof"])
        assert z["zd"]<=z["zg"]
        assert z["baseEnd"]==c["end"]<=z["end"]<=z["confirmedEnd"]
        assert z["end"]==layer.points[z["start"]+z["n"]].i
        if "retest" in z:
            assert z["end"]<=z["departure"]<z["retest"]<=z["brokenAt"]


def run(code,bars,end,layers=None):
    if layers is None:
        layers=build(bars)
    for l in layers:
        verify_boxes(l)
    rows=[]
    for level in range(1,len(layers)):
        lower,upper=layers[level-1:level+1]
        sells={s['at']:s for s in lower.signals if s["side"]==-1 and s["kind"]=="1"}
        times=sorted(sells)
        buys={s['at']:s for s in upper.signals if s["side"]==1 and s["kind"]=="2"}
        row=strategy(Prices(bars),upper.signals+lower.signals,level)
        verify_returns(row,bars)
        for t in row["trades"]+([row["position"]] if row["position"] else []):
            source=buys[t["at"]]
            info=source["retest"]
            assert info["firstAt"]<info["bounceAt"]<t["at"]
            assert info["extreme"]>=info["anchor"]
            t.update(first=bars[info["first"]].t,firstLow=info["anchor"],high=info["high"],
                     low=source["price"],turn=bars[t["i"]].t,decision=bars[t["at"]].t)
            i=bisect_right(times,t["at"])
            if "sellAt" in t:
                assert t["sellAt"]==times[i]
                sale=sells[t["sellAt"]]
                assert sale["force"]["trend"] and sale["force"]["slow"]
                t.update(sellTurn=bars[sale["i"]].t,top=sale["price"],sellDecision=bars[t["sellAt"]].t)
            else:
                assert i==len(times) or times[i]==len(bars)-1
        rows.append(row)
    return dict(code=code,start=bars[0].t,end=end,n=len(bars),rows=rows,
                boxes=[len(layer.zones) for layer in layers])


def main():
    args=argparse.ArgumentParser()
    args.add_argument("--online",action="store_true")
    args.add_argument("--report",action="store_true")
    opt=args.parse_args()
    OUT.mkdir(exist_ok=True,parents=True)
    path=OUT/"独立区间.json"
    if opt.report:
        runs=json.loads(path.read_text(encoding="utf8"))
    else:
        if opt.online:
            fetch_months(MONTH_LIST,"1m")
        runs=[]
        for code in SYMBOLS:
            for bars,end in streams(code,MONTH_LIST):
                r=run(code,bars,end)
                runs.append(r)
                print(code,r["start"],r["n"],[s["count"] for s in r["rows"]],flush=True)
                del bars
        path.write_text(json.dumps(runs,ensure_ascii=False,allow_nan=False),encoding="utf8")
    from studies.adjacent_report import report
    report(runs,OUT)


if __name__=="__main__":
    main()
