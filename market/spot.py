"""Public Binance spot instruments and 24-hour summaries. No account access."""
import json
import math
import os
from threading import Lock
import time
import uuid
import feeds
from market.binance import BASE, SYMBOLS, stamp

EXCHANGE="exchangeInfo?permissions=SPOT&symbolStatus=TRADING&showPermissionSets=false"
TICKERS="ticker/24hr?type=MINI&symbolStatus=TRADING"
_lock=Lock()
_quotes_lock=Lock()
_catalog=None
_quotes=None


def allowed(code):
    return isinstance(code,str) and 4<len(code)<=64 and code.endswith("USDT") and code.isalnum()


def parse_catalog(payload):
    symbols={s["symbol"] for s in payload["symbols"] if
             s.get("status")=="TRADING" and s.get("quoteAsset")=="USDT"
             and s.get("isSpotTradingAllowed") is True and allowed(s.get("symbol"))
             and s.get("baseAsset")==s["symbol"][:-4]}
    if not symbols:
        raise ValueError("币安未返回可交易的 USDT 现货")
    return sorted(symbols,key=lambda s:(s not in SYMBOLS,s))


def instrument(code,base="60m"):
    return dict(id="web-"+code,name=code[:-4]+" / USDT",code=code,provider="binance",
                source="币安现货",market="数字货币",base=base,preset=True,hours={"kind":"auto"})


def cached():
    path=feeds.LOCAL/"spot-list.json"
    try:
        data=json.loads(path.read_text(encoding="utf8"))
        if data["symbols"] and all(allowed(s) for s in data["symbols"]) and 0<data["at"]<=time.time():
            return data
    except (ValueError,KeyError,TypeError,OSError):
        pass
    return None


def directory(force=False):
    global _catalog
    with _lock:
        now=time.time()
        if _catalog is None:
            _catalog=cached()
        if not _catalog or force or (now-_catalog["at"]>300 and now>=_catalog.get("retry",0)):
            try:
                names=parse_catalog(feeds.request_json(BASE+EXCHANGE))
            except (OSError,ValueError,KeyError,TypeError):
                if not _catalog:
                    raise ValueError("币安现货目录暂时无法读取，请刷新行情列表") from None
                _catalog=dict(_catalog,stale=True,retry=now+30)
                return _catalog
            _catalog=dict(symbols=names,at=now,stale=False)
            try:
                feeds.LOCAL.mkdir(parents=True,exist_ok=True)
                tmp=feeds.LOCAL/(uuid.uuid4().hex+".tmp")
                tmp.write_text(json.dumps(_catalog,ensure_ascii=False),encoding="utf8")
                os.replace(tmp,feeds.LOCAL/"spot-list.json")
            except OSError:
                pass
        return _catalog


def check(code):
    if not allowed(code) or code not in directory()["symbols"]:
        raise ValueError("请选择币安正在交易的 USDT 现货交易对")


def listing(force=False):
    data=directory(force)
    return dict(items=[instrument(code) for code in data["symbols"]],
                asOf=stamp(data["at"]*1000),stale=data["stale"])


def quotes():
    global _quotes
    with _quotes_lock:
        now=time.monotonic()
        if _quotes and now-_quotes[0]<8:
            return _quotes[1]
        codes=set(directory()["symbols"])
        result={}
        for row in feeds.request_json(BASE+TICKERS):
            if row.get("symbol") not in codes:
                continue
            try:
                close,prior=float(row["lastPrice"]),float(row["openPrice"])
                if not (close>0 and prior>=0 and math.isfinite(close) and math.isfinite(prior)):
                    continue
                result["web-"+row["symbol"]]=dict(close=close,prior=prior,t=stamp(int(row["closeTime"])))
            except (TypeError,KeyError,ValueError,OverflowError):
                continue
        if not result:
            raise ValueError("币安暂未返回有效报价")
        _quotes=(now,result)
        return result
