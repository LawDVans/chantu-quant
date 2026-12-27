"""Causal observations of a retest. Child events never rewrite parent pivots."""
from math import isclose
from engine import fractals,macd,overlap3
from core.dynamics import changes,compare

STYLES=("强反弹·浅回调","强反弹·深回调","弱反弹·浅回调","弱反弹·深回调")
MINUTES={"15m":15,"60m":60,"4h":240}


def windows(data):
    points=data['layers'][0]
    ones={s['at'] for s in data['signals'] if s['kind']=='1' and s['side']>0 and s['level']==0}
    for j in range(1,len(points)-1):
        if points[j]['at'] in ones:
            yield j,points[j+1]['i'],points[j+1]['at'],points[j+2]['at'] if j+2<len(points) else len(data['bars'])


def classify(points,j,bars,at):
    high,first,peak=points[j-1:j+2]
    decline=(high["p"]-first["p"])/high["p"]/(first["i"]-high["i"])
    advance=(peak["p"]-first["p"])/first["p"]/(peak["i"]-first["i"])
    low=min(b["l"] for b in bars[peak["i"]+1:at+1])
    depth=(peak["p"]-low)/(peak["p"]-first["p"])
    style=STYLES[(0 if advance>=decline else 2)+(0 if depth<=.5 else 1)]
    return dict(style=style,depth=depth,speed=advance/decline,low=low,
                first=first["i"],floor=first["p"],peak=peak["p"],bounce=peak["i"])


def same_parent(child,bars,step):
    if len(child)!=len(bars)*step:
        return False
    for i,b in enumerate(bars):
        group=child[i*step:(i+1)*step]
        prices=group[0].o,max(k.h for k in group),min(k.l for k in group),group[-1].c
        if group[0].t!=b['t'] or any(not isclose(x,b[k],rel_tol=1e-10) for x,k in zip(prices,'ohlc')):
            return False
    return True


def divergence(points,child,osc):
    """Two comparable downs around a three-leg overlap. C must make a fresh low."""
    if len(points)<6:
        return None
    legs=points[-6:]
    a,b,c,d,e,f=legs
    if f.d!=-1 or f.p>=min(b.p,d.p):
        return None
    zd,zg=overlap3(legs,1)
    if zd>zg or a.p<=zg or f.p>=zd:
        return None
    force=compare(child,osc,a,b,e,f,f.at)
    if not force["slow"] or force["reverse"]<.12:
        return None
    # A distinct preceding, higher center is required to call this a trend.
    trend=False
    for k in range(len(points)-9,-1,-1):
        lo,hi=overlap3(points,k)
        if lo<=hi:
            trend=min(q.p for q in points[k:k+4])>max(q.p for q in legs[1:5])
            break
    return dict(zd=zd,zg=zg,pattern="双中枢下移" if trend else "单中枢盘背",
                start=a.i,extreme=f.i,price=f.p,observed=f.at,force=force,
                vertices=[dict(t=child[q.i].t,p=q.p) for q in legs])


def detect(child,step,bounce,armed):
    """Use parent-close decisions for every variant, including the first fractal."""
    high=max(k.h for k in child[:step])
    origin=next(i for i,k in enumerate(child[:step]) if k.h==high)
    local=child[origin:]
    _,fx=fractals(local)
    osc=macd(local)
    fixed=[]
    found={}
    def observe(key,pts):
        if key in found:
            return
        e=divergence(pts,local,osc)
        if not e:
            return
        decision=max(armed,bounce+(origin+e["observed"])//step)
        end=(decision-bounce+1)*step-origin
        if end>len(local) or min(b.l for b in local[:end])<e["price"]:
            return
        if local[end-1].c<=e["price"]:
            return
        e.update(at=decision,i=bounce+(origin+e["extreme"])//step,
                 seen=local[e["observed"]].t,turn=local[e["extreme"]].t)
        found[key]=e
    for tip,locked in changes(fx):
        if locked:
            fixed.append(locked)
            if locked.d<0:
                observe("locked",fixed)
        if tip.d<0:
            observe("tip",fixed+[tip])
        if len(found)==2:
            break
    return found
