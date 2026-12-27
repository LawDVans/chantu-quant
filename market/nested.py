"""Minute observations for a parent pullback. All ranges are [open, next open)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta
from collections import Counter
import json
import sqlite3
from time import sleep
from urllib.error import HTTPError
import feeds
from engine import Bar
from market.binance import request,stamp,TZ,SYMBOLS


def ms(t):
    return int(datetime.fromisoformat(t).replace(tzinfo=TZ).timestamp()*1000)


def db():
    folder=feeds.LOCAL/"nested"
    folder.mkdir(exist_ok=True,parents=True)
    con=sqlite3.connect(folder/"minute.sqlite",timeout=30)
    con.execute("""CREATE TABLE IF NOT EXISTS minutes(
        symbol TEXT, t INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL,
        PRIMARY KEY(symbol,t)) WITHOUT ROWID""")
    return con


def candles(code,start,end,online=False):
    a,b=ms(start),ms(end)
    if code not in SYMBOLS or not 0<b-a<=60*1000*60000 or (b-a)%60000:
        raise ValueError("分钟观察范围无效")
    con=db()
    try:
        records=dict((t,prices) for t,*prices in con.execute(
            "SELECT t,o,h,l,c,v FROM minutes WHERE symbol=? AND t>=? AND t<? ORDER BY t",(code,a,b)))
        t=a
        while t<b:
            if t in records:
                t+=60000
                continue
            if not online:
                return []
            end_ms=min(b,t+1000*60000)
            for n in range(3):
                try:
                    page=request(code,"1m",(end_ms-t)//60000,startTime=t,endTime=end_ms-1)
                    break
                except OSError as exc:
                    if n==2 or isinstance(exc,HTTPError) and exc.code<500:
                        raise
                    sleep(2**n)
            if not page or page[0][0]!=t:
                raise ValueError(f"缺少分钟线 {code} {stamp(t)}")
            for ts,last,*prices in page:
                if ts!=t or last!=ts+59999 or ts>=end_ms:
                    raise ValueError(f"分钟线断档 {code} {stamp(t)}")
                records[t]=prices
                t+=60000
            with con:
                con.executemany("INSERT OR IGNORE INTO minutes VALUES(?,?,?,?,?,?,?)",
                                [(code,row[0],*row[2:]) for row in page])
        return [Bar(stamp(t),*records[t]) for t in range(a,b,60000)]
    finally:
        con.close()


def populate():
    spans=json.loads((feeds.LOCAL/"nested"/"periods.json").read_text(encoding="utf8"))
    def read(span):
        code,tf,start,end=span
        try:
            return len(candles(code,start,end,True))
        except (ValueError,OSError) as exc:
            print(code,tf,start,str(exc)[:120],flush=True)
            return 0
    with ThreadPoolExecutor(4) as pool:
        sizes=[]
        for size in pool.map(read,spans):
            sizes.append(size)
            if len(sizes)%40==0:
                print(len(sizes),"of",len(spans),flush=True)
    print("complete",len(sizes)-sizes.count(0),len(spans),"minutes",sum(sizes))


if __name__=="__main__":
    populate()
