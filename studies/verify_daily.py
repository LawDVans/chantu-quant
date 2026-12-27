"""Cross-check the report against separate invocations of the unmodified web engine."""
from studies.chan_daily import CACHE, analyze, backtest, Bar
from studies.build_guide import read
import json
from math import isclose

def verify():
    count=0
    sent=read("平仓明细.csv")
    checks=[("一买","1","123"),("二买","2","123"),("三买","3","123"),("标准三类","123","123"),
            ("只用一卖","123","1"),("只用二卖","123","2"),("只用三卖","123","3"),("标准三类增强","123","123")]
    events=read("固定持有观察.csv")
    for market,code,*_ in read("样本清单.csv"):
        bars=[Bar(**d) for d in json.loads((CACHE/(code+".json")).read_text(encoding="utf8"))]
        d=analyze(bars)
        for name,entry,exit_ in checks:
            r=backtest(d if name!="标准三类增强" else analyze(bars,enhanced=True),
                       {"entry":list(entry),"exit":list(exit_)})
            expected=[t for t in sent if t[1]==code and t[2]==name]
            assert len(expected)==r["count"]
            for a,b in zip(expected,r["trades"]):
                assert [a[3],a[5],a[7],a[9],a[10],a[11]]==[b[k] for k in ("signal","confirmed","start","trigger","sellAt","end")]
                assert float(a[14])==b["ret"]
            count+=1
        times={b.t:i for i,b in enumerate(bars)}
        for _,ticker,kind,length,start,end,net,_ in events:
            if ticker!=code:
                continue
            i,j=times[start],times[end]
            assert j-i==int(length)
            assert any(s["level"]==0 and s["label"]==kind and s["at"]==i-1 for s in d["signals"])
            shares=1/(bars[i].o*1.0002*1.0003)
            assert isclose(float(net),shares*bars[j].o*.9998*.9997-1,abs_tol=1e-12)
    print(count,"direct backtests and",len(events),"event outcomes verified")

if __name__=="__main__":
    verify()
