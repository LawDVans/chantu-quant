"""Atomic offline A-share store. DuckDB reads Parquet only during synchronization."""
import functools
import itertools
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import uuid
import zlib
from contextlib import closing
import feeds
import hithink as ht

_lock = threading.RLock()
_job = {"running":False, "stage":"", "error":""}

def path():
    return feeds.LOCAL / "ashare.sqlite"

def reader():
    return sqlite3.connect(path().resolve().as_uri()+"?mode=ro",uri=True)

def loader():
    vendor=str(feeds.BASE/".local"/"ashare_lib")
    # Older installations used a shared --target folder. Never shadow the
    # wheel selected for the project's own virtual environment with it.
    if sys.prefix == sys.base_prefix and vendor not in sys.path:
        sys.path.insert(0,vendor)
    try:
        import duckdb
        return duckdb
    except ImportError:
        raise ValueError("请先关闭缠图，再双击「安装部署.bat」安装或修复 DuckDB") from None

def packed(value):
    return zlib.compress(json.dumps(value,separators=(",",":"),allow_nan=False).encode(),2)

def unpacked(value):
    return json.loads(zlib.decompress(value))

@functools.lru_cache(maxsize=30000)
def stamp(ms):
    return ht.day(ms)

def raw(code):
    with _lock, closing(reader()) as db:
        r=db.execute("select data from bars where code=?",(ht.symbol(code),)).fetchone()
    return unpacked(r[0]) if r else []

def prices(code):
    rows=raw(code)
    if len(rows)<2:
        raise ValueError("该股票在官方数据中不足两根日线，暂时不能分析")
    return feeds.validate([feeds.Bar(stamp(r[0]),*r[1:6]) for r in rows])

def events(code):
    with _lock,closing(reader()) as db:
        return [dict(除权日=stamp(ms),每股分红=cash,每股送股=bonus,配股比例=ratio,配股价格=price)
                for ms,cash,bonus,ratio,price in db.execute(
                    "select ms,cash,bonus,ratio,price from events where code=? order by ms desc",(ht.symbol(code),))]

@functools.lru_cache(maxsize=1)
def _manifest(location,mtime):
    with closing(reader()) as db:
        obj=json.loads(db.execute("select value from info").fetchone()[0])
    items={}
    for code,r in obj.pop("stocks").items():
        key="ash-"+code
        items[key]=dict(id=key,code=code,name=r["name"],source="同花顺 · 本地",provider="hithink",
                        market="A股",base="1d",listed=r["listed"],n=r["n"],last=r["last"],
                        close=r["close"],prior=r["prior"])
    return obj,items

def manifest():
    with _lock:
        if not path().exists():
            return {},{}
        return _manifest(str(path()),path().stat().st_mtime_ns)

def syncing():
    with _lock:
        return _job["running"]

def status():
    with _lock:
        info,_=manifest()
        return dict(_job,configured=ht.configured(),info=info,latest=facts().get("summary"))

@functools.lru_cache(maxsize=1)
def _facts(location,mtime):
    return json.loads(Path(location).read_text(encoding="utf8"))

def facts():
    file=feeds.LOCAL/"ashare-latest.json"
    with _lock:
        return _facts(str(file),file.stat().st_mtime_ns) if file.exists() else {}

def refresh_facts():
    """Separate snapshot series, deliberately excluded from historical analysis."""
    stocks={v["code"]:v["name"] for v in manifest()[1].values()}
    if not stocks:
        raise ValueError("请先同步 A 股目录")
    start=ht.now().strftime("%Y-%m-%d %H:%M:%S")
    quotes={}
    for _ in range(100):
        offset=len(quotes)
        progress(f"获取最新快照　{offset:,} / {len(stocks):,} 只")
        reply=ht.request("a-share/prices/snapshot",limit=100,offset=offset)
        rows=reply.get("item") or []
        for r in rows:
            if r["thscode"] in quotes:
                raise ValueError("快照分页重复，请稍后重试")
            quotes[r["thscode"]]=r
        if len(rows)<100 or len(quotes)>=int(reply.get("total") or len(stocks)):
            break
        time.sleep(.65)
    valuations={}
    codes=list(stocks)
    for j in range(0,len(codes),100):
        progress(f"获取最新估值　{j:,} / {len(codes):,} 只")
        time.sleep(.65)
        reply=ht.request("a-share/valuations/snapshot",thscodes=",".join(codes[j:j+100]))
        for r in reply.get("item") or []:
            valuations[r["thscode"]]=r
    if min(len(quotes.keys()&stocks.keys()),len(valuations.keys()&stocks.keys()))<len(stocks)*.9:
        raise ValueError("快照或估值覆盖不足，未替换原数据")
    records=[]
    for c,name in stocks.items():
        q=quotes.get(c,{})
        v=valuations.get(c,{})
        fields={k:q.get(k) for k in ("last_price","price_change_ratio_pct","open_price","high_price","low_price","prev_price","volume","turnover")}
        fields.update({k:v.get(k) for k in ("pe_ttm","pe_mrq","pb_mrq","pcf_ttm","ps_ttm")})
        records.append(dict(thscode=c,name=name,**fields))
    summary=dict(start=start,time=ht.now().strftime("%Y-%m-%d %H:%M:%S"),count=len(records),
                 prices=sum(r["last_price"] is not None for r in records),
                 valuations=sum(any(r[k] is not None for k in ("pe_ttm","pe_mrq","pb_mrq","pcf_ttm","ps_ttm")) for r in records))
    temp=feeds.LOCAL/(uuid.uuid4().hex+".tmp")
    temp.write_text(json.dumps(dict(item=records,summary=summary),ensure_ascii=False,allow_nan=False),encoding="utf8")
    with _lock:
        os.replace(temp,feeds.LOCAL/"ashare-latest.json")
        _facts.cache_clear()
    return summary

def progress(stage):
    with _lock:
        _job["stage"]=stage

def _incoming(db, daily, until, previous):
    db.read_parquet(str(daily)).create_view("daily")
    days=[r[0] for r in db.sql("select distinct date_ms from daily order by date_ms desc").fetchall()]
    if not days or None in days:
        raise ValueError("官方日线缺少日期")
    days=[t for t in days if stamp(t)<=until]
    if not days:
        raise ValueError("未取得已收盘日线")
    if previous and (stamp(days[0])<previous["last"] or
                     sum(stamp(t)<=previous["last"] for t in days)<3):
        raise ValueError("近十个交易日与本地重叠不足，请选择重新全量同步")
    invalid=db.execute("""select count(*) from daily where
          currency is distinct from 'CNY' or "interval" is distinct from '1d' or adjusted is distinct from 'none'
          or open_price is null or low_price is null or close_price is null or high_price is null or volume is null
          or not isfinite(open_price+high_price+low_price+close_price+volume+coalesce(turnover,0))
          or low_price<=0 or low_price>least(open_price,close_price) or high_price<greatest(open_price,close_price)
          or volume<0 or turnover<0 or thscode is null""").fetchone()[0]
    if invalid:
        raise ValueError(f"全市场文件有 {invalid} 条数据未通过检查，本地库未更新")
    cursor=db.execute("""select thscode,date_ms,open_price,high_price,low_price,close_price,volume,turnover
                       from daily where date_ms<=? order by thscode,date_ms""",[days[0]])
    stream=itertools.chain.from_iterable(iter(lambda:cursor.fetchmany(25000),[]))
    for code,group in itertools.groupby(stream,lambda row:row[0]):
        values={}
        for row in group:
            if row[1] in values and row[1:]!=values[row[1]]:
                raise ValueError("同一股票同一交易日存在不同价格")
            values[row[1]]=row[1:]
        yield code,values

def ingest(folder,names,incremental=False,notify=progress):
    """Build a complete replacement beside the live database before publishing it."""
    folder=Path(folder)
    previous=manifest()[0]
    if incremental and not previous:
        raise ValueError("请先完成一次全量同步")
    if not names or any(not ht.SYMBOL.fullmatch(c) for c in names):
        raise ValueError("请核对同花顺 A 股目录")
    target=folder/(uuid.uuid4().hex+".sqlite")
    if target.exists():
        raise ValueError("临时库已存在，请重新同步")
    kind="daily-k-10d" if incremental else "daily-k"
    notify("检查股票目录、日期和价格")
    stocks={c:dict(v,n=0,first=None,last=None,close=None,prior=None) for c,v in sorted(names.items())}
    with closing(loader().connect()) as db, closing(sqlite3.connect(target)) as store:
        db.execute("SET threads=3")
        db.execute("SET memory_limit='1GB'")
        db.execute("SET temp_directory=?",[str(folder/"sort")])
        store.executescript("""create table bars(code text primary key, data blob not null);
             create table events(code text,ms integer,cash real,bonus real,ratio real,price real);
             create table info(value text);""")
        done=set()
        def put(code,rows):
            if not rows:
                return
            if len(rows)>feeds.MAX_BARS or any(stamp(a[0])>=stamp(b[0]) for a,b in zip(rows,rows[1:])):
                raise ValueError("交易日重复或数量异常")
            stocks[code].update(n=len(rows),first=stamp(rows[0][0]),last=stamp(rows[-1][0]),
                                close=rows[-1][4],prior=rows[-2][4] if len(rows)>1 else None)
            store.execute("insert into bars values (?,?)",(code,packed(rows)))
            done.add(code)
        for code,incoming in _incoming(db,folder/(kind+".parquet"),ht.cutoff(),previous if incremental else None):
            if code not in stocks:
                continue
            if incremental:
                existing={r[0]:r for r in raw(code)}
                existing.update(incoming)
                rows=[existing[k] for k in sorted(existing)]
            else:
                rows=list(incoming.values())
            put(code,rows)
            if len(done)%100==0:
                notify(f"日线入库　{len(done):,} / {len(names):,} 只")
        if incremental:
            for code in stocks.keys()-done:
                put(code,raw(code))
        if not done or len(done)<len(stocks)*.9 or len(done)<previous.get("coverage",0)*.95:
            raise ValueError("日线覆盖不足或目录不完整，保留原数据")
        notify("校验除权除息事件")
        db.read_parquet(str(folder/"adjustment-factors.parquet")).create_view("actions")
        actions=db.sql("""select thscode,ex_date_ms,dividend_per_share,per_share_bonus,allotment_ratio,allotment_price
                       from actions where currency='CNY'""").fetchall()
        actions=[a for a in actions if a[0] in stocks]
        if not actions or any(a[1] is None or not all(v is None or math.isfinite(v) for v in a[2:]) for a in actions):
            raise ValueError("除权除息文件格式异常，保留原数据")
        store.executemany("insert into events values(?,?,?,?,?,?)",actions)
        store.execute("create index by_event_code on events(code)")
        info=dict(stocks=stocks,count=len(stocks),coverage=len(done),rows=sum(v["n"] for v in stocks.values()),
                  first=min(stocks[c]["first"] for c in done),last=max(stocks[c]["last"] for c in done),
                  actions=len(actions),time=ht.now().strftime("%Y-%m-%d %H:%M:%S"),incremental=incremental,
                  exchanges={m:sum(c.endswith("."+m) for c in stocks) for m in ("SH","SZ","BJ")},
                  missing=[c+" "+stocks[c]["name"] for c in stocks if c not in done],
                  ready=sum(v["n"]>=2 for v in stocks.values()))
        if previous and info["last"]<previous["last"]:
            raise ValueError("下载的日线日期早于本地库，已停止更新")
        store.execute("insert into info values(?)",(json.dumps(info,ensure_ascii=False,allow_nan=False),))
        store.commit()
        if store.execute("pragma quick_check").fetchone()[0]!="ok":
            raise ValueError("新数据库校验失败，保留旧库")
    with _lock:
        os.replace(target,path())
        _manifest.cache_clear()
    return manifest()[0]

def _work(mode):
    try:
        if mode=="facts":
            refresh_facts()
            progress("全市场快照与估值已更新")
            return
        loader()
        names=ht.directory()
        recent=mode=="update" and bool(manifest()[0])
        with tempfile.TemporaryDirectory(dir=feeds.LOCAL) as folder:
            for kind,title in [("daily-k-10d" if recent else "daily-k","日线"),("adjustment-factors","除权除息")]:
                progress("请求"+title+"数据")
                ht.download(kind,Path(folder)/(kind+".parquet"),lambda n:progress(f"下载{title}　{n/1048576:.1f} MB"))
            ingest(folder,names,recent)
        progress("同步完成")
    except Exception as exc:
        with _lock:
            _job.update(error=str(exc) if isinstance(exc,ValueError) else "数据处理失败，请检查文件、网络及磁盘空间",
                        stage="同步未完成，保留原数据")
    finally:
        with _lock:
            _job["running"]=False

def start(mode):
    if mode not in ("full","update","facts"):
        raise ValueError("请选择全量或增量同步")
    ht.secret()
    with _lock:
        if not _job["running"]:
            feeds.LOCAL.mkdir(parents=True,exist_ok=True)
            _job.update(running=True,error="",stage="读取沪深京股票目录")
            threading.Thread(target=_work,args=(mode,),daemon=True).start()
        return status()
