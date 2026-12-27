"""Public Bitget market data. Final candles and in-progress candles are separate."""
from datetime import datetime,timedelta
from functools import lru_cache
from urllib.parse import urlencode
from urllib.error import HTTPError
from dataclasses import asdict
import math
import re
import feeds

KINDS={"bitget-spot":"SPOT","bitget-usdt":"USDT-FUTURES"}
INTERVAL={"1m":"1m","3m":"3m","5m":"5m","15m":"15m","30m":"30m","60m":"1H","4h":"4H","1d":"1D"}
BASE="https://api.bitget.com/api/"
DAY=86400000

def symbol(raw):
    value=str(raw).strip().upper().replace("/","").replace("-","")
    if not re.fullmatch("[A-Z0-9]{3,28}",value):
        raise ValueError("请输入 Bitget 交易对，例如 BTCUSDT")
    return value

def request(path,**params):
    try:
        data=feeds.request_json(BASE+path+"?"+urlencode(params))
    except HTTPError as e:
        if e.code==429:
            raise ValueError("Bitget 请求过快，请稍后重试") from None
        if e.code==400:
            raise ValueError("Bitget 未识别该交易对或周期，请核对现货与合约代码") from None
        raise
    if data.get("code")!="00000" or not isinstance(data.get("data"),list):
        raise ValueError("Bitget 未返回可用行情，请确认交易对和市场类型")
    rows={}
    for raw in data["data"]:
        t=int(raw[0])
        o,h,l,c,v=map(float,raw[1:6])
        if not all(math.isfinite(x) and abs(x)<1e28 for x in (o,h,l,c,v)) or not (0<l<=min(o,c)<=max(o,c)<=h and v>=0):
            raise ValueError("Bitget 行情字段异常")
        rows[t]=(o,h,l,c,v)
    return int(data["requestTime"]),rows

def dt(ms):
    return datetime.fromtimestamp(ms/1000,feeds.BEIJING)

def start(ms,period):
    d=dt(ms).replace(hour=0,minute=0,second=0,microsecond=0)
    if period=="1w":
        d-=timedelta(days=d.weekday())
    elif period=="1mo":
        d=d.replace(day=1)
    elif period=="3mo":
        d=d.replace(day=1,month=1+(d.month-1)//3*3)
    elif period=="1y":
        d=d.replace(day=1,month=1)
    else:
        size=feeds.PERIODS[period]*60000
        return ms-(ms+28800000)%size
    return int(d.timestamp()*1000)

def current(category,code,base,limit=1000):
    now,rows=request("v3/market/candles",category=category,symbol=code,interval=INTERVAL[base],limit=limit)
    edge=start(now,base)
    live=rows.pop(edge,None)
    if not live or any(t>=edge or start(t,base)!=t for t in rows):
        raise ValueError("Bitget 最新 K 线尚未更新或时间未对齐，请刷新")
    return now,rows,edge,live

def quote(item,period):
    base=wire(period)
    now,_,edge,values=current(KINDS[item["provider"]],symbol(item["code"]),base,3)
    return dict(ts=now,start=edge,values=values)

def wire(period):
    if period not in feeds.PERIODS:
        raise ValueError("未知 Bitget 周期")
    return "1d" if feeds.PERIODS[period]>=1440 else "60m" if period=="2h" else period

@lru_cache(maxsize=80)
def older(category,code,base,until):
    if base in ("1w","1mo"):
        if category=="SPOT":
            _,rows=request("v2/spot/market/candles",symbol=code,granularity="1week" if base=="1w" else "1M",limit=1000)
        else:
            _,rows=request("v2/mix/market/history-candles",symbol=code,productType=category,
                           granularity="1W" if base=="1w" else "1M",endTime=until,limit=200)
    else:
        minute=base=="1m"
        _,rows=request("v3/market/candles" if minute else "v3/market/history-candles",
                       symbol=code,category=category,interval=INTERVAL[base],limit=1000 if minute else 100,endTime=until)
    return {t:r for t,r in rows.items() if t<until}

def combine(rows):
    return (rows[0][0],max(r[1] for r in rows),min(r[2] for r in rows),rows[-1][3],sum(r[4] for r in rows))

def load(item,period,preview):
    cat=KINDS[item["provider"]]
    code=symbol(item["code"])
    base=wire(period)
    now,rows,edge,current_values=current(cat,code,base)
    opening=start(edge,period)
    prefix=[]
    closed={}
    if period in ("1w","1mo","3mo","1y"):
        unit="1w" if period=="1w" else "1mo"
        boundary=start(edge,unit)
        history=older(cat,code,unit,boundary)
        groups={}
        for t in sorted(history):
            if start(t,unit)!=t:
                raise ValueError("Bitget 长周期时间不一致")
            groups.setdefault(start(t,period),[]).append((t,history[t]))
        for t,parts in groups.items():
            if t==opening:
                prefix.extend(v for _,v in parts)
            elif len(parts)=={"1w":1,"1mo":1,"3mo":3,"1y":12}[period]:
                closed[t]=combine([v for _,v in parts])
        prefix.extend(rows[t] for t in sorted(rows) if boundary<=t<edge)
        if len(prefix)!=(edge-boundary)//DAY+(dt(edge).month-dt(opening).month if unit=="1mo" else 0):
            raise ValueError("Bitget 当期历史不完整，无法合成当前周期")
    elif period=="2h":
        for t in sorted(rows):
            if t==opening:
                prefix.append(rows[t])
            elif t==start(t,period) and t+3600000 in rows:
                closed[t]=combine([rows[t],rows[t+3600000]])
        if len(prefix)!=(edge-opening)//3600000:
            raise ValueError("Bitget 两小时线缺少上一小时行情")
    else:
        closed=rows
        if period in ("1m","1d") and len(rows)>=80:
            # Extra minutes give the intraday view a complete trading day.
            for _ in range(1 if period=="1m" else 2):
                earlier=older(cat,code,period,min(closed))
                if not earlier:
                    break
                closed.update(earlier)
    fmt="%Y-%m-%d" if feeds.PERIODS[period]>=1440 else "%Y-%m-%d %H:%M:%S"
    def bar(t,v):
        return feeds.Bar(dt(t).strftime(fmt),*v)
    data=[bar(t,closed[t]) for t in sorted(closed)]
    if len(data)<2:
        raise ValueError("Bitget 该交易对已完成的 K 线不足两根，请缩短周期")
    if preview is not None:
        preview.update(instType=cat.lower(),symbol=code,interval=INTERVAL[base],start=edge,ts=now,
                       end=edge+feeds.PERIODS[base]*60000,prefix=combine(prefix) if prefix else None,
                       bar=asdict(bar(opening,combine(prefix+[current_values]))))
    return feeds.validate(data),feeds.SOURCES[item["provider"]]+" · UTC+8 · 信号仅用已收盘线"
