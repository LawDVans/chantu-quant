"""Independently reproduce every reported fill using a bar-by-bar share ledger."""
import json
import math
from pathlib import Path
from hashlib import sha256

import feeds
from core.structure import analyze
from engine import Bar


def verify(bars, row, entry, exit_):
    cash,shares=1.,0.
    returns=[]
    for i in range(1,len(bars)):
        price=bars[i].o
        if shares and i-1 in exit_:
            cash=shares*price*.9998*.9997
            shares=0
            t=row["trades"][len(returns)]
            assert (t["start"],t["end"])==(start,bars[i].t)
            returns.append(cash/initial-1)
            assert math.isclose(returns[-1],t["ret"],abs_tol=1e-11)
        elif not shares and i-1 in entry and i-1 not in exit_:
            initial,start=cash,bars[i].t
            shares=cash/(price*1.0002*1.0003)
            cash=0.
    assert len(returns)==row["count"]==len(row["trades"])
    assert bool(shares)==bool(row["position"])
    if shares:
        assert row["position"]["start"]==start
    assert row["win"]==(sum(r>0 for r in returns)/len(returns) if returns else None)
    if shares or returns:
        assert math.isclose(row["total"],cash+shares*bars[-1].c-1,abs_tol=1e-10)
    else:
        assert row["total"] is None


def main():
    results=json.loads(Path("交付/2.0策略研究/实验明细.json").read_text(encoding="utf8"))
    count=0
    for r in results:
        path=feeds.LOCAL/"crypto-samples"/(r["sample"]+".json")
        bars=[Bar(**b) for b in json.loads(path.read_text(encoding="utf8"))]
        assert sha256(repr(bars).encode()).hexdigest()==r["sample"]
        data=analyze(bars)
        buys=[s for s in data["signals"] if s["side"]==1 and s["level"]==0]
        sells=[s for s in data["signals"] if s["side"]==-1 and s["level"]==0]
        entries={"S01":{s["at"] for s in data["reference"] if s["side"]==1},
                 "S02":{w["at"] for w in data["warnings"] if w["side"]==1 and w["trend"]},
                 "S08":{s["at"] for s in buys if s["joint"] and s["kind"] in ("1","P")}}
        for k,single,multi in [('1','C01','S05'),('2','S03','S06'),('3','S04','S07')]:
            entries[single]={s["at"] for s in buys if s["kind"]==k}
            entries[multi]={s["at"] for s in buys if s["kind"]==k and s["parent"]==1}
        for rule,rows in {"all":r["metrics"],**r["alternative"]}.items():
            kinds={"1","2","3"} if rule=="all" else {rule}
            exits={s["at"] for s in sells if s["kind"] in kinds}
            if rule=="reverse":
                exits={w["at"] for w in data["warnings"] if w["side"]==-1}
            for row in rows:
                verify(bars,row,entries[row["id"]],exits)
                count+=1
    print("Independent fill and equity checks passed:",count)


if __name__=="__main__":
    main()
