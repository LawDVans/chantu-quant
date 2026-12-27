"""Read Binance monthly spot archives into isolated, checksummed research files."""
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from time import sleep
from urllib.request import urlopen
from zipfile import ZipFile

import feeds
from engine import Bar
from market.binance import SYMBOLS, stamp, parse

ROOT="https://data.binance.vision/data/spot/monthly/klines"
MONTHS=tuple(f"{n//12}-{n%12+1:02}" for n in range(2022*12,2026*12+5))
EARLIER=tuple(f"{n//12}-{n%12+1:02}" for n in range(2019*12,2020*12+11))
BRIDGE=tuple(f"{n//12}-{n%12+1:02}" for n in range(2020*12+11,2022*12))
# In these two archived one-minute rows the close precedes the open.
# Exclude only these exact records. The consumer restarts on a missing minute.
INVALID_MINUTES={("BTCUSDT",1608559740000,1608558440521),("ETHUSDT",1608559680000,1608558440528)}


def download(url):
    for attempt in range(3):
        try:
            with urlopen(url,timeout=20) as reply:
                return reply.read(8_000_000)
        except OSError:
            if attempt==2:
                raise
            sleep(2**attempt)


def archive(code,month,online=False,interval="15m"):
    if code not in SYMBOLS or interval not in ("15m","1m") or (
            month not in MONTHS+EARLIER and not (interval=="1m" and month in BRIDGE)):
        raise ValueError("不支持该历史批次")
    name=f"{code}-{interval}-{month}.zip"
    folder=feeds.LOCAL/"binance-archive"
    path=folder/name
    check=folder/(name+".CHECKSUM")
    if not (path.exists() and check.exists()):
        if not online:
            job="studies.recursive_second --online" if interval=="1m" else "market.archive"
            raise FileNotFoundError("缺少月包，请运行 python -m "+job)
        url=f"{ROOT}/{code}/{interval}/{name}"
        folder.mkdir(exist_ok=True,parents=True)
        payload=download(url)
        digest=download(url+".CHECKSUM").decode("ascii").split()[0]
        if sha256(payload).hexdigest()!=digest:
            raise ValueError("官方校验不符 "+name)
        path.write_bytes(payload)
        check.write_text(digest,encoding="ascii")
    payload=path.read_bytes()
    if sha256(payload).hexdigest()!=check.read_text(encoding="ascii").strip():
        raise ValueError("缓存已变更 "+name)
    return payload


def read(code,month,interval="15m"):
    with ZipFile(BytesIO(archive(code,month,interval=interval))) as z:
        info=z.infolist()
        if len(info)!=1 or info[0].file_size>14_000_000:
            raise ValueError("月包内容异常")
        with z.open(info[0]) as raw:
            for row in csv.reader(TextIOWrapper(raw,encoding="ascii")):
                for k in (0,6):
                    t=int(row[k])
                    row[k]=t//1000 if t>=10**15 else t
                if interval=="1m" and (code,row[0],row[6]) in INVALID_MINUTES:
                    continue
                yield parse(row)


def history(code,period):
    """Use complete UTC months preceding each original frozen period, never overlap it."""
    if period not in ("15m","60m"):
        raise ValueError("只支持分钟样本与小时样本")
    end="2026-06" if period=="15m" else "2024-09"
    edge=int(datetime.fromisoformat("2022-01-01").replace(tzinfo=timezone.utc).timestamp()*1000)
    bars,group,parts=[],[],[]
    # The March 2023 monthly file contains a shortened bar and an exchange gap.
    # Omit the entire affected clock hours for both experiments. Restart flat.
    gap=int(datetime(2023,3,24,12,tzinfo=timezone.utc).timestamp()*1000)
    resume=gap+7200000
    for month in MONTHS:
        if month>=end:
            break
        for t,last,o,h,l,c,v in read(code,month):
            if gap<=t<resume:
                if edge==gap:
                    if group:
                        raise ValueError("断点存在残缺分组")
                    parts.append((bars,stamp(gap)))
                    edge,bars=resume,[]
                continue
            if t!=edge or last!=t+899999:
                raise ValueError(f"{code} 历史时间不连续 {stamp(edge)} {stamp(t)} {stamp(last)}")
            edge+=900000
            group.append(Bar(stamp(t),o,h,l,c,v))
            if period=="15m" or len(group)==4:
                bars.append(Bar(group[0].t,group[0].o,max(b.h for b in group),
                                min(b.l for b in group),group[-1].c,sum(b.v for b in group)))
                group=[]
    if group or edge!=int(datetime.fromisoformat(end+"-01").replace(tzinfo=timezone.utc).timestamp()*1000):
        raise ValueError("月包末尾缺失")
    return [*parts,(bars,stamp(edge))]


def fetch_months(months,interval="15m"):
    jobs=[(s,m) for m in months for s in SYMBOLS]
    def fetch(pair):
        try:
            archive(*pair,online=True,interval=interval)
        except Exception as e:
            print(pair,str(e)[:160],flush=True)
            return 0
        return 1
    with ThreadPoolExecutor(4) as pool:
        verified=sum(pool.map(fetch,jobs))
        print("verified",verified,len(jobs),flush=True)
    if verified!=len(jobs):
        raise ValueError("部分归档没有下载成功，请稍后重试")


def main():
    fetch_months(MONTHS)
    for s in SYMBOLS:
        for bars,until in history(s,"15m"):
            print(s,len(bars),bars[0].t,until)


if __name__=="__main__":
    main()
