"""One strict buy and the first confirmed first-class sell one structural level down."""
from strategies.compare import simulate


def strategy(bars,signals,level,fee=3,slip=2):
    if type(level) is not int or level<1:
        raise ValueError("本级下方必须还有一级")
    buys={s["at"]:s for s in signals if s["level"]==level and s["side"]==1 and s["kind"]=="2"}
    sells={s["at"]:s for s in signals if s["level"]==level-1 and s["side"]==-1 and s["kind"]=="1"}
    result=simulate(bars,buys,sells,fee,slip)
    fills=result["trades"]+([result["position"]] if result["position"] else [])
    for trade in fills:
        trade.update(original=trade["at"],level=level)
        if "sellAt" in trade:
            trade["sellI"]=sells[trade["sellAt"]]["i"]
    return dict(result,level=level,lower=level-1,sellCount=len(sells),
                conflicts=len(buys.keys()&sells.keys()),opened=len(fills),
                waiting=int(len(bars)-1 in buys and len(bars)-1 not in sells and not result["position"]),
                exitWaiting=bool(result["position"] and len(bars)-1 in sells))


def strategies(data,fee,slip):
    return [strategy(data["bars"],data["signals"],n,fee,slip) for n in range(1,len(data["layers"]))]
