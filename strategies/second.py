"""Controlled comparisons of strict second/third entries and dynamic exits."""
from statistics import mean
from strategies.compare import simulate

RULES={
    "all":"正式卖点",
    "raw":"原始顶预警",
    "firm":"加强顶预警",
    "either":"加强预警或正式卖点",
    "same":"加强预警 · 避开原预警冲突",
    "parent":"加强预警 · 排除上级向下",
    "reclaim":"收复反弹高点 · 原顶预警",
    "confirm":"收复反弹高点 · 加强预警",
}
ENTRIES={"2":"二买","3":"三买"}


def follow(bars,w):
    """First close through the preceding extreme, inside a still-open warning.
    Never accept an alert after it is resolved, including on the decision bar.
    """
    for at in range(w["at"],min(w["at"]+3,len(bars))):
        if w["ended"] is not None and w["ended"]<=at:
            break
        if not at or w["swing"]<=0:
            continue
        side=w["side"]
        bar=bars[at]
        boundary=bars[at-1]["h" if side>0 else "l"]
        reverse=side*(bar["c"]-w["price"])/w["swing"]
        if reverse>=1/3 and side*(bar["c"]-boundary)>0 and side*(bar["c"]-bar["o"])>0:
            return dict(i=w["i"],at=at,source=w["at"],price=w["price"],side=side,
                        label="加强顶预警" if side<0 else "加强底预警",reverse=reverse)
    return None


def quality(warnings,side,key):
    alerts=[w for w in warnings if w['side']==side and (key=='raw' or w['firm'])]
    ended=[w for w in alerts if w['status']!='观察']
    leads=[w['ended']-(w['at'] if key=='raw' else w['firm']['at']) for w in ended if w['status']=='确认']
    return dict(count=len(alerts),closed=len(ended),locked=len(leads),lost=len(ended)-len(leads),
                precision=len(leads)/len(ended) if ended else None,
                lead=mean(leads) if leads else None)


def reclaim(bars,entries,points,sales):
    """Second-entry experiment. Do not backdate a later breakout to the pullback."""
    ends={p['at']:points[i+1]['at'] for i,p in enumerate(points[:-1])}
    buys={}
    for t,s in entries.items():
        stop=ends.get(t,len(bars))
        for i in range(t,stop):
            if bars[i]["l"]<s["price"] or i in sales:
                break
            if bars[i]["c"]>s["retest"]["high"]:
                buys[i]=dict(s,at=i,original=t,label="二买后收复")
                break
    return buys


def compare_exits(data,fee=3,slip=2):
    bars=data['bars']
    warnings=[dict(w,firm=follow(bars,w)) for w in data['warnings']]
    quality_rows={side:{k:quality(warnings,d,k) for k in ("raw","firm")}
                  for side,d in (("top",-1),("bottom",1))}
    raw={w['at']:w for w in warnings if w["side"]<0}
    firm={w['firm']['at']:w['firm'] for w in raw.values() if w['firm']}
    signals=[s for s in data["signals"] if s["level"]==0]
    sales={s['at']:s for s in signals if s['side']<0 and s['kind'] in ('1','2','3')}
    results=[]
    for kind in ENTRIES:
        entries={s['at']:s for s in signals if s['kind']==kind and s['side']>0}
        for key,label in RULES.items():
            buys=entries
            exits={"raw":raw,"reclaim":raw,"all":sales,"either":{**sales,**firm}}.get(key,firm)
            if key in ("reclaim","confirm"):
                if kind!="2":
                    continue
                buys=reclaim(bars,entries,data["layers"][0],sales)
            if key=="same":
                buys={k:s for k,s in entries.items() if k not in raw}
            if key=="parent":
                buys={k:s for k,s in entries.items() if s['parent']>=0}
            # Entries and exits are based only on the first time evidence was observable.
            ledger=simulate(bars,buys,exits,fee,slip)
            for row in ledger['trades']+([ledger['position']] if ledger["position"] else []):
                row['original']=buys[row['at']].get("original",row['at'])
            for row in ledger['trades']:
                e=exits[row['sellAt']]
                row["source"]=e.get("source",e["at"])
            results.append(dict(kind=kind,rule=key,name=label,
                conflicts=len(buys.keys()&exits.keys()),filtered=len(entries)-len(buys),**ledger))
    return dict(stats=quality_rows,rows=results,firm=[w["firm"] for w in warnings if w['firm']])
