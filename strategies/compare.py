"""Event-driven long-only experiments. No orders or account access."""
from collections import defaultdict
from statistics import mean

NAMES = {
    "S01":"标准一买 · MACD 对照",
    "S02":"动力衰竭预警",
    "S03":"严格二买",
    "S04":"离开回试三买",
    "S05":"上级向上 + 动力一买",
    "S06":"上级向上 + 严格二买",
    "S07":"上级向上 + 三买",
    "S08":"两级背驰同向",
    "C01":"动力一买 · 已确认",
}
EXITS = {"all":"任一严格卖点","1":"一卖","2":"二卖","3":"三卖","reverse":"顶部动力预警"}


def simulate(bars,buys,sells,fee=3,slip=2):
    """Close decisions fill on next open. Fees and slippage in bp per side."""
    if not (0<=fee<=500 and 0<=slip<=500):
        raise ValueError("单边费用和滑点需在 0 至 500 个基点之间")
    fee,slip=fee/10000,slip/10000
    equity=1.
    held=None
    trades=[]
    for at in sorted(buys.keys() | sells.keys()):
        if at+1>=len(bars):
            continue
        b=bars[at+1]
        if at in sells:
            if held:
                exit_price=b['o']*(1-slip)
                factor=exit_price*(1-fee)/(held["entry"]*(1+fee))
                equity*=factor
                trades.append(dict(held,end=b['t'],exit=exit_price,ret=factor-1,
                                   sellAt=at,trigger=sells[at]['label']))
                held=None
        elif not held:
            s=buys[at]
            held=dict(at=at,i=s['i'],entry=b['o']*(1+slip),start=b['t'],signal=s['label'])
    if held:
        equity*=bars[-1]['c']/(held['entry']*(1+fee))
    returns=[t["ret"] for t in trades]
    count=len(returns)
    return dict(count=count,win=sum(r>0 for r in returns)/count if count else None,
                total=equity-1 if count or held else None,avg=mean(returns) if count else None,
                position=held,trades=trades,raw=len(buys))


def experiments(data,fee=3,slip=2,exit_rule='all'):
    if exit_rule not in EXITS:
        raise ValueError("未知卖出条件")
    baskets=defaultdict(dict)
    sells={}
    for s in data["signals"]:
        if s["level"]:
            continue
        at,k=s["at"],s["kind"]
        if s["side"]<0:
            if (exit_rule=="all" and k in ("1","2","3")) or k==exit_rule:
                sells[at]=s
            continue
        if k in ("1","2","3"):
            baskets[{"1":"C01","2":"S03","3":"S04"}[k]][at]=s
            if s["parent"]>0:
                baskets[{"1":"S05","2":"S06","3":"S07"}[k]][at]=s
        if k in ("1","P") and s['joint']:
            baskets["S08"][at]=s
    for s in data["reference"]:
        if s['side']>0:
            baskets["S01"][s['at']]=s
    for w in data["warnings"]:
        # No reference to eventual confirmation, failure or cancellation.
        if w["side"]>0 and w["trend"]:
            baskets['S02'][w['at']]=w
        if w["side"]<0 and exit_rule=="reverse":
            sells[w['at']]=w
    return [dict(id=k,name=name,**simulate(data["bars"],baskets[k],sells,fee,slip))
            for k,name in NAMES.items()]


def warning_summary(data):
    w=data["warnings"]
    delays=[v["ended"]-v["at"] for v in w if v["status"]=="确认"]
    lost=sum(v['status']=="撤销" for v in w)
    return dict(total=len(w),confirmed=len(delays),cancelled=lost,
                lead=mean(delays) if delays else None,
                cancelledRate=lost/(lost+len(delays)) if lost+len(delays) else None)
