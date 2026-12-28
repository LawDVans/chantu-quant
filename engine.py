"""Causal, deterministic Chan structure analysis. All indices refer to input bars."""
from dataclasses import dataclass, asdict, replace


@dataclass(frozen=True, slots=True)
class Bar:
    t: str
    o: float
    h: float
    l: float
    c: float
    v: float = 0.


@dataclass(frozen=True, slots=True)
class Point:
    i: int         # original high/low
    p: float
    d: int         # +1 high, -1 low
    at: int        # first safe decision bar
    k: int = 0     # index in merged sequence or lower layer
    hi: float = 0
    lo: float = 0
    note: str = ""


@dataclass(slots=True)
class Span:
    hi: float
    lo: float
    ih: int
    il: int
    at: int


def include(a, b):
    return (a.hi >= b.hi and a.lo <= b.lo) or (b.hi >= a.hi and b.lo <= a.lo)


def append_span(items, b, initial=1):
    """Merge left to right. Ties retain the earliest occurrence."""
    if not items or not include(items[-1], b):
        items.append(b)
        return True
    a = items[-1]
    direction = initial if len(items) == 1 else (1 if a.hi > items[-2].hi else -1)
    if direction*(b.hi-a.hi) > 0:
        a.hi, a.ih = b.hi, b.ih
    if direction*(b.lo-a.lo) > 0:
        a.lo, a.il = b.lo, b.il
    a.at = b.at
    return False


def fractal(a, b, c):
    if b.hi > max(a.hi,c.hi) and b.lo > max(a.lo,c.lo):
        return 1
    if b.lo < min(a.lo,c.lo) and b.hi < min(a.hi,c.hi):
        return -1
    return 0


def fractals(bars, *, right_close=False):
    merged, out = [], []
    width=3 if right_close else 4
    for i, bar in enumerate(bars):
        if not append_span(merged, Span(bar.h,bar.l,i,i,i)) or len(merged) < width:
            continue
        # Once C is independent, subsequent containment can only move C
        # farther away from the middle extremum. Freeze strength as seen now.
        a,b,c = merged[-3:] if right_close else merged[-4:-1]
        d = fractal(a,b,c)
        if d:
            strong = c.lo < a.lo if d == 1 else c.hi > a.hi
            out.append(Point(b.ih if d>0 else b.il, b.hi if d>0 else b.lo, d, i,
                             len(merged)-width+1, b.hi,b.lo, "强" if strong else "普通"))
    return merged, out


def strokes(fxs, mode="strict"):
    """One mutable tail. Only freeze a turning point on the next valid stroke."""
    fixed, tail = [], None
    for x in fxs:
        if tail is None or x.d == tail.d:
            if tail is None or x.d*(x.p-tail.p) > 0:
                tail = x
            continue
        top, bottom = (x,tail) if x.d>0 else (tail,x)
        if top.hi <= bottom.hi or top.lo <= bottom.lo:
            continue
        space = x.k-tail.k
        eligible = {"strict":space>=4, "raw":space>=3 and x.i-tail.i>=4,
                    "fast":space>=2}[mode]
        if eligible:
            fixed.append(replace(tail,at=x.at))
            tail = x
    return fixed, tail


def interval(points,j):
    a,b=points[j:j+2]
    return min(a.p,b.p), max(a.p,b.p)


def overlap3(points,j):
    legs=[interval(points,k) for k in range(j,j+3)]
    return max(t[0] for t in legs), min(t[1] for t in legs)


def feature_events(points, start, direction):
    """Opposite legs form characteristic elements. Yield as soon as seen."""
    seq=[]
    pending=None
    for j in range(start+1,len(points)-1,2):
        a,b=points[j:j+2]
        handled=None
        # Lesson 71: a first reverse leg that breaks the prior leg can
        # engulf it. Until one end gives way, do not erase this possibility
        # by merging across the tentative segment boundary.
        if pending is not None:
            peak,gap,note=pending
            if direction*(a.p-points[peak].p)>0:
                pending=None
            elif direction*(b.p-points[peak+1].p)<0:
                yield peak,gap,j+1,note
                handled=peak
                pending=None
        if pending is None and seq:
            # Evaluate the right leg against the last standardized element
            # before the candidate. Keep the boundary intact until resolved.
            prev=seq[-1]
            near,far=(prev.hi,prev.lo) if direction>0 else (prev.lo,prev.hi)
            if direction*(a.p-near)>0:
                gap=direction*(b.p-near)>0
                broke=direction*(b.p-far)<0
                note="首笔破坏后反向延伸" if broke else ("缺口反向确认" if gap else "无缺口分型")
                pending=j,gap,note
        top,bot=(j,j+1) if a.p>b.p else (j+1,j)
        append_span(seq,Span(points[top].p,points[bot].p,top,bot,b.at),direction)
        if len(seq)<3 or fractal(*seq[-3:])!=direction:
            continue
        x,y,z=seq[-3:]
        peak=y.ih if direction>0 else y.il
        if peak==handled:
            continue
        gap=x.hi < y.lo or x.lo > y.hi
        yield peak, gap, j+1, "缺口反向确认" if gap else "无缺口分型"


def segments(points):
    """Causal characteristic sequence subdivision. A gap needs opposite evidence."""
    out=[]
    start=0
    while start+3 < len(points):
        d=-points[start].d
        zd,zg=overlap3(points,start)
        # A partial history may start mid-leg. Do not anchor a falling
        # segment to a lower high (or a rising one to a higher low).
        if (zd<=zg and d*(points[start+2].p-points[start].p)>=0
                and d*(points[start+3].p-points[start+1].p)>0):
            out.append(replace(points[start],at=points[start+3].at,k=start,note="起点"))
            break
        start+=1
    while out and start+5<len(points):
        best=None
        for peak,gap,seen,note in feature_events(points,start,d):
            if best and seen>=best[0]:
                break
            if peak<start+3 or d*(points[peak].p-points[start].p)<=0:
                continue
            if any(d*(x.p-points[peak].p)>0 for x in points[start:seen+1]):
                continue
            if gap:
                opposite=next(feature_events(points,peak,-d),None)
                if not opposite:
                    continue
                seen=max(seen,opposite[2])
                if any(d*(x.p-points[peak].p)>0 for x in points[peak+1:seen+1]):
                    continue
            if not best or seen<best[0]:
                best=(seen,peak,note)
            if not gap:
                break
        if not best:
            break
        seen,peak,note=best
        out.append(replace(points[peak],at=max(out[-1].at,points[seen].at),k=peak,
                           note=note))
        start,d=peak,-d
    return out


def macd(bars):
    fast=slow=bars[0].c
    dea=0.
    result=[]
    for x in bars:
        fast+=(x.c-fast)*2/13
        slow+=(x.c-slow)*2/27
        dif=fast-slow
        dea+=(dif-dea)*.2
        result.append((dif,dea,2*(dif-dea)))
    return result


LABELS={"1":"一","2":"二","3":"三","L1":"类一","L2":"类二","L3":"类三",
        "P":"盘整背驰","T":"小转大候选","R":"共振","Z":"中枢震荡"}
LEVELS=["笔","线段","走势段","高阶走势"]
def describe(kind,side):
    return LABELS[kind]+("买" if side>0 else "卖")


def study(points, level, bars, osc, power="macd", enhanced=False, threshold=1.0):
    """Walk an immutable endpoint stream. No later recalculation of prior events."""
    centers, signals, divergences = [], [], []
    z=None
    start=0
    tags={}
    def strength(a,b):
        left,right=points[a],points[b]
        distance=abs(right.p-left.p)
        n=max(right.i-left.i,1)
        if power=="distance":
            return distance
        if power=="slope":
            return distance/n
        if power=="volume":
            return sum(x.v for x in bars[left.i+1:right.i+1])/n
        s=right.d
        return sum(max(0,s*m[2]) for m in osc[left.i+1:right.i+1])

    for j,pt in enumerate(points):
        if j<3:
            continue
        side=-pt.d
        def emit(kind,why,center=None):
            if kind in tags.setdefault(j,set()):
                return
            tags[j].add(kind)
            target=center or z or (centers[-1] if centers else None)
            signal=dict(i=pt.i,price=pt.p,at=pt.at,side=side,kind=kind,level=level,
                        label=describe(kind,side),reason=why,
                        zone=[target["zd"],target["zg"]] if target else None)
            if enhanced:
                # optional directional momentum recovery for the strategy, retain chart evidence
                signal["pass"]=side*(osc[pt.at][2]-osc[max(0,pt.at-1)][2])>=0
            else:
                signal["pass"]=True
            signals.append(signal)

        if z is None and j>=start+3:
            zd,zg=overlap3(points,j-3)
            if zd<=zg:
                ext=[x.p for x in points[j-3:j+1]]
                z=dict(start=j-3,i=points[j-3].i,end=pt.i,at=pt.at,zd=zd,zg=zg,
                       gg=max(ext),dd=min(ext),state="形成",level=level,n=3,
                       trend=0,mid=[])
                if centers:
                    old=centers[-1]
                    if z["dd"]>old["gg"]:
                        z["trend"]=1
                    elif z["gg"]<old["dd"]:
                        z["trend"]=-1
                    else:
                        z["state"]="扩展重叠"
                centers.append(z)
        if z is not None:
            z["end"]=pt.i
            z["n"]=j-z["start"]
            lo,hi=interval(points,j-1)
            z["mid"].append([pt.i,(lo+hi)/2])
            # The first reverse leg that remains outside breaks this center.
            above=pt.d==-1 and lo>z["zg"]
            below=pt.d==1 and hi<z["zd"]
            if above or below:
                emit("3","向上离开后首次回试低点高于 ZG" if above else "向下离开后首次回抽高点低于 ZD")
                z["state"]="上破" if above else "下破"
                z["brokenAt"]=pt.at
                # The leaving leg connects two centers. Its endpoint is not an
                # outer swing of both: counting it twice prevents any trend.
                inside=points[z["start"]:j-1]
                z["gg"]=max(x.p for x in inside)
                z["dd"]=min(x.p for x in inside)
                start=j-1
                z=None
            else:
                if z["n"]>3:
                    z["state"]="延伸" if z["n"]<9 else "九段以上"
                a=z["start"]-1
                beyond=pt.p>z["gg"] if pt.d>0 else pt.p<z["dd"]
                outside=pt.p>z["zg"] if pt.d>0 else pt.p<z["zd"]
                if a>=0 and outside and points[a+1].d==pt.d and j>=a+5:
                    before,now=strength(a,a+1),strength(j-1,j)
                    if before>0 and now<before*threshold:
                        trend=z["trend"]==pt.d and beyond
                        label="趋势背驰" if trend else "盘整背驰"
                        why=f"{label} · 离开与进入力度比 {now/before:.2f}"
                        divergences.append(dict(i=pt.i,at=pt.at,side=side,level=level,
                                                label=label,price=pt.p,ratio=round(now/before,4)))
                        if trend:
                            emit("1","两同向独立中枢后创新极值，"+why)
                        else:
                            emit("P",why)
                            if beyond:
                                emit("L1","单中枢或趋势未成立，创新极值且力度衰减")
                if z["n"]>3 and not outside and (pt.p-(z["zd"]+z["zg"])/2)*side<=0:
                    emit("Z","震荡低点在中轴下方" if side>0 else "震荡高点在中轴上方")
                z["gg"]=max(z["gg"],pt.p)
                z["dd"]=min(z["dd"],pt.p)
        prev=tags.get(j-2,set())
        if "1" in prev:
            emit("2","一类点后首轮反向运动及回试完成"+("，越过一类点" if side*(pt.p-points[j-2].p)<0 else ""))
        if j>=3 and side*(pt.p-points[j-2].p)>0:
            a,b=interval(points,j-3)
            c,e=interval(points,j-1)
            if max(a,c)<=min(b,e):
                for kind in ("2","3"):
                    if kind in prev:
                        emit("L"+kind,"前一同向腿为"+describe(kind,side)+"，区间重叠且回试未破前极值")
    return centers,signals,divergences


def analyze(bars, mode="strict", power="macd", enhanced=False, threshold=1.0):
    if not bars or mode not in ("strict","raw","fast") or power not in ("macd","distance","slope","volume"):
        raise ValueError("检查行情与规则参数")
    if not .1<=threshold<=1:
        raise ValueError("力度比应在 0.1 至 1 之间")
    merged,fxs=fractals(bars)
    locked,tail=strokes(fxs,mode)
    layers=[locked]
    for _ in LEVELS[1:]:
        layers.append(segments(layers[-1]))
    osc=macd(bars)
    zones,signals,divs=[],[],[]
    for n,pts in enumerate(layers):
        zs,ss,ds=study(pts,n,bars,osc,power,enhanced,threshold)
        zones+=zs
        signals+=ss
        divs+=ds
    # Derive cross-layer events only when both component events are observable.
    seen={}
    joint=[]
    for s in sorted(signals,key=lambda q:(q["at"],q["level"])):
        if s["kind"] not in ("1","2","3","L1","P"):
            continue
        key=(s["i"],s["side"])
        prior=seen.setdefault(key,{})
        if s["level"]-1 in prior:
            lo=prior[s["level"]-1]
            kind="T" if lo["kind"]=="1" and s["kind"]!="1" else "R"
            if (kind,s["level"]) not in prior:
                joint.append(dict(s,kind=kind,label=describe(kind,s["side"]),
                                  reason=LEVELS[s["level"]-1]+lo["label"]+" 与 "+LEVELS[s["level"]]+s["label"]+" 同一极值"))
                prior[(kind,s["level"])]=s
        prior.setdefault(s["level"],s)
    signals.extend(joint)
    signals.sort(key=lambda x:(x["at"],x["level"],x["kind"]))
    candidates=[]
    if tail and locked:
        _,prospective,_=study(locked+[tail],0,bars,osc,power,enhanced,threshold)
        candidates=[x for x in prospective if x["i"]==tail.i]
    return dict(bars=[asdict(b) for b in bars],count=len(merged),fx=[asdict(x) for x in fxs],
                layers=[[asdict(x) for x in pts] for pts in layers],tail=asdict(tail) if tail else None,
                zones=zones,signals=signals,divs=divs,candidates=candidates,
                macd=[[round(v,10) for v in m] for m in osc])

