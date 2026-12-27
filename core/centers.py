"""Center geometry for the 2.0 adjacent-level study. All indices refer to locked endpoints."""


def limits(points, index, lower):
    a,b=points[index:index+2]
    if lower is None:
        return min(a.p,b.p),max(a.p,b.p)
    # A completed lower move may have an internal extreme beyond either endpoint.
    parts=lower.ranges[a.k:b.k]
    if not parts or any(t is None for t in parts):
        raise ValueError("次级走势缺失或跨越了递归断点")
    return min(t[0] for t in parts),max(t[1] for t in parts)


def overlap(ranges,start):
    triple=ranges[start:start+3]
    if len(triple)!=3 or any(t is None for t in triple):
        raise ValueError("需要三个连续完成的次级走势")
    return max(t[0] for t in triple),min(t[1] for t in triple)


def initialize(z,points,ranges):
    start=z["start"]
    proof=[]
    for k in range(start,start+3):
        a,b=points[k:k+2]
        low,high=ranges[k]
        proof.append(dict(i=a.i,end=b.i,at=b.at,low=low,high=high,d=b.d))
    z.update(proof=proof,baseEnd=proof[-1]["end"],confirmedEnd=proof[-1]["at"],
             dd=min(s["low"] for s in proof),gg=max(s["high"] for s in proof),
             direction=proof[0]["d"],pending=None)


def extend(z,points,ranges,j):
    """Hold an outbound movement outside the solid box until a return is observed."""
    p=points[j]
    end=j-1 if p.p>z["zg"] or p.p<z["zd"] else j
    last=z["start"]+z["n"]
    for k in range(last,end):
        lo,hi=ranges[k]
        z["dd"]=min(z["dd"],lo)
        z["gg"]=max(z["gg"],hi)
        z["mid"].append([points[k+1].i,(lo+hi)/2])
    if end>last:
        z.update(end=points[end].i,n=end-z["start"],confirmedEnd=p.at)
    z["pending"]=p.i if end<j else None
