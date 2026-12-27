"""Reproducible BTC/ETH research and causal-prefix audit. Run as python -m studies.crypto."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

from core.structure import analyze
from market.binance import snapshot, SYMBOLS
from strategies.compare import experiments,warning_summary,EXITS
from dataclasses import asdict
from engine import Bar
import feeds


def audit(bars,data,cuts):
    """Compare newly computed history against each observable prefix of the full run."""
    checks=0
    fullsim=experiments(data)
    for n in sorted(set(cuts)):
        if n<2 or n>=len(bars):
            continue
        part=analyze(bars[:n])
        for field in ("signals","divs","events","reference","fx"):
            if part[field]!=[s for s in data[field] if s["at"]<n]:
                raise AssertionError((field,n))
        for i,(a,b) in enumerate(zip(part['layers'],data['layers'])):
            if a!=[p for p in b if p['at']<n]:
                raise AssertionError(("layer",i,n))
        expected=[dict(w,status="观察",ended=None) if w["ended"] is not None and w["ended"]>=n else w
                  for w in data["warnings"] if w["at"]<n]
        if expected!=part["warnings"]:
            raise AssertionError(("warnings",n))
        for before,after in zip(experiments(part),fullsim):
            if before["trades"]!=[t for t in after["trades"] if t["sellAt"]+1<n]:
                raise AssertionError(("fills",n,before["id"]))
            for trade in [*before["trades"],*([before["position"]] if before["position"] else [])]:
                entries=[*after["trades"],*([after["position"]] if after["position"] else [])]
                if not any(all(row[k]==trade[k] for k in ("at","entry","start","signal")) for row in entries):
                    raise AssertionError(("entry",n,before["id"]))
        checks+=1
    return checks


def study(code,period,n,offline,steps,frozen=None):
    if frozen:
        sample=frozen[(code,period)]
        src=feeds.LOCAL/"crypto-samples"/(sample["sample"]+".json")
        bars=[Bar(**b) for b in json.loads(src.read_text(encoding="utf8"))]
        if sample['sample']!=sha256(repr(bars).encode()).hexdigest():
            raise ValueError('保存的行情与原报告指纹不符')
        m=dict(gap=sample['gap'],closedAt=[sample['until']])
    else:
        bars,m=snapshot(code,period,n,offline=offline)
        folder=feeds.LOCAL/"crypto-samples"
        folder.mkdir(exist_ok=True,parents=True)
        path=folder/(sha256(repr(bars).encode()).hexdigest()+".json")
        if not path.exists():
            path.write_text(json.dumps([asdict(b) for b in bars],allow_nan=False),encoding="utf8")
    data=analyze(bars)
    cuts=[int(len(bars)*i/(steps+1)) for i in range(1,steps+1)]
    for label in ("1","2","3"):
        event=next((s for s in reversed(data["signals"]) if s['kind']==label),None)
        if event:
            cuts.extend((event['at'],event['at']+1))
    cases=audit(bars,data,cuts)
    return dict(symbol=code,period=period,first=bars[0].t,until=m["closedAt"][-1],gap=m["gap"],
                size=len(bars),audit=cases,sample=sha256(repr(bars).encode()).hexdigest(),
                counts=[len(layer) for layer in data['layers']],warnings=warning_summary(data),
                signals=Counter(s["label"] for s in data['signals'] if not s['level']),
                metrics=experiments(data),alternative={k:experiments(data,exit_rule=k) for k in EXITS if k!="all"})


def main():
    p=argparse.ArgumentParser()
    source=p.add_mutually_exclusive_group()
    source.add_argument("--online",action="store_true")
    source.add_argument("--frozen",action="store_true",help="use the last report's saved local samples")
    p.add_argument("--steps",type=int,default=10)
    p.add_argument("--n",type=int,default=20000)
    args=p.parse_args()
    results=[]
    folder=Path("交付")/"2.0策略研究"
    frozen=None
    if args.frozen:
        frozen={(r["symbol"],r["period"]):r for r in json.loads((folder/"实验明细.json").read_text(encoding="utf8"))}
    for period in ("15m","60m","4h","1d"):
        for code in SYMBOLS:
            r=study(code,period,args.n,not args.online,args.steps,frozen)
            print(code,period,r["size"],r["audit"],r['counts'],flush=True)
            results.append(r)
    folder.mkdir(exist_ok=True,parents=True)
    (folder/"实验明细.json").write_text(json.dumps(results,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
    from studies.crypto_report import report
    report(results,folder)
    manifest={r['symbol']+'/'+r['period']:{k:r[k] for k in ('sample','gap','until')} for r in results}
    directory=feeds.LOCAL/"crypto-samples"
    manifest_file=directory/"index.tmp"
    manifest_file.write_text(json.dumps(manifest),encoding="utf8")
    manifest_file.replace(directory/"index.json")


if __name__=="__main__":
    main()
