"""Optional public quote smoke test. No account, order or credentials."""
from feeds import online
from core.structure import analyze
from market import binance
if __name__=="__main__":
    for provider,code in (("tencent","sh600519"),("yahoo","AAPL"),("yahoo","GC=F"),("binance","BTCUSDT")):
        try:
            if provider=="binance":
                bars,_=binance.snapshot(code,"1d")
                note="币安现货 UTC+8"
            else:
                bars,note=online(provider,code,"1d")
            d=analyze(bars,calibrated=True)
            print(provider,code,len(bars),bars[0].t,bars[-1].t,note,
                  "笔",max(0,len(d["layers"][0])-1),"L1 走势",max(0,len(d["layers"][1])-1-sum(p["note"]=="递归断点" for p in d["layers"][1])),
                  "信号",len(d["signals"]))
        except Exception as exc:
            print(provider,code,"ERROR",str(exc)[:140])

