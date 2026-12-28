"""Service boundary for the 2.0 research view."""
from hashlib import sha256
from datetime import datetime
import json
import re
from market.binance import snapshot, check, TZ, WIRE
import feeds
from engine import Bar
from core.structure import analyze
from core.labels import tag_lab
from strategies.compare import experiments, warning_summary
from strategies.second import compare_exits
from strategies.entry import screen
from strategies.nested import study as nested_study
from strategies.adjacent import strategies as adjacent
from market.archive import read,stamp


def pair_example(code):
    """Prefix from the same month archives, with identical initialization as the full study."""
    check(code,"1m")
    bars,closed=[],[]
    previous=None
    for month in ("2019-01","2019-02"):
        for t,last,o,h,l,c,v in read(code,month,"1m"):
            if last!=t+59999 or previous is not None and previous+60000!=t:
                raise ValueError("图例行情不连续")
            previous=t
            bars.append(Bar(stamp(t),o,h,l,c,v))
            closed.append(stamp(last+1))
            if len(bars)==46000:
                return bars,dict(symbol=code,period="1m",wire="1m",offline=True,example=True,
                                 first=1546300800000,live=None,gap=None,closedAt=closed)
    raise ValueError("缺少买卖图例行情")


def frozen(code,period):
    check(code,period)
    folder=feeds.LOCAL/"crypto-samples"
    try:
        manifest=json.loads((folder/"index.json").read_text(encoding="utf8"))
        spec=manifest[code+"/"+period]
        digest=spec["sample"]
        if not re.fullmatch("[a-f0-9]{64}",digest):
            raise ValueError("实验样本编号无效")
        bars=[Bar(**b) for b in json.loads((folder/(digest+".json")).read_text(encoding="utf8"))]
        if sha256(repr(bars).encode()).hexdigest()!=digest:
            raise ValueError("固定样本已发生变化，请重新生成实验报告")
    except (KeyError,FileNotFoundError):
        raise ValueError("固定样本支持 15 分钟、1 小时、4 小时和日线，请先在本机生成实验报告") from None
    first=int(datetime.fromisoformat(bars[0].t).replace(tzinfo=TZ).timestamp()*1000)
    meta=dict(symbol=code,period=period,wire=WIRE[period],first=first,offline=True,frozen=True,
              live=None,gap=spec["gap"],closedAt=[b.t for b in bars[1:]]+[spec["until"]])
    return bars,meta


def run(body):
    code,period=body.get("symbol","BTCUSDT"),body.get("period","60m")
    check(code,period)
    if body.get("example"):
        period="1m"
        bars,meta=pair_example(code)
    elif body.get("frozen"):
        bars,meta=frozen(code,period)
    else:
        bars,meta=snapshot(code,period,int(body.get("n",5000)),int(body.get("first",0)),bool(body.get("offline")))
    checked=bool(body.get("checked",True))
    canonical=checked and bool(body.get("canonical",True))
    calibrated=canonical and body.get("calibrated",True) is True
    data=analyze(bars,require_center=checked,canonical=canonical,calibrated=calibrated)
    fee,slip,rule=float(body.get("fee",3)),float(body.get("slip",2)),body.get("exit","all")
    nested=None
    if meta.get("closedAt"):
        nested=nested_study(data,code,period,meta["closedAt"][-1],fee,slip,
                            online=body.get("subFetch") is True and not body.get("offline"))
    pairs=adjacent(data,fee,slip) if canonical else []
    if meta.get("closedAt"):
        tag_lab(data,meta)
    rev=sha256(repr((meta["symbol"],meta["period"],bars,fee,slip,rule,checked,canonical,calibrated,nested,pairs)).encode()).hexdigest()[:12]
    return dict(**data,meta=meta,revision=rev,warningStats=warning_summary(data),checked=checked,nested=nested,
                canonical=canonical,adjacent=pairs,
                second=compare_exits(data,fee,slip),entry=screen(data,fee,slip),
                strategies=experiments(data,fee,slip,rule),fee=fee,slip=slip,exit=rule)
