"""Daily cross-market experiment. Run from the project root with python -m studies.chan_daily."""
import csv
import hashlib
import json
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean, median
from dataclasses import asdict

from engine import Bar, analyze
from feeds import online, validate
from research import backtest, stats

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "tmp" / "daily-2018-25"
OUT = ROOT / "交付" / "买卖点研究"
PANEL = {
    "A股": "600519.SS 000858.SZ 600036.SS 601318.SS 601398.SS 000001.SZ 600900.SS 600028.SS 601088.SS 600030.SS 600276.SS 000333.SZ 000651.SZ 000002.SZ 002594.SZ 002415.SZ 600031.SS 600104.SS 601899.SS 600887.SS",
    "美股": "AAPL MSFT GOOGL AMZN NVDA META TSLA JPM BAC V MA JNJ PFE XOM CVX CAT WMT KO MCD DIS",
    "期货": "GC=F SI=F HG=F NG=F ZC=F ZS=F",
    "数字货币": "BTC-USD ETH-USD",
}
WINDOWS = {"全期": ("2018", "2026"), "前半": ("2018", "2022"), "后半": ("2022", "2026")}
# Original eligibility screen on Yahoo's full ten-year response, before any backtest.
EXCLUDED = {c: "2019-01-07" for c in "600519.SS 600036.SS 601318.SS 601398.SS 600028.SS 601088.SS 600276.SS 600104.SS 600031.SS 600887.SS".split()}
EXCLUDED.update({"002415.SZ": "2024-03-29", "HG=F":"2019-05-17"})
STD = "123"
# Key, entry, exit, layer, variant. Entry and exit types are separate independent runs.
SPECS = [
    ("一买", "1", STD, 0, ""), ("二买", "2", STD, 0, ""), ("三买", "3", STD, 0, ""),
    ("标准三类", STD, STD, 0, ""), ("一二买", "12", STD, 0, ""), ("二三买", "23", STD, 0, ""),
    ("二买未破底", "2", STD, 0, "hold"), ("二买破底", "2", STD, 0, "break"),
    ("只用一卖", STD, "1", 0, ""), ("只用二卖", STD, "2", 0, ""), ("只用三卖", STD, "3", 0, ""),
    ("标准三类增强", STD, STD, 0, "enhanced"),
    ("类一买", "L1", STD, 0, ""), ("类二买", "L2", STD, 0, ""), ("类三买", "L3", STD, 0, ""),
    ("盘整背驰买", "P", STD, 0, ""), ("中枢震荡买", "Z", STD, 0, ""),
    ("线段三类", STD, STD, 1, ""), ("线段共振买", "R", STD, 1, ""), ("线段小转大买", "T", STD, 1, ""),
]

def load_bars(pair):
    market, code = pair
    path = CACHE / (code + ".json")
    if path.exists():
        bars = validate([Bar(**r) for r in json.loads(path.read_text(encoding="utf8"))])
    else:
        if "--offline" in sys.argv:
            raise FileNotFoundError(code)
        for attempt in range(2):
            try:
                raw, _ = online("yahoo", code, "1d")
                bars = validate([x for x in raw if "2018" <= x.t < "2026"])
                break
            except Exception as err:
                if attempt == 1:
                    print("Unavailable", code, str(err)[:120], flush=True)
                    return None
                time.sleep(1.5)
        time.sleep(.35)
    if not ("2018-01" <= bars[0].t < "2018-02" and "2025-12" <= bars[-1].t < "2026") or min(b.l for b in bars)<=0:
        print("Incomplete", code, bars[0].t, bars[-1].t, flush=True)
        return None
    if not path.exists():
        path.write_text(json.dumps([asdict(b) for b in bars],separators=(",", ":")),encoding="utf8")
    return market, code, bars, hashlib.sha256(path.read_bytes()).hexdigest()

def layer_analysis(bars):
    data = analyze(bars, mode="strict", power="macd", threshold=1., enhanced=True)
    pts = data["layers"][0]
    lower = {p["i"]: p["p"] < pts[j-2]["p"] for j,p in enumerate(pts) if j>=2 and p["d"]<0}
    for s in data["signals"]:
        if s["level"]==0 and s["side"]>0 and s["kind"]=="2":
            s["broken"] = lower[s["i"]]
            assert s["broken"] == ("越过一类点" in s["reason"])
    return data

def run_one(data, window, spec, cost=1):
    # Use only past bars for structure. Start each experiment flat, ignore decisions before the window.
    begin, end = WINDOWS[window]
    name, entry, exit_, level, variant = spec
    signals = []
    for s in data["signals"]:
        if s["level"]!=level or not (begin<=data["bars"][s["at"]]["t"]<end):
            continue
        if variant in ("hold","break") and "broken" in s and s["broken"] != (variant=="break"):
            continue
        signals.append(dict(s, **{"pass": s["pass"] if variant=="enhanced" else True}))
    bars = data["bars"]
    start = next(i for i,b in enumerate(bars) if b["t"]>=begin)
    sub = [b for b in bars[start:] if b["t"]<end]
    # Only the at index is consumed by backtest. i can refer to an earlier warm-up bar.
    d = {"bars":sub, "signals":[dict(s, at=s["at"]-start) for s in signals]}
    r=backtest(d, {"entry":[entry] if entry.startswith("L") else list(entry),
        "exit":list(exit_), "level":level, "fee":3*cost, "slip":2*cost, "size":100, "stop":0})
    # Sensitivity only. The system's own equity and closed-trade stats are unchanged.
    pos = r["position"]
    if pos:
        fee,slip = 3*cost/10000,2*cost/10000
        r["last_return"] = sub[-1]["c"]*(1-slip)*(1-fee)/(pos["entry"]*(1+fee))-1
        r["last_date"] = sub[-1]["t"]
    return r

def forward_windows(data):
    """Event study. Use each eligible open separately, allowing overlapping event windows."""
    bars = data["bars"]
    sells={s["at"] for s in data["signals"] if s["level"]==0 and s["side"]<0 and s["kind"] in STD}
    buys=[s for s in data["signals"] if s["level"]==0 and s["side"]>0
          and s["kind"] in STD and s["at"] not in sells]
    for horizon in (20,60):
        def ret(i):
            return bars[i+horizon]["o"]*(1-.0002)*(1-.0003)/(bars[i]["o"]*(1+.0002)*(1+.0003))-1
        base = [ret(i) for i in range(1,len(bars)-horizon)]
        normal = sum(t>0 for t in base)/len(base)
        for s in buys:
            i = s["at"]+1
            if i+horizon < len(bars):
                yield [s["label"],horizon,bars[i]["t"],bars[i+horizon]["t"],ret(i),normal]

def summarize(reports):
    trades = [t for r in reports for t in r["trades"]]
    returns = [t["ret"] for t in trades]
    n = len(returns)
    s = stats(returns)
    extra=[r["last_return"] for r in reports if r["position"]]
    return dict(**s, wins=sum(r>0 for r in returns), symbols=len(reports),
        end_win=stats(returns+extra)["win"], end_wins=sum(v>0 for v in returns+extra),
        active=sum(r["count"]>0 for r in reports), open=sum(bool(r["position"]) for r in reports),
        med=median(returns) if n else None, hold=median(t["hold"] for t in trades) if n else None,
        dd=median(r["dd"] for r in reports), worst=min(r["dd"] for r in reports),
        ret=median(r["total"] for r in reports), bench=median(r["benchmark"] for r in reports),
        beat=sum(r["total"]>r["benchmark"] for r in reports),
        symbol_win=mean(r["win"] for r in reports if r["count"]) if n else None)

def write_csv(name, rows):
    with (OUT/name).open("w",encoding="utf-8-sig",newline="") as out:
        csv.writer(out).writerows(rows)

def main():
    CACHE.mkdir(exist_ok=True,parents=True)
    OUT.mkdir(exist_ok=True,parents=True)
    pairs = [(m,c) for m, codes in PANEL.items() for c in codes.split() if c not in EXCLUDED]
    with ThreadPoolExecutor(3) as pool:
        datasets = [v for v in pool.map(load_bars,pairs) if v]
    print("History",len(datasets),"/",len(pairs),flush=True)
    if len(datasets)!=len(pairs):
        raise RuntimeError("Incomplete panel. No new results generated.")
    if "--fetch" in sys.argv:
        return
    manifest=[["市场","代码","起始","截止","日线根数","本地样本 SHA256"]]
    closed=[["市场","代码","独立策略","入场信号","极值日","确认日","确认滞后根数","开仓日","成交价含滑点","出场信号","确认日","平仓日","成交价含滑点","持有根数","净收益率","是否破一买低点"]]
    opened=[["市场","代码","独立策略","入场信号","确认日","开仓日","样本末日","以末收盘模拟卖出的净收益率"]]
    forward=[["市场","代码","买点","持有根数","进场日","离场日","净收益率","同品种全期可用起点的盈利比例"]]
    group=defaultdict(list)
    for market,code,bars,digest in datasets:
        manifest.append([market,code,bars[0].t,bars[-1].t,len(bars),digest])
        data = layer_analysis(bars)
        earlier = layer_analysis([b for b in bars if b.t < "2022"])
        assert earlier["signals"]==[s for s in data["signals"] if bars[s["at"]].t<"2022"]
        forward.extend([market,code]+r for r in forward_windows(data))
        events = {(s["level"],s["kind"],bars[s["at"]].t):s for s in data["signals"] if s["side"]>0}
        for window,cost in [("全期",1),("前半",1),("后半",1),("全期",2)]:
            for spec in SPECS:
                name=spec[0]
                result=run_one(data,window,spec,cost)
                result.pop("curve")
                for m in ("合计",market):
                    group[window,cost,m,name].append(result)
                if (window,cost)!=("全期",1):
                    continue
                if result["position"]:
                    pos=result["position"]
                    opened.append([market,code,name,pos["signal"],pos["confirmed"],pos["start"],
                                   result["last_date"],result["last_return"]])
                for t in result["trades"]:
                    sig=events[t["level"], t["kind"],t["confirmed"]]
                    assert t["i"] == sig["at"]+1 and sig["at"]>=sig["i"]
                    closed.append([market,code,name,t["signal"],bars[sig["i"]].t,t["confirmed"],sig["at"]-sig["i"],
                        t["start"],t["entry"],t["trigger"],t["sellAt"],t["end"],t["exit"],t["hold"],t["ret"],
                        ("是" if sig["broken"] else "否") if "broken" in sig else ""])
    rows=[dict(window=w,cost=c,market=m,name=k,**summarize(rr)) for (w,c,m,k),rr in group.items()]
    write_csv("样本清单.csv",manifest)
    write_csv("未纳入样本.csv",[["市场","代码","首次异常日期","原因"]]+[
        [m,c,EXCLUDED[c],"未通过行情价格或成交量校验，整只排除"]
        for m,codes in PANEL.items() for c in codes.split() if c in EXCLUDED])
    write_csv("平仓明细.csv",closed)
    write_csv("期末持仓.csv",opened)
    write_csv("固定持有观察.csv",forward)
    names={"window":"时间分组","cost":"成本倍数","market":"市场","name":"方案","count":"平仓笔数","wins":"盈利笔数",
           "win":"平仓胜率","avg":"单笔平均净收益率","ratio":"盈亏比","med":"单笔净收益率中位数","hold":"持有根数中位数",
           "symbols":"品种数","active":"有平仓的品种数","open":"期末持仓数","end_win":"期末模拟清仓后胜率","end_wins":"含期末盈利笔数",
           "dd":"各品种最大回撤中位数","worst":"最深品种回撤","ret":"各品种累计收益率中位数","bench":"各品种基准收益率中位数",
           "beat":"超过对应买入持有的品种数","symbol_win":"有平仓的品种胜率均值"}
    assert set(names)==set(rows[0])
    write_csv("方案对照.csv",[list(names.values())]+[[s[k] for k in names] for s in rows])
    (OUT/"统计结果.json").write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding="utf8")
    print(len(closed)-1,"trade records",len(rows),"groups")
    for s in rows:
        if s["market"]=="合计" and s["window"]=="全期" and s["cost"]==1:
            print(s["name"],s["wins"],s["count"],*[round(s[k]*100,2) if s[k]!=None else "-" for k in ("win","avg","med","ret","dd")],s["open"],s["hold"])

if __name__ == "__main__":
    main()
