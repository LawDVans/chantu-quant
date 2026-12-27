"""Separate formal classifications, advance notices, and conflict policies."""
from core.nested import MINUTES, STYLES, classify, detect, same_parent, windows
from market.nested import candles
from strategies.compare import simulate

EARLY={"formal":"正式二买","arm":"回调可见即提示","tip":"内部底分型背驰","locked":"内部锁笔背驰",
       "tipPlus":"底分型先行或等正式","lockedPlus":"锁笔先行或等正式","release":"顶预警解除后再入场"}


def rows_for(bars,rules,exits,names,fee,slip):
    result=[]
    for key,name in names.items():
        buys=rules[key]
        row=simulate(bars,buys,exits,fee,slip)
        for trade in row["trades"]+([row["position"]] if row["position"] else []):
            signal=buys[trade["at"]]
            trade.update(original=signal.get("original",trade["at"]),source=trade.get("sellAt"),
                         first=signal.get("first"),style=signal.get("style"))
        result.append(dict(row,name=name,kind="2",rule=key,
                           conflicts=len(buys.keys()&exits.keys())))
    return result


def classify_all(data,fee=3,slip=2):
    bars=data["bars"]
    pts=data["layers"][0]
    indices={p["i"]:j for j,p in enumerate(pts)}
    entries={s["at"]:s for s in data["signals"] if s["level"]==0 and s["kind"]=="2" and s["side"]>0}
    exits={w["at"]:w for w in data["warnings"] if w["side"]<0}
    cases=[]
    rules={k:{} for k in STYLES}
    for t,s in entries.items():
        j=indices[s["retest"]["first"]]
        info=classify(pts,j,bars,t)
        case=dict(s,**info,conflict=t in exits)
        cases.append(case)
        rules[info["style"]][t]=case
    names={k:k for k in STYLES}
    names["formal"]="全部严格二买"
    rules["formal"]={s["at"]:s for s in cases}
    return dict(cases=cases,rows=rows_for(bars,rules,exits,names,fee,slip))


def release_entries(entries,exits,bars,points):
    """Keep standard trades, except a conflicting top must first be invalidated."""
    stops={p['at']:q['at'] for p,q in zip(points,points[1:])}
    result={}
    for t,s in entries.items():
        if t not in exits:
            result[t]=s
            continue
        for i in range(t+1,stops.get(t,len(bars))):
            if bars[i]['l']<s['price'] or i in exits:
                break
            if bars[i]['c']>exits[t]['price']:
                result[i]=dict(s,at=i,original=t,label="二买冲突解除")
                break
    return result


def study(data,code,period,end,fee=3,slip=2,online=False,reader=candles):
    report=classify_all(data,fee,slip)
    if period not in MINUTES:
        return dict(report,available=False,reason="内部背驰复核支持 15 分钟、1 小时、4 小时窗口")
    bars,pts=data["bars"],data["layers"][0]
    formal={s["at"]:s for s in report["cases"]}
    exits={w["at"]:w for w in data["warnings"] if w["side"]<0}
    rules={k:{} for k in EARLY}
    rules["formal"]=formal
    rules["release"]=release_entries(formal,exits,bars,pts)
    alerts=[]
    missed=eligible=blocked=0
    for j,bounce,armed,stop in windows(data):
        first=pts[j]
        floor=first["p"]
        broken=next((i for i in range(first["i"]+1,min(len(bars),stop+1)) if bars[i]["l"]<floor),None)
        if broken is not None and broken<=armed:
            blocked+=1
            continue
        eligible+=1
        limit=min(stop,broken if broken is not None else stop)
        # Only request minute evidence while the decision is still open.
        until=bars[limit]["t"] if limit<len(bars) else end
        sub=reader(code,bars[bounce]["t"],until,online)
        if not same_parent(sub,bars[bounce:limit],MINUTES[period]):
            missed+=1
            continue
        points=detect(sub,MINUTES[period],bounce,armed)
        tip=min(range(bounce+1,armed+1),key=lambda i:bars[i]["l"])
        points["arm"]=dict(at=armed,i=tip,price=bars[tip]["l"])
        strict=formal.get(stop)
        if strict and strict["first"]!=first["i"]:
            raise AssertionError("一买锚点不匹配")
        for key,e in points.items():
            t=e["at"]
            item=dict(e,**classify(pts,j,bars,t),label=EARLY[key],rule=key,
                      side=1,kind="2",level=0,conflict=t in exits)
            # The trading ledger never sees outcome, eventual price or time of confirmation.
            rules[key][t]=item
            if key!="arm" and t not in exits:
                rules[key+"Plus"][t]=item
            resolved=broken if broken is not None else stop if stop<len(bars) else None
            state=("正式确认" if strict else "跌破一买" if broken is not None else
                   "未成二买" if resolved is not None else "观察中")
            equal=bool(strict and abs(strict['price']-item['price'])<=1e-8)
            alerts.append(dict(item,state=state,resolved=resolved,sameLow=equal,
                               lead=stop-t if strict else None,
                               earlierPrice=bars[t+1]["o"]/bars[stop+1]["o"]-1
                               if strict and stop+1<len(bars) else None))
        if strict:
            for key in ("locked","tip"):
                if key not in points or points[key]["at"] in exits:
                    rules[key+"Plus"][stop]=strict
    result=dict(report,eligible=eligible,blocked=blocked,missing=missed,alerts=alerts,
                available=missed==0)
    if missed:
        result['reason']=f"{missed} 段缺少完整对应的分钟行情，未计算提前策略"
        return result
    result["early"]=rows_for(bars,rules,exits,EARLY,fee,slip)
    return result
