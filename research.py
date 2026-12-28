"""Long-only, unlevered research simulator. Signals observed at close, fills next open."""
from collections import defaultdict
from datetime import datetime
from math import sqrt
from statistics import mean, stdev
from engine import LABELS

def stats(values):
    wins=[x for x in values if x>0]
    losses=[x for x in values if x<0]
    return dict(count=len(values),win=len(wins)/len(values) if values else None,
                ratio=mean(wins)/-mean(losses) if wins and losses else None,
                avg=mean(values) if values else None)


def backtest(data, opts):
    bars=data["bars"]
    if any(min(b["l"],b["o"])<=0 for b in bars):
        raise ValueError("收益率模型只支持正价格，请单独处理负价格合约")
    entry=set(opts.get("entry",["1","2","3"]))
    exit_=set(opts.get("exit",["1","2","3"]))
    if not entry or not exit_ or not entry.union(exit_)<=set(LABELS):
        raise ValueError("请至少选择一种买入和卖出规则")
    fee=float(opts.get("fee",3))/10000
    slip=float(opts.get("slip",2))/10000
    stop=float(opts.get("stop",0))/100
    size=float(opts.get("size",100))/100
    level=int(opts.get("level",0))
    if not (0<=fee<=.05 and 0<=slip<=.05 and 0<=stop<1 and 0<size<=1 and -1<=level<=3):
        raise ValueError("费率或仓位参数无效")
    signals=defaultdict(list)
    for s in data["signals"]:
        if s["pass"] and (level==-1 or s["level"]==level):
            signals[s["at"]].append(s)
    cash=1.
    shares=0.
    peak=1.
    drawdown=0.
    position=None
    pending=None
    trades=[]
    curve=[]
    days={}
    for i,b in enumerate(bars):
        if pending:
            price=b["o"]
            if position is None:
                cost=cash*size
                shares=cost/(price*(1+slip)*(1+fee))
                cash-=cost
                position=dict(i=i,start=b["t"],startDay=b.get("tradingDay",b["t"][:10]),
                              entry=price*(1+slip),signal=pending["label"],
                              kind=pending["kind"],confirmed=pending.get("confirmed",bars[i-1]["t"]),cost=cost,level=pending["level"])
            else:
                realized=price*(1-slip)*(1-fee)*shares
                cash+=realized
                trades.append(dict(position,end=b["t"],endDay=b.get("tradingDay",b["t"][:10]),exit=price*(1-slip),
                                   trigger=pending["label"],sellAt=pending.get("confirmed",bars[i-1]["t"]),
                                   ret=realized/position["cost"]-1,hold=i-position["i"]))
                shares=0.
                position=None
            pending=None
        equity=cash+shares*b["c"]
        peak=max(peak,equity)
        dd=equity/peak-1
        drawdown=min(drawdown,dd)
        curve.append([equity,b["c"]/bars[0]["c"],dd])
        days[b.get("tradingDay",b["t"][:10])]=equity
        buys=[s for s in signals[i] if s["side"]>0 and s["kind"] in entry]
        sells=[s for s in signals[i] if s["side"]<0 and s["kind"] in exit_]
        if position:
            if stop and b["c"]<=position["entry"]*(1-stop):
                pending={"label":"收盘止损"}
            elif sells:
                pending=sells[0]
        elif buys and not sells:
            pending=buys[0]
    elapsed=(datetime.fromisoformat(bars[-1]["t"])-datetime.fromisoformat(bars[0]["t"])).total_seconds()/86400
    annual=equity**(365.25/elapsed)-1 if elapsed>=90 else None
    values=list(days.values())
    returns=[b/a-1 for a,b in zip(values,values[1:])]
    sharpe=None
    if len(returns)>=30 and stdev(returns)>0:
        sharpe=mean(returns)/stdev(returns)*sqrt(365.25*len(returns)/max(elapsed,1))
    worst=run=0
    for t in trades:
        run=run+1 if t["ret"]<0 else 0
        worst=max(run,worst)
    groups={k:stats([t["ret"] for t in trades if t["kind"]==k]) for k in sorted(entry)}
    return dict(**stats([t["ret"] for t in trades]),total=equity-1,annual=annual,
                worst=worst,hold=mean([t["hold"] for t in trades]) if trades else None,
                sharpe=sharpe,dd=drawdown,benchmark=curve[-1][1]-1,trades=trades,
                groups=groups,curve=curve,position=position,tradingDays=len(days))

