"""Check the observed time on every traded hourly B2 and every first S1 on both lower clocks."""
import json
from collections import Counter
from datetime import datetime,timedelta
from studies.timeframe import OUT,load_bars
from strategies.timeframe import events,evaluate,group


def verify(runs):
    checks=Counter()
    for r in runs:
        bars=load_bars(r["key"])
        assert all(evaluate(bars)[k]==r[k] for k in ("rows",))
        stamps=[b.t for b in bars]
        cuts={}
        for row in r["rows"]:
            m=row["minutes"]
            for t in row["trades"]+([row["position"]] if row["position"] else []):
                cuts[60,t["at"],"2"]=t["buyTurn"],t["buyBar"]
                if "sellAt" in t:
                    cuts[m,t["sellAt"],"1"]=t["sellTurn"],t["sellBar"]
        for (period,at,kind),(turn,signal_index) in cuts.items():
            end=datetime.fromisoformat(stamps[at+1])
            prefix=bars[:at+1]
            b,s,_=events(prefix,period)
            signal=(b if kind=="2" else s)[at]
            assert signal["turn"]==turn and signal["bar"]==signal_index
            full=group(prefix,period)[0]
            assert end-datetime.fromisoformat(full[signal_index].t)==timedelta(minutes=period)
            b,s,_=events(prefix[:-1],period)
            assert all(v["turn"]!=turn for v in (b if kind=="2" else s).values())
            checks[f"{period}m/{kind}"]+=1
        if cuts:
            print(r["code"],r["start"],len(cuts),flush=True)
    return checks


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("需要打开断言")
    result=verify(json.loads((OUT/"逐段交易.json").read_text(encoding="utf8")))
    print(result)
    (OUT/"截断复核.json").write_text(json.dumps(result),encoding="utf8")
