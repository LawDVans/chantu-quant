"""Time-aligned, read-only views for B1/S1 through B3/S3 and hourly B2 exits."""
from bisect import bisect_left
from dataclasses import asdict
from datetime import datetime,timedelta
from functools import lru_cache
import json
from core.labels import attach,period_name
from market.binance import SYMBOLS,snapshot
from strategies.timeframe import PERIODS,group,clock_layer,evaluate
from studies.timeframe import OUT,save_bars,load_bars


def project(base,series,offset,step,s):
    """Return the source extreme on the finest available clock. Never assume the bucket start."""
    begin=offset+s["i"]*step
    candidates=[k for k in range(begin,begin+step)
                if (base[k].l if s["side"]>0 else base[k].h)==s["price"]]
    if not candidates:
        raise ValueError("聚合极值与底层行情不一致")
    pivot=candidates[0]
    at=offset+(s["at"]+1)*step-1
    return dict(s,source=period_name(str(step*15)+"m"),minutes=step*15,
                rawI=pivot,rawAt=at,pivot=base[pivot].t,ambiguous=len(candidates)>1,
                turn=series[s["i"]].t,confirmed=(datetime.fromisoformat(base[at].t)+timedelta(minutes=15)).isoformat(" "))


def prepare(base):
    frames={}
    items=[]
    for m in PERIODS:
        series,start,stride=group(base,m)
        layer=clock_layer(series)
        frames[m]=series,layer
        for s in layer.signals+layer.weakBuys:
            if s["kind"] not in ("1","2","3"):
                continue
            item=project(base,series,start,stride,s)
            if s["kind"]=="2":
                t=s["retest"]
                item.update(firstTime=series[t["first"]].t,bounceTime=series[t["bounce"]].t)
            items.append(item)
    return frames,attach(items)


@lru_cache(maxsize=2)
def load(key):
    return prepare(load_bars(key))


def draw(frames,items,minutes,focus,kind="全部",multi=False,confirmation=False):
    if type(minutes) is not int or minutes not in (0,*PERIODS):
        raise ValueError("不支持该时间周期")
    m=minutes or 15
    series,layer=frames[m]
    if len(series)<2:
        raise ValueError("没有足够的已收盘行情")
    # A rare signal may be well outside the last 1,500 bars. Locate it in
    # the complete segment, preserving the original warm-up and clock.
    if not focus and (multi or kind!="全部"):
        matches=[s for s in items if (not minutes or s["minutes"]==minutes)
                 and (not multi or s["multiAtClose" if confirmation else "peers"])
                 and (kind in ("全部",s["label"]) or kind=="黄色二买" and s.get("weak"))]
        if matches:
            last=max(matches,key=lambda s:s["confirmed" if confirmation else "pivot"])
            focus=last["turn" if minutes else "pivot"]
    focus=min(len(series)-1,bisect_left(series,focus,key=lambda b:b.t)) if focus else len(series)-1
    width,offset=1500,1050
    start=max(0,min(focus-offset,len(series)-width))
    end=min(len(series),start+width)
    # The request takes a focus, not a window start. Adjacent windows overlap
    # by half so a pivot near a boundary can still be seen with its confirmation.
    def page(direction):
        return series[min(len(series)-1,start+offset+direction*(width//2))].t
    selected=[]
    for s in items:
        if minutes and s["minutes"]!=minutes:
            continue
        i,at=(s["i"],s["at"]) if minutes else (s["rawI"],s["rawAt"])
        if start<=i<=at<end:
            selected.append(dict(s,i=i-start,at=at-start))
    selected.sort(key=lambda s:s["at"])
    pts=[dict(i=p.i-start,p=p.p,d=p.d,at=p.at-start) for p in layer.points if start<=p.i<end]
    zones=[dict(i=z["i"]-start,end=z["end"]-start,zd=z["zd"],zg=z["zg"],level=0,
                at=z["at"]-start,baseEnd=z["baseEnd"]-start,proof=True,mid=[])
           for z in layer.zones if z["end"]>=start and z["i"]<end]
    view=series[start:end]
    closes=[(datetime.fromisoformat(b.t)+timedelta(minutes=m)).isoformat(" ") for b in view]
    return dict(bars=[asdict(b) for b in view],macd=layer.osc[start:end],layers=[pts],zones=zones,
                signals=[s for s in selected if not s.get("weak")],weakBuys=[s for s in selected if s.get("weak")],
                candidates=[],fx=[],divs=[],tail=None,meta=dict(closedAt=closes),
                center=focus-start,minutes=m,earlier=page(-1) if start else None,
                later=page(1) if end<len(series) else None)


def api(body):
    code=body.get("symbol")
    if code not in SYMBOLS:
        raise ValueError("仅限 BTCUSDT / ETHUSDT")
    action=body.get("action")
    if action=="chart":
        return draw(*load(body["key"]),body["minutes"],body.get("focus"),
                    body.get("kind","全部"),body.get("multi") is True,body.get("confirm") is True)
    if action=="history":
        path=OUT/"逐段交易.json"
        if not path.exists():
            raise ValueError("没有生成时间周期报告，可切换最近行情或运行 python -m studies.timeframe --online")
        runs=[r for r in json.loads(path.read_text(encoding="utf8")) if r["code"]==code]
        return [dict((k,r[k]) for k in ("key","code","start","end","hours","rows")) for r in runs]
    if action=="recent":
        bars,meta=snapshot(code,"15m",20000)
        return [dict(evaluate(bars),code=code,key=save_bars(bars))]
    raise ValueError("不支持的操作")
