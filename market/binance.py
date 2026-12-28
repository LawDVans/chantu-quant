"""Read-only Binance Spot candles. Exchange time and all stored times are in ms."""
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
import math
import sqlite3
from urllib.parse import urlencode

import feeds
from engine import Bar

BASE = "https://data-api.binance.vision/api/v3/"
SYMBOLS = ("BTCUSDT", "ETHUSDT")
WIRE = {k:k for k in ("1m","3m","5m","15m","30m","2h","4h","1d","1w")}
WIRE.update({"60m":"1h", "1mo":"1M", "3mo":"1M", "1y":"1M"})
TZ = timezone(timedelta(hours=8))
WINDOWS = (1000, 5000, 20000)
MAX_WINDOW = 21000


def stamp(t):
    return datetime.fromtimestamp(t / 1000, TZ).strftime("%Y-%m-%d %H:%M:%S")


def check(code, period):
    if code not in SYMBOLS or period not in WIRE:
        raise ValueError("2.0 仅支持 BTCUSDT 和 ETHUSDT 现货及指定周期")


def check_market(code,period):
    if period not in WIRE:
        raise ValueError("币安行情周期无效")
    if code not in SYMBOLS:
        from market.spot import check as check_spot
        check_spot(code)


def parse(row):
    t, close = int(row[0]), int(row[6])
    o,h,l,c,v = map(float, row[1:6])
    if not (0<t<close<10**13 and all(math.isfinite(n) and n < 1e25 for n in (o,h,l,c,v))
            and 0<l<=min(o,c)<=max(o,c)<=h and v>=0):
        raise ValueError("币安返回了无效的价格、时间或成交量")
    return (t, close, o,h,l,c,v)


def request(code, period, n, **kwargs):
    check_market(code, period)
    query = urlencode(dict(symbol=code, interval=WIRE[period], timeZone="8", limit=n, **kwargs))
    rows = feeds.request_json(BASE+"klines?"+query)
    if not isinstance(rows,list):
        raise ValueError("币安未返回 K 线")
    parsed = [parse(row) for row in rows]
    if any(a[0]>=b[0] for a,b in zip(parsed,parsed[1:])):
        raise ValueError("币安 K 线重复或时间倒序")
    return parsed


def connection():
    path = feeds.LOCAL / "binance-v2.sqlite"
    path.parent.mkdir(exist_ok=True,parents=True)
    db = sqlite3.connect(path,timeout=15)
    db.execute("""CREATE TABLE IF NOT EXISTS candles(
        sym TEXT, tf TEXT, t INTEGER, last INTEGER, o REAL,h REAL,l REAL,c REAL,v REAL,
        PRIMARY KEY(sym,tf,t)) WITHOUT ROWID""")
    return db


def closed_history(code, period, n, now, first, offline):
    """Page backwards, filling absent intervals only. Never persist a live candle."""
    key = (code,WIRE[period])
    db = connection()
    try:
        def cached(end, limit):
            return db.execute("""SELECT t,last,o,h,l,c,v FROM candles
                WHERE sym=? AND tf=? AND t<? AND t>=? ORDER BY t DESC LIMIT ?""",
                (*key,end,first,limit)).fetchall()
        if offline:
            return list(reversed(cached(now, n))), None, None
        page = request(code,period, min(1000,n+1) if not cached(now,1) else 3)
        live = next((r for r in page if r[0]<=now<=r[1]),None)
        if not live:
            raise ValueError("币安最新 K 线未对齐交易所时间，请刷新")
        def persist(rows):
            with db:
                db.executemany("INSERT OR REPLACE INTO candles VALUES(?,?,?,?,?,?,?,?,?)",
                               [(*key,*r) for r in rows if r[1]<now])
        persist(page)
        out = []
        edge = live[0]
        for _ in range(30):
            older = cached(edge,n-len(out))
            for row in older:
                if row[1]+1 != edge:
                    break
                edge = row[0]
                out.append(row)
            if len(out)>=n or edge<=first:
                break
            page = request(code,period,min(n-len(out),1000),endTime=edge-1)
            if not page:
                break
            if page[-1][1]+1!=edge:
                return list(reversed(out)),live,stamp(edge)
            persist(page)
        else:
            raise ValueError("历史数据分段过多，请缩短区间")
        return list(reversed(out)),live,None
    finally:
        db.close()


def calendar(rows, live, period):
    if period not in ("3mo","1y"):
        return rows,live
    count = 3 if period=="3mo" else 12
    groups = {}
    for r in rows+([live] if live else []):
        t = datetime.fromtimestamp(r[0]/1000,TZ)
        groups.setdefault((t.year,(t.month-1)//count),[]).append(r)
    closed,preview = [],None
    for parts in groups.values():
        if (datetime.fromtimestamp(parts[0][0]/1000,TZ).month-1)%count:
            continue
        result = (parts[0][0],parts[-1][1],parts[0][2],max(r[3] for r in parts),
                  min(r[4] for r in parts),parts[-1][5],sum(r[6] for r in parts))
        if live and parts[-1][0]==live[0]:
            preview = result
        elif len(parts)==count:
            closed.append(result)
    return closed,preview


def snapshot(code,period,n=5000,first=0,offline=False):
    check_market(code,period)
    if n not in WINDOWS or not 0<=first<10**13:
        raise ValueError("历史范围无效")
    now = 10**13 if offline else int(feeds.request_json(BASE+"time")["serverTime"])
    rows,live,gap = closed_history(code,period,MAX_WINDOW if first else n,now,first,offline)
    for j in range(len(rows)-1,0,-1):
        if rows[j-1][1]+1!=rows[j][0]:
            gap = stamp(rows[j][0])
            rows = rows[j:]
            break
    rows,live = calendar(rows,live,period)
    if len(rows)<2:
        raise ValueError("已收盘样本不足，请先在线加载或切换较短周期")
    if first and rows[0][0]!=first:
        raise ValueError("固定起点已超出窗口，请手动刷新")
    def bar(r):
        return Bar(stamp(r[0]),*r[2:])
    return [bar(r) for r in rows],dict(
        first=rows[0][0],symbol=code,period=period,wire=WIRE[period],offline=offline,gap=gap,serverTime=now,
        closedAt=[stamp(r[1]+1) for r in rows],
        live=dict(start=live[0],end=live[1]+1,bar=asdict(bar(live))) if live else None)
