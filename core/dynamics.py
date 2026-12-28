"""Experimental, causal measures. Thresholds are research assumptions, not axioms."""
from dataclasses import replace
from engine import Point


def changes(fractals, *, revised=False):
    """Yield a new mutable tip, and the pivot it has just frozen, if any."""
    tip = None
    for f in fractals:
        frozen = None
        if tip:
            if f.d==tip.d:
                if f.d*(f.p-tip.p)<=0:
                    continue
            else:
                top,bot = (tip,f) if tip.d>0 else (f,tip)
                # 2007-09-18 revision: disjoint merged triples and at least
                # three original bars strictly between the two extrema.
                gap=f.k-tip.k
                valid=gap>=3 and f.i-tip.i>=4 if revised else gap>=4
                if not valid or top.hi<=bot.hi or top.lo<=bot.lo:
                    continue
                frozen = replace(tip,at=f.at)
        tip = f
        yield tip,frozen


def force(bars, osc, a: Point, b: Point):
    """Relative displacement, speed per bar, efficiency, directional MACD and volume."""
    n = b.i-a.i
    path = bars[a.i+1:b.i+1]
    distance = abs(b.p-a.p)
    travel = sum(x.h-x.l+abs(x.o-bars[i-1].c) for i,x in enumerate(path,a.i+1))
    area = sum(max(0.,b.d*osc[i][2]) for i in range(a.i+1,b.i+1))
    half = n//2
    change = None
    scale=abs(a.p) or distance or 1.
    if half:
        middle = bars[a.i+half].c
        change = (b.d*((b.p-middle)/(n-half)-(middle-a.p)/half))/scale
    return dict(move=distance/scale, speed=distance/scale/n, efficiency=distance/max(travel,distance,1e-12),
                volume=sum(x.v for x in path)/n, macd=area/scale, acceleration=change)


def compare(bars,osc,a,b,c,d,seen):
    before,now = force(bars,osc,a,b),force(bars,osc,c,d)
    ratios = {k:round(now[k]/before[k],5) if before[k] else None
              for k in ('move','speed','efficiency','volume','macd')}
    weaker = [k for k,r in ratios.items() if r is not None and r<1]
    reverse = -d.d*(bars[seen].c-d.p)/max(abs(c.p-d.p),1e-12)
    physical = sum(k in weaker for k in ('move','speed','efficiency'))
    # A falling MACD or volume alone can never qualify.
    soft = physical>=2 and (len(weaker)>=3 or (now['acceleration'] or 0)<0)
    return dict(ratios=ratios,reverse=round(reverse,5),slow=soft,
                acceleration=now['acceleration'], macdWeak='macd' in weaker)
