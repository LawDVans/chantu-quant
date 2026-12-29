"""Read-only market adapters. CSV timestamps represent bar starts, local exchange time."""
import csv
import json
import math
import random
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from engine import Bar
import trading_hours
from market import tencent

BASE=Path(__file__).resolve().parent
LOCAL=BASE/".local"

MAX_BARS=60000
PERIODS={"1m":1,"3m":3,"5m":5,"15m":15,"30m":30,"60m":60,"2h":120,"4h":240,
         "1d":1440,"1w":10080,"1mo":43200,"3mo":129600,"1y":525600}

PRESETS=(
    ("tencent","SH000001","上证指数","A股"),
    ("tencent","SZ399001","深证成指","A股"),
    ("tencent","SH600519","贵州茅台","A股"),
    ("tencent","SZ300750","宁德时代","A股"),
    ("tencent","SH688981","中芯国际","A股"),
    ("yahoo","AAPL","苹果","美股"),
    ("yahoo","MSFT","微软","美股"),
    ("yahoo","GC=F","黄金期货","期货"),
    ("yahoo","CL=F","原油期货","期货"),
)
SOURCES={"tencent":"腾讯证券","binance":"Binance","yahoo":"Yahoo",
         "ht-forward":"同花顺 · 在线前复权","ht-backward":"同花顺 · 在线后复权"}
BEIJING=timezone(timedelta(hours=8))

def available():
    saved={}
    if LOCAL.exists():
        for p in sorted(LOCAL.glob("*.meta")):
            try:
                item=json.loads(p.read_text(encoding="utf8"))
                if item.get("provider") not in ("file","custom",*SOURCES) or item.get("base") not in PERIODS:
                    continue
                saved[(item["provider"],item["code"],item["base"],item["id"])]=item
            except (ValueError,OSError,KeyError,TypeError,AttributeError):
                continue
    for provider,code,name,market in PRESETS:
        if any(k[:3]==(provider,code,"1d") for k in saved):
            continue
        yield dict(id="web-"+code,name=name,market=market,code=code,provider=provider,
                   source=SOURCES[provider],base="1d",preset=True)
    yield from saved.values()
    yield dict(id="demo",name="模拟行情",market="示例",code="DEMO",source="离线生成",base="1m")


def validate(bars):
    if not 2<=len(bars)<=MAX_BARS:
        raise ValueError(f"需提供 2 至 {MAX_BARS} 根有效 K 线")
    for i,b in enumerate(bars):
        if (not all(math.isfinite(x) and abs(x)<1e28 for x in (b.h,b.l,b.c,b.o,b.v))
            or b.l>min(b.c,b.o) or b.h<max(b.o,b.c) or b.v<0):
            raise ValueError(f"第 {i+1} 条价格或成交量异常 · {b.t}")
        if i and bars[i-1].t>=b.t:
            raise ValueError("时间重复或非升序 · "+b.t)
    return bars


def parse_time(value):
    t=re.sub(r"^(\d{4})[./](\d{1,2})[./](\d{1,2})",r"\1-\2-\3",value.strip())
    if t.isdigit() and len(t) in (10,13):
        return datetime.fromtimestamp(int(t)/ (1000 if len(t)==13 else 1),timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    if t.isdigit() and len(t) in (8,12,14):
        t=datetime.strptime(t,{8:"%Y%m%d",12:"%Y%m%d%H%M",14:"%Y%m%d%H%M%S"}[len(t)]).isoformat()[:10 if len(t)==8 else 19]
    try:
        stamp=datetime.fromisoformat(t)
    except ValueError:
        fmt="%Y-%m-%d" if " " not in t else "%Y-%m-%d %H:%M"+(":%S" if t.count(":")==2 else "")
        stamp=datetime.strptime(t,fmt)
    if stamp.tzinfo:
        stamp=stamp.astimezone(timezone.utc)
    return stamp.strftime("%Y-%m-%d %H:%M:%S" if " " in t or "T" in t else "%Y-%m-%d")


def read_csv(data):
    try:
        raw=data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw=data.decode("gb18030")
    lines=[l.strip() for l in raw.splitlines() if l.strip()]
    aliases=[("timestamp","datetime","date","dt","日期","时间戳","日期时间","时间","time","t"),
             ("open","开盘","开盘价","o"),("high","最高","最高价","h"),
             ("low","最低","最低价","l"),("close","收盘","收盘价","c"),("volume","vol","成交量","v","总手")]
    for i,line in enumerate(lines[:5]):
        delimiter=max([",","\t",";","|"],key=line.count)
        cols=[x.strip(' "\t').lower().split("(")[0] for x in line.split(delimiter)]
        idx=[next((cols.index(a) for a in group if a in cols),None) for group in aliases]
        if None not in idx[:5]:
            break
    else:
        raise ValueError("CSV 表头应包含 time,open,high,low,close,volume，支持对应中文名")
    clock=next((cols.index(k) for k in ("time","时间") if k in cols and cols.index(k)!=idx[0]),None)
    bars=[]
    for no,row in enumerate(csv.reader(lines[i+1:],delimiter=delimiter),i+2):
        try:
            stamp=row[idx[0]].strip()
            if clock is not None:
                hour=row[clock].strip()
                if hour.isdigit():
                    if len(hour)>6:
                        raise ValueError("时间格式异常")
                    hour=hour.zfill(4 if len(hour)<=4 else 6)
                    hour=":".join(hour[j:j+2] for j in range(0,len(hour),2))
                stamp+=" "+hour
            numbers=[float(row[k].strip().replace(",","")) if k is not None and row[k].strip() else
                     (0 if j==4 else math.nan) for j,k in enumerate(idx[1:])]
            bars.append(Bar(parse_time(stamp),*numbers))
        except (ValueError,IndexError,OverflowError) as exc:
            raise ValueError(f"CSV 第 {no} 行解析失败，请检查格式") from exc
    if any(len(b.t)>10 for b in bars):
        bars=[b if len(b.t)>10 else Bar(b.t+" 00:00:00",b.o,b.h,b.l,b.c,b.v) for b in bars]
    return validate(sorted(bars,key=lambda x:x.t))



def market_clock(market,dt):
    """Return the session position, or None for a timestamp outside regular hours."""
    return trading_hours.compile_schedule(trading_hours.DEFAULTS.get(market,"00:00-24:00")).locate(dt)


def aggregate(bars,base,target,drop_last=True,market="",plan=None,stats=None):
    if base==target:
        return bars
    m,n=PERIODS[base],PERIODS[target]
    if n<m or (n<=10080 and n%m) or (base=="1w" and n>10080):
        raise ValueError("无法从较大周期还原较小周期，请接入更细的行情")
    if m<1440 and not plan:
        plan=trading_hours.compile_schedule(trading_hours.DEFAULTS.get(market,"00:00-24:00"))
    if m<1440 and n>1440:
        daily=aggregate(bars,base,"1d",drop_last,market,plan,stats)
        return aggregate(daily,"1d",target,drop_last,market)
    out=[]
    old=None
    first=last=0
    contiguous=True
    day_len=1440
    def finish(final):
        if m<1440:
            boundary=min((first//n+1)*n,day_len)
            if first%n or not contiguous or (drop_last and last<boundary):
                if stats is not None:
                    stats["omitted"]=stats.get("omitted",0)+1
                return
        elif final and drop_last:
            return
        out.append(cur)
    for b in bars:
        dt=datetime.fromisoformat(b.t)
        slot=plan.locate(dt) if m<1440 else (dt.date(),0,1440)
        if slot is None:
            continue
        date,minute,duration=slot
        if target=="1w":
            key=date.isocalendar()[:2]
        elif target=="1mo":
            key=date.year,date.month
        elif target=="3mo":
            key=date.year,(date.month-1)//3
        elif target=="1y":
            key=date.year
        elif n==1440:
            key=date,duration
        else:
            key=date,duration,minute//n
        if old!=key:
            if old is not None:
                finish(False)
            cur=Bar(date.isoformat(),b.o,b.h,b.l,b.c,b.v) if n==1440 else b
            old=key
            first=minute
            contiguous=True
        else:
            contiguous=contiguous and minute==last
            cur=Bar(cur.t,cur.o,max(cur.h,b.h),min(cur.l,b.l),b.c,cur.v+b.v)
        last=minute+m
        day_len=duration
    if old is not None:
        finish(True)
    if len(out)<2:
        raise ValueError("完整周期不足两根，请检查交易时段、缩短周期或增加历史数据")
    return validate(out)


def demo():
    rng=random.Random(1142)
    p=126
    bars=[]
    for i in range(4800):
        dt=datetime(2025,3,1)+timedelta(minutes=i)
        a=p
        p+=sum(math.sin(i/k)*s for k,s in ((4,.28),(16,.25),(55,.105),(131,.05)))+rng.gauss(0,.39)
        bars.append(Bar(dt.isoformat(" "),round(a,2),round(max(a,p)+rng.random()*.6,2),
                        round(min(a,p)-rng.random()*.6,2),round(p,2),rng.randint(600,3000)))
    return bars


def request_json(url):
    req=Request(url,headers={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) ChanDesk/2.0"})
    if tencent.matches(url):
        return json.loads(tencent.download(req,8_000_000))
    with urlopen(req,timeout=10) as f:
        return json.loads(f.read(8_000_000))



def mainland_minutes(symbol,period,pending=None):
    size=PERIODS[period]
    field="m"+str(size)
    raw=request_json("https://ifzq.gtimg.cn/appstock/app/kline/mkline?param="+symbol+","+field+",,640")
    entry=(raw.get("data") or {}).get(symbol) if isinstance(raw.get("data"),dict) else None
    if not entry or not entry.get(field):
        raise ValueError("未取到该品种的分钟线，请检查市场代码或切换其他来源")
    now=datetime.now(BEIJING).replace(tzinfo=None)
    bars=[]
    auction=None
    for stamp,o,c,h,l,v,*_ in entry[field]:
        end=datetime.strptime(stamp,"%Y%m%d%H%M")
        o,c,h,l,v=map(float,(o,c,h,l,v))
        if end.hour==9 and end.minute==30:
            auction=end.date(),o,h,l,v
            continue
        start=end-timedelta(minutes=size)
        if auction and start.date()==auction[0] and start.hour==9 and start.minute==30:
            o,h,l,v=auction[1],max(h,auction[2]),min(l,auction[3]),v+auction[4]
        bar=Bar(start.isoformat(" "),o,h,l,c,v)
        if end<=now:
            bars.append(bar)
        elif pending is not None and start<=now:
            pending.append(bar)
    return validate(bars),"北京时间 · 分钟原始价 · 量按源站单位"


def exchange_time(ts,zone):
    try:
        from zoneinfo import ZoneInfo
        tz=ZoneInfo(zone)
    except (ImportError,KeyError):
        if zone in ("Asia/Shanghai","Asia/Hong_Kong"):
            tz=BEIJING
        elif zone in ("America/New_York","America/Chicago") and ts>=1167609600:
            # Fallback for current US exchange data on Windows without tzdata.
            offset=-5 if zone=="America/New_York" else -6
            year=datetime.fromtimestamp(ts,timezone.utc).year
            def sunday(month,d,hour):
                day=datetime(year,month,d,hour,tzinfo=timezone.utc)
                return (day+timedelta(days=(6-day.weekday())%7)).timestamp()
            summer=sunday(3,8,2-offset)<=ts<sunday(11,1,1-offset)
            tz=timezone(timedelta(hours=offset+int(summer)))
        else:
            tz=timezone.utc
            zone="UTC"
    return datetime.fromtimestamp(ts,tz),zone


def online(source,code,period):
    if not re.fullmatch(r"[A-Za-z0-9.^=_-]{1,26}",code):
        raise ValueError("行情代码格式有误")
    code=code.upper()
    if source=="tencent":
        if not re.fullmatch(r"(SH|SZ)\d{6}",code):
            raise ValueError("腾讯证券请输入 sh600519、sz000001 或 sh000001 等带市场的代码")
        symbol=code.lower()
        if period in ("1m","5m","15m","30m","60m"):
            return mainland_minutes(symbol,period)
        if period!="1d":
            raise ValueError("请先选择可合成的原始周期")
        payload=request_json("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param="+symbol+",day,,,640,qfq")
        entry=(payload.get("data") or {}).get(symbol) if isinstance(payload.get("data"),dict) else None
        if not entry:
            raise ValueError("腾讯证券未返回行情，请检查沪深市场前缀和六位代码")
        name="qfqday" if entry.get("qfqday") else "day"
        rows=entry.get(name) or []
        today=datetime.now(timezone(timedelta(hours=8)))
        bars=[]
        for t,o,c,h,l,v,*_ in rows:
            dt=datetime.strptime(t,"%Y-%m-%d").date()
            if dt>today.date() or (dt==today.date() and today.hour<16):
                continue
            bars.append(Bar(t,float(o),float(h),float(l),float(c),float(v)))
        return validate(bars),("前复权" if name=="qfqday" else "源站日线")+" · 北京时间 · 量按源站单位"
    if source!="yahoo":
        raise ValueError("未知行情源")
    span={"1m":"5d","5m":"1mo","15m":"1mo","30m":"1mo","60m":"1y","1d":"10y","1w":"10y","1mo":"max"}.get(period)
    if span is None:
        raise ValueError("该源不提供此基础周期")
    args=urlencode(dict(interval="1wk" if period=="1w" else period,range=span))
    obj=request_json("https://query1.finance.yahoo.com/v8/finance/chart/"+quote(code,safe="")+"?"+args)["chart"]
    if obj.get("error") or not obj.get("result"):
        raise ValueError("无行情，请检查代码和周期")
    chart=obj["result"][0]
    q=chart["indicators"]["quote"][0]
    zone=chart["meta"].get("exchangeTimezoneName","UTC")
    bars={}
    for j,ts in enumerate(chart["timestamp"]):
        vals=[q[k][j] for k in ("open","high","low","close")]
        if None in vals:
            continue
        dt,zone=exchange_time(ts,zone)
        if code.endswith((".SS",".SZ")) and PERIODS[period]<1440 and 690<=dt.hour*60+dt.minute<780:
            continue
        stamp=dt.strftime("%Y-%m-%d" if PERIODS[period]>=1440 else "%Y-%m-%d %H:%M:%S")
        bars[stamp]=Bar(stamp,*vals,(q["volume"][j] or 0) if "volume" in q else 0)
    try:
        return validate(list(bars.values())[:-1]),zone+" · 源站 OHLC · 剔除末根"
    except ValueError as error:
        if code.endswith((".SS",".SZ")):
            raise ValueError(f"{error}。可改选腾讯证券沪深日线") from error
        raise



def source_period(source,target):
    if source=="tencent":
        return {"3m":"1m","2h":"60m","4h":"60m"}.get(target,target if PERIODS[target]<1440 else "1d")
    if source=="yahoo":
        return {"3m":"1m","2h":"60m","4h":"60m","3mo":"1mo","1y":"1mo"}.get(target,target)
    return {"3mo":"1mo","1y":"1mo"}.get(target,target)


def prepare(item,target=None,preview=None):
    cfg=None
    pending=[]
    import connectors
    key=item["id"]
    base=item["base"]
    target=target or base
    market=item.get("market","")
    if target not in PERIODS:
        raise ValueError("周期无效")
    if key=="demo":
        bars=demo()
        note="模拟数据，非实盘"
    elif key.startswith("file-"):
        bars=validate([Bar(*r) for r in json.loads((LOCAL/(key+".json")).read_text(encoding="utf8"))])
        note="已收盘输入"
    elif item.get("provider")=="binance":
        from market import binance
        if item.get("hours",{}).get("kind","auto")!="auto":
            raise ValueError("币安现货按 UTC+8 全天交易，请使用自动时段")
        base=target
        bars,meta=binance.snapshot(item["code"],target)
        if preview is not None:
            preview.update(meta)
        note="币安现货 · UTC+8"
        if meta["gap"]:
            note+=" · 已按缺口截取连续行情"
    elif item.get("hybrid") and PERIODS[target]<1440:
        symbol=tencent.symbol(item["code"])
        if symbol.startswith("bj"):
            raise ValueError("北交所仅提供腾讯报价和同花顺历史日线，暂无可靠分钟线")
        base=source_period("tencent",target)
        bars,_=mainland_minutes(symbol,base,pending)
        bars=[Bar(b.t,b.o,b.h,b.l,b.c,b.v*100) for b in bars]
        pending=[Bar(b.t,b.o,b.h,b.l,b.c,b.v*100) for b in pending]
        note="腾讯分钟线 · 未复权 · 量为股"
    elif item.get("provider") in ("hithink","ht-forward","ht-backward"):
        if PERIODS[target]<1440:
            raise ValueError("同花顺公开接口只提供 A 股日线，请切换到有分钟行情的数据源")
        import ashare, hithink
        base="1d"
        if key.startswith("ash-"):
            bars=ashare.prices(item["code"])
            note="未复权 · 成交量为股 · 离线日线"
        else:
            direction=item["provider"][3:]
            bars=hithink.history(item["code"],direction)
            note="同花顺 · "+("前复权" if direction=="forward" else "后复权")+" · 成交量为股"
    elif key.startswith(("web-","ash-")):
        cfg=connectors.settings().get(market)
        source=item["provider"]
        if cfg:
            base=connectors.resolve(cfg,target)
            bars,note=connectors.load_bars(cfg,item["code"],base,market)
        elif source=="custom":
            raise ValueError("该市场的自定义行情接口未启用，请检查行情接口配置.json")
        else:
            base=source_period(source,target)
            bars,note=online(source,item["code"],base)
            note=SOURCES[source]+" · "+note
    else:
        raise ValueError("行情来源不存在")
    plan,info=trading_hours.resolve(item,cfg,note)
    info["base"]=base
    info["minutes"]=PERIODS[target]
    info["original"]=len(bars)
    if PERIODS[base]<1440:
        selected=[b for b in bars if plan.locate(datetime.fromisoformat(b.t)) is not None]
        info["filtered"]=len(bars)-len(selected)
        if len(selected)<2:
            raise ValueError("所选时段内不足两根 K 线，请检查数据时区或在交易时段中选用自然日")
        bars=selected
        trading_hours.inspect_bars(bars,plan.locate,PERIODS[base],info)
    if item.get("hybrid") and PERIODS[base]<1440 and preview is not None:
        # Only the chart can see the incomplete tail. Analysis uses the closed list below.
        from dataclasses import asdict
        partial=bars+[b for b in pending if b.t>bars[-1].t and plan.locate(datetime.fromisoformat(b.t)) is not None]
        if base!=target:
            partial=aggregate(partial,base,target,drop_last=False,market=market,plan=plan)
        tail=partial[-1]
    else:
        tail=None
    if base!=target:
        bars=aggregate(bars,base,target,market=market,plan=plan,stats=info)
        note+=" · 由 "+base+" 合成"
    if tail and tail.t>bars[-1].t:
        if all(math.isfinite(n) for n in (tail.o,tail.h,tail.l,tail.c,tail.v)) and 0<tail.l<=min(tail.o,tail.c)<=max(tail.o,tail.c)<=tail.h and tail.v>=0:
            preview.update(period=target,closedAt=[b.t for b in bars],cnBar=asdict(tail))
    return bars,note,plan,info


def fetch(item,target=None):
    bars,note,_,_=prepare(item,target)
    return bars,note

