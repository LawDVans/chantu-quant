"""One hourly clock for entries. Executions and exits share the closed 15-minute time axis."""
from bisect import bisect_right
from datetime import datetime,timedelta

from core.structure import Layer
from engine import Bar,fractals,macd
from core.dynamics import changes
from strategies.compare import simulate
from studies.second import verify_returns

PERIODS=(30,15,60)


def combine(bars):
    return Bar(bars[0].t,bars[0].o,max(b.h for b in bars),min(b.l for b in bars),
               bars[-1].c,sum(b.v for b in bars))


def group(bars,minutes):
    """Discard partial head/tail. A 60m bar always begins at :00."""
    if minutes not in PERIODS or not bars:
        raise ValueError("请选择 15、30 或 60 分钟")
    step=minutes//15
    skip=(-int(bars[0].t[14:16])//15)%step
    if step==1:
        return bars,0,step
    return [combine(bars[k:k+step]) for k in range(skip,len(bars)-step+1,step)],skip,step


def clock_layer(series,calibrated=True):
    low=Layer(0,series,macd(series),canonical=True,calibrated=calibrated)
    _,fx=fractals(series,right_close=calibrated)
    for _,point in changes(fx,revised=calibrated):
        if point:
            low.feed(point)
    return low


def events(bars,minutes,calibrated=True):
    series,offset,step=group(bars,minutes)
    low=clock_layer(series,calibrated)
    def select(kind,side):
        return {offset+(s["at"]+1)*step-1:dict(s,bar=s["at"],turn=series[s["i"]].t,
                    at=offset+(s["at"]+1)*step-1)
                for s in low.signals if s["side"]==side and s["kind"]==kind}
    return select("2",1) if minutes==60 else {},select("1",-1),len(series)


def evaluate(bars,calibrated=True,fee=3,slip=2):
    start=datetime.fromisoformat(bars[0].t)
    if start.minute%15 or start.second or any(
            datetime.fromisoformat(b.t)!=start+timedelta(minutes=15*i) for i,b in enumerate(bars)):
        raise ValueError("需要从整刻开始的连续 15 分钟 K 线")
    buys,hour,n=events(bars,60,calibrated)
    prices=[dict(t=b.t,o=b.o,c=b.c) for b in bars]
    rows=[]
    for minutes in PERIODS:
        if minutes==60:
            sells=hour
        else:
            _,sells,_=events(bars,minutes,calibrated)
        r=simulate(prices,buys,sells,fee,slip)
        times=sorted(sells)
        for t in r["trades"]+([r["position"]] if r["position"] else []):
            b=buys[t["at"]]
            t.update(original=t["at"],buyBar=b["bar"],buyTurn=b["turn"],buyLow=b["price"])
            assert t["start"][14:19]=="00:00" and b["retest"]["extreme"]>=b["retest"]["anchor"]
            k=bisect_right(times,t["at"])
            if "sellAt" in t:
                assert t["sellAt"]==times[k] and t["sellAt"]>t["at"]
                s=sells[t["sellAt"]]
                assert int(t["end"][14:16])%minutes==0
                t.update(sellBar=s["bar"],sellTurn=s["turn"],sellTop=s["price"])
            else:
                assert k==len(times) or times[k]+1==len(bars)
        if (fee,slip)==(3,2):
            verify_returns(r,bars)
        rows.append(dict(r,minutes=minutes,conflicts=len(buys.keys()&sells.keys()),sells=len(sells)))
    return dict(n=len(bars),hours=n,start=bars[0].t,end=(start+timedelta(minutes=len(bars)*15)).isoformat(" "),rows=rows)
