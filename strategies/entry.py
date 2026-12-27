"""Predefined price limits for confirmed second buys. No low-price fills."""
from strategies.compare import simulate

NAMES={"direct":"确认即入场","half":"确认时不超过中点","wait":"允许等回落至中点"}


def screen(data,fee=3,slip=2):
    bars=data["bars"]
    points=data["layers"][0]
    ends={p["at"]:q["at"] for p,q in zip(points,points[1:])}
    exits={w["at"]:w for w in data["warnings"] if w["side"]<0}
    buys={key:{} for key in NAMES}
    cases=[]
    for s in data["signals"]:
        if s["level"] or s["side"]<0 or s["kind"]!="2":
            continue
        t=s["at"]
        low=s["price"]
        high=s["retest"]["high"]
        mid=(low+high)/2
        x=dict(at=t,i=s["i"],price=low,peak=high,mid=mid,close=bars[t]["c"],
               distance=bars[t]["c"]/low-1,delay=t+1-s["i"],trigger=None)
        cases.append(x)
        if t in exits:
            x["state"]="顶预警冲突"
            continue
        buys["direct"][t]=s
        if high<=low or any(b["l"]<low for b in bars[s["i"]+1:t]):
            x["state"]="确认前已越界"
            continue
        x["state"]="仍在等待"
        for i in range(t,len(bars)):
            if i==ends.get(t):
                x["state"]="下一笔锁定"
                break
            if i in exits:
                x["state"]="出现顶预警"
                break
            if bars[i]["l"]<low:
                x["state"]="跌破二买极值"
                break
            if bars[i]["c"]<=mid:
                x["trigger"]=i
                x["state"]="确认时满足" if i==t else "回落后满足"
                if i==t:
                    buys["half"][i]=s
                buys["wait"][i]=dict(s,original=t,at=i,label="二买待回落" if i>t else "二买")
                break
    rows=[]
    for key,name in NAMES.items():
        row=simulate(bars,buys[key],exits,fee,slip)
        for trade in row["trades"]+([row["position"]] if row["position"] else []):
            event=buys[key][trade["at"]]
            trade["original"]=event.get("original",trade["at"])
            trade["mid"]=(event["price"]+event["retest"]["high"])/2
            trade["gapAbove"]=bars[trade["at"]+1]["o"]>trade["mid"]
            trade["source"]=trade.get("sellAt")
        rows.append(dict(row,rule=key,name=name,kind="2"))
    return dict(cases=cases,rows=rows)
