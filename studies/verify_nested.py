"""Cross-check saved ledgers, using decimal cash flows and the individual alerts."""
import json
from decimal import Decimal as D
from itertools import groupby
from core.nested import STYLES
from studies.nested_study import OUT
from studies.nested_report import row


def verify(runs,recursive):
    key=lambda r:(r["code"],r.get("tf","1m"))
    for _,same in groupby(sorted(runs,key=lambda r:(key(r),r["start"])),key):
        last=""
        for r in same:
            assert last<=r["start"]<r["end"]
            last=r["end"]
    counted=closed=0
    for r in runs:
        cases=r["cases"]
        assert sum(row(r,"rows",k)["raw"] for k in STYLES)==len(cases)==row(r,"rows","formal")["raw"]
        assert len(set(c["first"] for c in cases))==len(cases)
        indexed={s["first"]:s for s in cases}
        for c in cases:
            assert c["price"]>=c["floor"] and c["low"]>=c["floor"]
            assert c["style"]==STYLES[2*(c["speed"]<1)+(c["depth"]>.5)]
        if recursive:
            assert len(r["alerts"])==row(r,"rows","lower")["raw"]
            hits=sum(a["state"]=="正式确认" for a in r["alerts"])
            assert hits==sum(c["prior"] for c in cases)==row(r,"rows","after")["raw"]
            assert len(cases)==hits+row(r,"rows","other")["raw"]
        elif "early" in r:
            assert not r["missing"] and r["eligible"]==row(r,"early","arm")["raw"]
            assert row(r,"early","formal")["trades"]==row(r,"rows","formal")["trades"]
        for a in r.get("alerts",[]):
            c=indexed.get(a["first"])
            assert (a["state"]=="正式确认")==(c is not None)
            if c:
                assert c["at"]-a["at"]==a["lead"]>0
                assert a["sameLow"]==(a["price"]==c["price"])
            if recursive:
                assert a["peak"]<=a["entering"]<a["low"]<=a["lowAt"]<=a["at"]
                assert a["armed"]<=a["at"]
        for s in r["rows"]+r.get("early",[]):
            counted+=1
            last=-1
            returns=[]
            for t in s["trades"]:
                assert last<t["at"]<t["sellAt"]<r["n"]-1
                assert r["start"]<=t["start"]<t["end"]<r["end"]
                last=t["sellAt"]
                value=D(str(t["exit"]))*D("0.9997")/(D(str(t["entry"]))*D("1.0003"))-1
                assert abs(value-D(str(t["ret"])))<D("1e-12")
                returns.append(value)
            n=len(returns)
            closed+=n
            assert n==s["count"]
            if n:
                assert sum(x>0 for x in returns)/n==s["win"]
                assert abs(sum(returns)/n-D(str(s["avg"])))<D("1e-12")
            if not s["position"]:
                capital=D(1)
                for v in returns:
                    capital*=1+v
                assert abs(capital-1-D(str(s["total"] or 0)))<D("1e-11")
    return counted,closed


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("请勿以优化模式运行核验")
    for file,recursive in (("同源递归",True),("逐笔数据",False)):
        runs=json.loads((OUT/(file+".json")).read_text(encoding="utf8"))
        print(file,"策略组数及平仓记录",verify(runs,recursive))
