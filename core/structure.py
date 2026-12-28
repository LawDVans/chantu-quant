"""A stroke-based experimental interpretation of lessons 17, 20, 33, 35 and 83."""
from dataclasses import asdict, replace
from bisect import bisect_right
from engine import describe, fractals, interval, macd, overlap3
from core.dynamics import changes, compare
from core import centers

RESET="递归断点"


def intact(side, low_or_high, pullback):
    return side*(pullback-low_or_high)>=0


def holds(bars,start,end,side,level):
    return all(intact(side,level,b.l if side>0 else b.h) for b in bars[start:end+1])


class Layer:
    """Consume immutable endpoints in confirmation order. Each break emits one event."""
    def __init__(self,level,bars,osc,*,require_center=False,canonical=False,lower=None,calibrated=False):
        self.level,self.bars,self.osc = level,bars,osc
        self.points,self.zones,self.events,self.signals,self.divs = [],[],[],[],[]
        self.up,self.mark,self.start = [],{},0
        self.z = None
        self.direction = 0
        self.calibrated=calibrated
        self.review=[]
        self.weakBuys=[]
        self.canonical=canonical=canonical or calibrated
        self.lower=lower
        self.ranges=[]
        self.require_center=require_center or canonical
        if canonical and level and (lower is None or lower.level+1!=level or not lower.canonical):
            raise ValueError("严格递归需要相邻的次级结构")
        self.promotions=[]
        self.chain=0
        self.first_zone=0

    def transition(self,p,action,direction=0):
        self.events.append(dict(at=p.at,i=p.i,level=self.level,action=action,
                                zone=self.z['i'],direction=direction,trend=self.z['trend']))
        if self.canonical:
            self.events[-1].update({k:self.z[k] for k in ("end","zd","zg","gg","dd","n")})

    def triple(self,start):
        if self.canonical:
            return centers.overlap(self.ranges,start)
        return overlap3(self.points,start)

    def promote(self,side,p):
        # A turn at this level is final only on a change in confirmed exit direction.
        if side==self.direction:
            return
        linked=bool(self.up and self.direction)
        left = self.up[-1].k+1 if linked else self.z['start']
        choices = [(j,self.points[j]) for j in range(left,len(self.points)-1)
                   if self.points[j].d==-side]
        if not choices:
            return
        k,vertex = min(choices,key=lambda pair:side*pair[1].p)
        if linked and (vertex.p-self.up[-1].p)*vertex.d<=0:
            return
        cut=bool(self.up and not linked)
        if linked:
            # Keep the base triple's original indices, never the zone's later extension.
            start=self.up[-1].k
            children=[]
            for z in reversed(self.zones):
                if z["start"]<start:
                    break
                if z["start"]+3<=k and z["at"]<=p.at:
                    children.append(dict(i=z['i'],at=z['at'],end=self.points[z["start"]+3].i,
                                         zd=z["zd"],zg=z["zg"]))
            # A global center can straddle the turn. Retest overlap *inside* the
            # leg, without changing previously locked centers or the pivot.
            source="已有中枢" if children else "无完整中枢"
            if self.require_center and not children:
                for a in range(start,k-2):
                    zd,zg=self.triple(a)
                    if zd<=zg:
                        last=self.points[a+3]
                        children.append(dict(i=self.points[a].i,at=last.at,end=last.i,zd=zd,zg=zg))
                        source="内部三段重合"
                        break
            accepted=bool(children) or not self.require_center
            self.promotions.append(dict(level=self.level+1,first=self.up[-1].i,i=vertex.i,
                                        at=p.at,parts=k-start,children=children[::-1],accepted=accepted,source=source))
            cut=not accepted
        self.up.append(replace(vertex,at=p.at,k=k,note=RESET if cut else "反向离开并完成回试"))
        self.direction=side

    def context(self,p):
        """Compare same-direction entering and departing legs only."""
        z=self.z
        if not z or z['start']==self.chain or len(self.points)<z['start']+4:
            return None
        a,b=self.points[z['start']-1:z['start']+1]
        if p.d!=b.d or p.d*(p.p-(z['zg'] if p.d>0 else z['zd']))<=0:
            return None
        dd,gg=z['dd'],z['gg']
        direction=z['trend']
        if self.calibrated and z['pending'] is not None:
            # The previous excursion is now part of the return. Its full
            # range must be considered before deciding whether this is a new high/low.
            lo,hi=self.ranges[-1]
            dd,gg=min(dd,lo),max(gg,hi)
            if direction:
                prev=self.zones[-2]
                if dd<=prev["gg"] and gg>=prev["dd"]:
                    direction=0
        beyond=p.p>gg if p.d>0 else p.p<dd
        return dict(trend=beyond and direction==p.d,beyond=beyond,
                    **compare(self.bars,self.osc,a,b,self.points[-1],p,p.at))

    def feed(self,p):
        j=len(self.points)
        if self.require_center and p.note==RESET:
            # Keep the new anchor. A missing child center interrupts every
            # higher-level chain, so no center or trade can straddle this gap.
            if self.z:
                self.z.update(state=RESET,brokenAt=p.at)
            self.events.append(dict(at=p.at,i=p.i,level=self.level,action=RESET,zone=p.i,
                                    direction=0,trend=0))
            self.chain=self.start=j
            self.first_zone=len(self.zones)
            self.z=None
            self.direction=0
            self.mark.clear()
            if j and self.canonical:
                self.ranges.append(None)
            self.points.append(p)
            return
        evidence=self.context(p)
        self.points.append(p)
        pts=self.points
        if self.canonical and j:
            if p.at<=pts[j-1].at or p.i<=pts[j-1].i or p.d==pts[j-1].d:
                raise ValueError("走势须按确认顺序交替且不可跨断点")
            self.ranges.append(centers.limits(pts,j-1,self.lower))
        side=-p.d
        def review(kind,why):
            self.review.append(dict(kind=kind,side=side,level=self.level,i=p.i,at=p.at,
                                    price=p.p,why=why))
        def emit(kind,reason,force=None):
            target=self.z or (self.zones[-1] if self.zones else None)
            item=dict(i=p.i,price=p.p,at=p.at,side=side,kind=kind,level=self.level,
                      label=describe(kind,side),reason=reason,force=force,
                      zone=[target["zd"],target["zg"]] if target else None)
            item["pass"]=True
            if self.canonical and target:
                item.update(zoneStart=target["i"],zoneAt=target["at"])
            self.signals.append(item)
            self.mark.setdefault(j,set()).add(kind)

        if self.z is None and j>=self.start+3:
            zd,zg=self.triple(j-3)
            if zd<=zg:
                outer=[v.p for v in pts[j-3:j+1]]
                z=dict(start=j-3,i=pts[j-3].i,end=p.i,at=p.at,zd=zd,zg=zg,gg=max(outer),
                       dd=min(outer),state="形成",trend=0,level=self.level,mid=[],n=3)
                if self.canonical:
                    centers.initialize(z,pts,self.ranges)
                if len(self.zones)>self.first_zone:
                    old=self.zones[-1]
                    z['trend']=1 if z['dd']>old['gg'] else -1 if z['gg']<old['dd'] else 0
                    z['state']="同向新生" if z['trend'] else "波动区间重叠"
                self.z=z
                self.zones.append(z)
                self.transition(p,z["state"])
        z=self.z
        if z and j>z["start"]+3:
            lo,hi=self.ranges[j-1] if self.canonical else interval(pts,j-1)
            above=p.d<0 and lo>=z['zg'] and hi>z['zg']
            below=p.d>0 and hi<=z['zd'] and lo<z['zd']
            if not self.canonical:
                z['n']=j-z['start']
            if above or below:
                boundary=z["zg"] if above else z["zd"]
                if holds(self.bars,pts[j-1].i+1,p.at,side,boundary):
                    emit("3","向上离开后首次回试守住中枢上沿" if above else "向下离开后首次回抽受阻于中枢下沿")
                elif self.calibrated:
                    review("3","确认前失守" if holds(self.bars,pts[j-1].i+1,p.i,side,boundary) else "回试影线越界")
            # A boundary touch can hold a third point but is still a nonempty
            # intersection with the original closed center interval.
            if (above or below) and (not self.canonical or lo>z["zg"] or hi<z["zd"]):
                z.update(state="上破" if above else "下破",brokenAt=p.at)
                if self.canonical:
                    z.update(departure=pts[j-1].i,retest=p.i,pending=None)
                else:
                    z["end"]=p.i
                    inside=pts[z["start"]:j-1]
                    z.update(gg=max(q.p for q in inside),dd=min(q.p for q in inside))
                self.transition(p,z["state"],side)
                self.promote(side,p)
                self.start,self.z=j-1,None
            else:
                if evidence and evidence["slow"]:
                    trend=evidence["trend"]
                    label="趋势背驰" if trend else "盘整背驰"
                    self.divs.append(dict(i=p.i,at=p.at,side=side,level=self.level,label=label,
                                          entering=pts[z["start"]-1].i,
                                          price=p.p,force=evidence))
                    if trend:
                        emit("1","两个同向分离中枢后创新极值，离开力度弱于进入力度",evidence)
                    else:
                        emit("P","中枢震荡中的同向动力衰减",evidence)
                        if evidence["beyond"]:
                            emit("L1","创新极值且推进减弱，尚未满足趋势条件",evidence)
                if self.canonical:
                    centers.extend(z,pts,self.ranges,j)
                else:
                    z["mid"].append([p.i,(lo+hi)/2])
                    z.update(end=p.i,gg=max(z['gg'],p.p),dd=min(z['dd'],p.p))
                z["state"]="向上离开待回试" if p.p>z["zg"] else "向下离开待回试" if p.p<z["zd"] else "延伸"
                if z['trend'] and len(self.zones)>1:
                    old=self.zones[-2]
                    if z['dd']<=old['gg'] and z['gg']>=old['dd']:
                        z.update(state="波动区间重叠",trend=0)
                self.transition(p,z["state"])
        prev=self.mark.get(j-2,set())
        if "1" in prev and intact(side,pts[j-2].p,p.p) and holds(
                self.bars,pts[j-2].i+1,p.at,side,pts[j-2].p):
            emit("2","一类点后首次回试，含影线在内未越过一类点极值")
            first,bounce=pts[j-2:j]
            self.signals[-1]["retest"]=dict(first=first.i,anchor=first.p,bounce=bounce.i,
                high=bounce.p,extreme=(min(b.l for b in self.bars[first.i+1:p.at+1]) if side>0
                                      else max(b.h for b in self.bars[first.i+1:p.at+1])))
            if self.canonical:
                self.signals[-1]["retest"].update(firstAt=first.at,bounceAt=bounce.at)
        elif "1" in prev:
            first=pts[j-2]
            if side>0 and p.p<first.p:
                # Lesson 101. Keep the weaker second buy on a separate drawing
                # layer. It must not seed orders or derived second-class signals.
                bounce=pts[j-1]
                self.weakBuys.append(dict(i=p.i,at=p.at,level=self.level,side=1,kind="2",
                    price=p.p,label="二买",weak=True,displayOnly=True,
                    reason="首次回调端点低于对应一买，黄色标注只供观察，不参与严格二买回测。",
                    retest=dict(first=first.i,anchor=first.p,firstAt=first.at,bounce=bounce.i,
                                high=bounce.p,bounceAt=bounce.at,
                                extreme=min(b.l for b in self.bars[first.i+1:p.at+1]))))
            if self.calibrated:
                review("2","低于一买·黄色标注" if side>0 and p.p<first.p else
                       "确认前失守" if holds(self.bars,first.i+1,p.i,side,first.p) else "首次回试越界")
        if j>=self.chain+3 and side*(p.p-pts[j-2].p)>0:
            a,b=interval(pts,j-3)
            c,d=interval(pts,j-1)
            if max(a,c)<=min(b,d):
                for kind in ("2","3"):
                    if kind in prev:
                        emit("L"+kind,"前一同向回试为"+describe(kind,side)+"，再次回试未破前极值")


def align(layers):
    """Use only parent events already observed at the child's confirmation bar."""
    for lower,higher in zip(layers,layers[1:]):
        regime=[(e['at'],e['direction'] or e['trend']) for e in higher.events
                if e['direction'] or e['action'] in ('形成','波动区间重叠','同向新生',RESET)]
        pivot_times=[p.at for p in higher.points]
        divs={v['at']:v['side'] for v in higher.divs}
        for s in lower.signals:
            j=bisect_right(regime,(s['at'],2))-1
            s["parent"]=regime[j][1] if j>=0 else 0
            s["parentAt"]=regime[j][0] if j>=0 else None
            k=bisect_right(pivot_times,s["at"])-1
            s["joint"]=k>=0 and divs.get(pivot_times[k])==s["side"]
            s["jointAt"]=pivot_times[k] if s["joint"] else None


def analyze(bars,*,require_center=False,canonical=False,calibrated=False):
    if len(bars)<2:
        raise ValueError("缺少可分析的 K 线")
    merged,fx=fractals(bars,right_close=calibrated)
    osc=macd(bars)
    base=Layer(0,bars,osc,require_center=require_center,canonical=canonical,calibrated=calibrated)
    warnings=[]
    decisions=[]
    pending=tip=None
    for f,locked in changes(fx,revised=calibrated):
        if pending:
            # A warning never disappears, including when it is superseded.
            broken=next((i for i in range(pending["at"]+1,f.at+1)
                         if not holds(bars,i,i,pending['side'],pending['price'])),None)
            pending.update(ended=broken or f.at,status="确认" if locked and not broken else "撤销")
            pending=None
        if locked:
            # Save MACD-only reference before adding the point to the immutable history.
            comp=base.context(locked)
            if comp and comp['trend'] and comp['macdWeak']:
                decisions.append(dict(i=locked.i,at=locked.at,side=-locked.d,kind="1",
                                      price=locked.p,level=0,label="MACD 一类点"))
            base.feed(locked)
        tip=f
        if len(base.points)<3:
            continue
        comp=base.context(f)
        metric=comp or compare(bars,osc,*base.points[-3:],f,f.at)
        if (metric['slow'] and metric['reverse']>=.12
                and holds(bars,f.i+1,f.at,-f.d,f.p)):
            pending=dict(i=f.i,at=f.at,side=-f.d,price=f.p,status="观察",ended=None,
                         label="底预警" if f.d<0 else "顶预警",kind="W",level=0,
                         reason="同向动力减弱，反向推动达到前一段幅度的 12%",force=metric,
                         trend=bool(comp and comp["trend"]),swing=abs(f.p-base.points[-1].p))
            warnings.append(pending)
    if pending:
        for i in range(pending["at"]+1,len(bars)):
            if not holds(bars,i,i,pending['side'],pending['price']):
                pending.update(ended=i,status="撤销")
                break
    levels=[base]
    for n in range(1,4):
        layer=Layer(n,bars,osc,require_center=require_center,canonical=canonical,lower=levels[-1],calibrated=calibrated)
        for p in levels[-1].up:
            layer.feed(p)
        levels.append(layer)
    align(levels)
    def gather(field):
        return sorted([e for layer in levels for e in getattr(layer,field)],key=lambda e:(e["at"],e["level"]))
    return dict(bars=[asdict(b) for b in bars],count=len(merged),fx=[asdict(f) for f in fx],
                calibrated=calibrated,review=gather("review"),weakBuys=gather("weakBuys"),
                macd=osc,layers=[[asdict(x) for x in L.points] for L in levels],
                zones=gather("zones"),events=gather("events"),divs=gather("divs"),
                promotions=[e for e in gather("promotions") if e["level"]<len(levels)],
                signals=gather("signals"),warnings=warnings,reference=decisions,
                candidates=[w for w in warnings if w["status"]=="观察"],
                tail=asdict(tip) if tip else None)
