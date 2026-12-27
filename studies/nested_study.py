"""Reproducible second-buy typology and nested advance experiments."""
import json
from collections import Counter
from pathlib import Path

from core.nested import MINUTES
from core.structure import analyze,RESET
from studies.nested_samples import samples
from studies.second import verify_returns
from strategies.nested import study

OUT=Path("交付/次级别二买研究")


def recursion(data):
    """Independent structural L1 -> L0 check, without assigning levels by clock."""
    pts=data["layers"][1]
    ones={s['at'] for s in data['signals'] if s['level']==1 and s['kind']=='1' and s['side']==1}
    twos={s['retest']['first']:s['at'] for s in data['signals'] if s['level']==1 and s['kind']=='2' and s['side']==1}
    outcome=Counter(firsts=len(ones),seconds=len(twos))
    for j,p in enumerate(pts[:-1]):
        if p['at'] not in ones or pts[j+1]['note']==RESET:
            continue
        high=pts[j+1]
        stop=pts[j+2]['at'] if j+2<len(pts) else len(data['bars'])
        for d in data['divs']:
            if d['level'] or d['side']<0 or d['i']<=high['i']:
                continue
            when=max(d['at'],high['at'])
            if when>=stop or min(b['l'] for b in data['bars'][p['i']+1:when+1])<p['p']:
                continue
            outcome["early"]+=1
            outcome["matched"]+=int(p['i'] in twos)
            break
    return dict(outcome)


def audit(bars,data,report,code,tf,end):
    """Test early triggers before and after the first observation and at outcome."""
    cuts={len(bars)//2}
    for key in ("tip","locked"):
        s=next((a for a in report.get("alerts",[]) if a["rule"]==key),None)
        if s:
            cuts.update([s['at'],s['at']+1])
            if s['resolved'] is not None:
                cuts.add(s["resolved"])
    checked=0
    for n in sorted(cuts):
        if not 2<=n<len(bars):
            continue
        part=study(analyze(bars[:n],require_center=True),code,tf,bars[n].t)
        assert part['cases']==[s for s in report['cases'] if s['at']<n]
        if tf in MINUTES:
            assert part['available']
            def signals(r):
                return sorted((s['at'],s['rule'],s['first'],s['price'],s['style'],s['conflict']) for s in r['alerts'] if s['at']<n)
            assert signals(part)==signals(report),(code,tf,n)
        for name in ("rows","early"):
            for a,b in zip(part.get(name,[]),report.get(name,[])):
                assert a["trades"]==[t for t in b["trades"] if t["sellAt"]+1<n]
                if a["position"]:
                    rows=b["trades"]+([b['position']] if b['position'] else [])
                    assert any(all(t[k]==v for k,v in a["position"].items() if k!="source") for t in rows)
        checked+=1
    return checked


def run(bars,code,tf,end,batch):
    data=analyze(bars,require_center=True)
    result=study(data,code,tf,end)
    if tf in MINUTES and not result["available"]:
        raise ValueError((code,tf,batch,result["reason"]))
    for row in result["rows"]+result.get('early',[]):
        verify_returns(row,bars)
    checks=audit(bars,data,result,code,tf,end)
    for s in result['cases']+result.get('alerts',[]):
        s.update(firstTime=bars[s['first']].t,turnTime=bars[s['i']].t,
                 confirmTime=bars[s['at']+1].t if s['at']+1<len(bars) else end)
    return dict(code=code,tf=tf,end=end,start=bars[0].t,batch=batch,n=len(bars),checks=checks,
                recursive=recursion(data),**result)


def main():
    results=[]
    for code,tf,batch,bars,end in samples():
        result=run(bars,code,tf,end,batch)
        if len(results)%10==0:
            print(code,tf,batch,len(bars),result['checks'],flush=True)
        results.append(result)
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/"逐笔数据.json").write_text(json.dumps(results,ensure_ascii=False,allow_nan=False),encoding="utf8")
    print("complete",len(results),sum(r['checks'] for r in results),flush=True)
    from studies.nested_report import report
    report(results,OUT)


if __name__=="__main__":
    main()
