"""Locally configured, read-only OHLCV endpoints. Never send configuration to the UI."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlencode, quote
from urllib.request import Request, build_opener, HTTPRedirectHandler

import feeds
from engine import Bar

CONFIG=Path(__file__).with_name("行情接口配置.json")
KEYS=("time","open","high","low","close","volume")
ALIASES=(("time","timestamp","date","datetime","dt","t","ts","open_time","opentime","日期","时间"),
         ("open","o","开盘","开盘价"),("high","h","最高","最高价"),("low","l","最低","最低价"),
         ("close","c","收盘","收盘价"),("volume","vol","v","成交量"))

def configuration():
    if not CONFIG.exists():
        return {}
    try:
        config=json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except (OSError,ValueError) as exc:
        raise ValueError("行情接口配置.json 读取失败，请检查 UTF-8、双引号和逗号") from exc
    if not isinstance(config,dict):
        raise ValueError("行情接口配置.json 最外层须为市场名称和配置的对象")
    return config


def ashare_source():
    cfg=configuration().get("A股") or {}
    if isinstance(cfg,str):
        return "custom"
    if not isinstance(cfg,dict):
        raise ValueError("请检查 A 股行情配置")
    source=cfg.get("source","auto")
    active=cfg.get("enabled",True) and str(cfg.get("url","")).strip()
    if source=="auto":
        return "custom" if active else "auto"
    if source not in ("custom","tencent","hithink","hybrid"):
        raise ValueError("A股 source 可选 auto、hybrid、hithink、tencent 或 custom")
    if source=="custom" and not active:
        raise ValueError("已选择 A 股自定义源，请填写 url 并启用")
    return source


def settings():
    config=configuration()
    active={}
    for market,value in config.items():
        if market.startswith("_") or market=="数字货币" or not value:
            continue
        if isinstance(value,str):
            value={"url":value}
        if not isinstance(value,dict):
            raise ValueError("市场配置请填写网址或 JSON 对象")
        if market=="A股" and value.get("source","auto") not in ("auto","custom"):
            continue
        if value.get("enabled",True) and str(value.get("url","")).strip():
            active[market]=value
    return active


def resolve(cfg,target):
    mapping=cfg.get("intervals") or {}
    if not isinstance(mapping,dict):
        raise ValueError("配置中的 intervals 应为周期对照表")
    if not mapping or target in mapping:
        return target
    n=feeds.PERIODS[target]
    smaller=[k for k,m in feeds.PERIODS.items() if k in mapping and m<n
             and (n>10080 or n%m==0) and k!="1w"]
    if not smaller:
        raise ValueError("已配置的接口缺少所需粒度，请检查 intervals 周期表")
    return smaller[-1]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,*args,**kw):
        fp.close()
        raise ValueError("行情接口发生重定向，请填写最终地址")


def _endpoint(cfg,code,period,market):
    url=cfg["url"].strip()
    parts=urlsplit(url)
    if parts.scheme not in ("https","http") or not parts.hostname or "{" in parts.netloc or "}" in parts.netloc or parts.username:
        raise ValueError("请在 url 中填写完整固定的接口域名，变量只能放在路径或参数中")
    method=cfg.get("method","GET").upper()
    if method not in ("GET","POST"):
        raise ValueError("行情查询支持 GET 和 POST")
    params=cfg.get("params") or {}
    headers=cfg.get("headers") or {}
    if not isinstance(params,dict) or not isinstance(headers,dict):
        raise ValueError("params 和 headers 必须为 JSON 对象")
    secret=str(cfg.get("api_key",""))
    if parts.scheme=="http" and parts.hostname not in ("127.0.0.1","localhost","::1"):
        raise ValueError("远程行情接口请使用 HTTPS，HTTP 仅允许本机服务")
    limit=int(cfg.get("limit",1000))
    if not 2<=limit<=feeds.MAX_BARS:
        raise ValueError("行情接口 limit 请设在 2 至 60000 之间")
    ticker=re.sub(r"^(SH|SZ|BJ)(?=\d{6}$)|(?<=^\d{6})\.(SH|SZ|BJ)$","",code,flags=re.I) if market=="A股" else code
    now=int(datetime.now(timezone.utc).timestamp())
    values=dict(symbol=code,code=ticker,symbol_lower=code.lower(),symbol_upper=code.upper(),
                market=market,period=period,interval=(cfg.get("intervals") or {}).get(period,period),
                limit=limit,api_key=secret,end=now,end_ms=now*1000,
                start=now-limit*60*feeds.PERIODS[period])
    values["start_ms"]=values["start"]*1000
    values["cn_symbol"]=cn_symbol(code)
    def substitute(v,encode=False):
        if isinstance(v,dict):
            return {k:substitute(x) for k,x in v.items()}
        if isinstance(v,list):
            return [substitute(x) for x in v]
        if not isinstance(v,str):
            return v
        if not encode and v.startswith("{") and v.endswith("}") and v[1:-1] in values:
            return values[v[1:-1]]
        def repl(m):
            if m[1] not in values:
                raise ValueError("行情接口有未识别的占位符，请核对配置说明")
            raw=str(values[m[1]])
            return quote(raw,safe="") if encode else raw
        return re.sub(r"\{([a-zA-Z_]+)\}",repl,v)
    h={"User-Agent":"ChanDesk/2.0","Accept":"application/json, text/csv"}
    if secret and "{api_key}" not in (url+str(params)+str(headers)):
        h["X-API-Key"]=secret
    h.update({str(k):str(v) for k,v in substitute(headers).items()})
    url=substitute(url,True)
    data=None
    if method=="GET" and params:
        url+=("&" if "?" in url else "?")+urlencode(substitute(params),doseq=True)
    elif method=="POST":
        data=json.dumps(substitute(params),ensure_ascii=False).encode()
        h.setdefault("Content-Type","application/json")
    return Request(url,data=data,headers=h,method=method)


def pick(obj,path):
    if path=="" or path is None:
        return obj
    for k in str(path).split("."):
        obj=obj[int(k)] if isinstance(obj,(list,tuple)) else obj[k]
    return obj


def rows_from(obj):
    if isinstance(obj,list):
        return obj
    if isinstance(obj,dict):
        for k in ("data","rows","result","list","bars","klines","candles","items","results"):
            if k in obj and isinstance(obj[k],(list,dict)):
                rows=rows_from(obj[k])
                if rows:
                    return rows
    return []


def cn_symbol(code):
    return re.sub(r"^(\d{6})\.(SH|SZ|BJ)$",r"\2\1",code,flags=re.I).lower()


def convert(cfg,raw,period,code):
    if cfg.get("format","json").lower()=="csv":
        bars=feeds.read_csv(raw)
    else:
        root=json.loads(raw.decode("utf-8-sig"))
        path=cfg.get("rows_path","").replace("{symbol}",code).replace("{symbol_lower}",code.lower()).replace("{cn_symbol}",cn_symbol(code))
        rows=pick(root,path) if path else rows_from(root)
        if not isinstance(rows,list) or not rows:
            raise ValueError("未找到 K 线数组，请检查行情权限、品种代码与 rows_path")
        if len(rows)>feeds.MAX_BARS:
            raise ValueError("单次请求请控制在 60000 根以内")
        fields=cfg.get("fields") or {}
        if not isinstance(fields,dict):
            raise ValueError("fields 须为字段名或数组列号对照表")
        bars=[]
        for n,row in enumerate(rows,1):
            try:
                if isinstance(row,str):
                    row=row.split(",")
                lower={k.lower():v for k,v in row.items()} if isinstance(row,dict) else None
                def field(index):
                    key=KEYS[index]
                    if key in fields and fields[key] is not None:
                        return pick(row,fields[key])
                    if lower is not None:
                        return next((lower[k] for k in ALIASES[index] if k in lower),None)
                    return row[index] if index<len(row) else None
                stamp=feeds.parse_time(str(field(0)))
                vals=[float(field(i)) for i in range(1,5)]
                volume=field(5)
                bars.append(Bar(stamp,*vals,0. if volume in ("",None) else float(volume)))
            except (KeyError,IndexError,TypeError,ValueError,OverflowError,OSError) as exc:
                raise ValueError(f"接口第 {n} 根 K 线解析失败，请核对 fields、时间和价格格式") from exc
    intraday=feeds.PERIODS[period]<1440
    stamp_type=cfg.get("timestamp","start")
    if stamp_type not in ("start","end"):
        raise ValueError("timestamp 请使用 start 或 end")
    offset=int(cfg.get("offset_minutes",0))
    if abs(offset)>1440:
        raise ValueError("offset_minutes 超出范围")
    if intraday and any(len(b.t)<=10 for b in bars):
        raise ValueError("接口只返回了日期，请配置带时分的分钟线")
    if intraday:
        shift=timedelta(minutes=offset-(feeds.PERIODS[period] if stamp_type=="end" else 0))
        bars=[Bar((datetime.fromisoformat(b.t)+shift).isoformat(" "),b.o,b.h,b.l,b.c,b.v) for b in bars]
    bars.sort(key=lambda b:b.t)
    if cfg.get("drop_last",True):
        bars=bars[:-1]
    return feeds.validate(bars)


def load_bars(cfg,code,period,market):
    try:
        req=_endpoint(cfg,code,period,market)
        if feeds.tencent.matches(req.full_url):
            raw=feeds.tencent.download(req,16_000_000)
        else:
            with build_opener(NoRedirect).open(req,timeout=12) as response:
                raw=response.read(16_000_001)
        if len(raw)>16_000_000:
            raise ValueError("行情接口返回数据过多，请降低 limit")
        bars=convert(cfg,raw,period,code)
        return bars,"配置接口 · "+market+(" · 剔除末根" if cfg.get("drop_last",True) else " · 按源站收盘数据")
    except HTTPError as exc:
        exc.close()
        raise ValueError(f"配置接口请求失败 HTTP {exc.code}，请检查授权、网址及参数") from None
    except (URLError,OSError,TimeoutError):
        raise ValueError("配置接口连接失败，请检查地址、证书和网络") from None
    except (json.JSONDecodeError,UnicodeError):
        raise ValueError("接口返回格式与配置不匹配，请检查 format 和接口权限") from None
    except ValueError as exc:
        if str(exc).startswith(("请","未","配","接","行","第","需","时","单","远","fields","params","offset","timestamp")):
            raise
        raise ValueError("配置内容无效，请检查字段类型与 URL") from None
    except (KeyError,AttributeError,IndexError,TypeError,OverflowError):
        raise ValueError("配置字段或返回路径无效，请检查 rows_path、fields 及参数类型") from None

