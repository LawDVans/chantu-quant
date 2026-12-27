"""Optional public quote smoke test. No account, order or credentials."""
from feeds import online
from engine import analyze
if __name__=="__main__":
    for provider,code in (("tencent","sh600519"),("yahoo","AAPL"),("yahoo","GC=F"),("binance","BTCUSDT")):
        try:
            bars,note=online(provider,code,"1d")
            d=analyze(bars)
            print(provider,code,len(bars),bars[0].t,bars[-1].t,note,
                  "笔",max(0,len(d["layers"][0])-1),"线段",max(0,len(d["layers"][1])-1),
                  "信号",len(d["signals"]))
        except Exception as exc:
            print(provider,code,"ERROR",str(exc)[:140])

