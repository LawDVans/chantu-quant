"""Fixed-period 1h B2 vs 30m/15m/1h S1. Archived 15m inputs also drive the chart."""
from dataclasses import astuple
import argparse
import json
from pathlib import Path
from datetime import datetime,timedelta
from hashlib import sha256
from engine import Bar
import feeds
from market.archive import read,stamp,fetch_months,SYMBOLS
from studies.adjacent import MONTH_LIST
from strategies.timeframe import evaluate,combine

OUT=Path("交付/时间周期二买")
CACHE=feeds.LOCAL/"hourly-pairs"


def chunks(code):
    """Build each complete UTC quarter-hour from the same minute tape. Drop any partial bucket."""
    group=[]
    bars=[]
    prev=None
    for m in MONTH_LIST:
        for t,last,o,h,l,c,v in read(code,m,"1m"):
            if prev is not None and t<=prev:
                raise ValueError("分钟时间倒序")
            if (prev is not None and t!=prev+60000) or last!=t+59999:
                if len(bars)>=8:
                    yield bars
                bars,group=[],[]
            prev=t
            if last!=t+59999 or t%60000:
                continue
            if t%900000==0:
                group=[]
            if not group and t%900000:
                continue
            group.append(Bar(stamp(t),o,h,l,c,v))
            if len(group)==15:
                bars.append(combine(group))
                group=[]
    if len(bars)>=8:
        yield bars


def save_bars(bars):
    payload=json.dumps([astuple(b) for b in bars],separators=(",",":"),allow_nan=False).encode()
    key=sha256(payload).hexdigest()
    CACHE.mkdir(parents=True,exist_ok=True)
    (CACHE/(key+".json")).write_bytes(payload)
    return key


def load_bars(key):
    import re
    if not isinstance(key,str) or not re.fullmatch("[0-9a-f]{64}",key):
        raise ValueError("图表样本无效")
    payload=(CACHE/(key+".json")).read_bytes()
    if sha256(payload).hexdigest()!=key:
        raise ValueError("图表样本发生变化，请重新生成")
    return [Bar(*r) for r in json.loads(payload)]


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--online",action="store_true")
    p.add_argument("--cache",action="store_true")
    p.add_argument("--report",action="store_true")
    args=p.parse_args()
    OUT.mkdir(exist_ok=True,parents=True)
    path=OUT/"逐段交易.json"
    if args.online:
        fetch_months(MONTH_LIST,"1m")
    if args.report:
        runs=json.loads(path.read_text(encoding="utf8"))
    else:
        runs=[]
        for code in SYMBOLS:
            if args.cache:
                inputs=(load_bars(s["key"]) for s in json.loads(path.read_text(encoding="utf8")) if s["code"]==code)
            else:
                inputs=chunks(code)
            for bars in inputs:
                result=evaluate(bars)
                old=evaluate(bars,False)
                result.update(code=code,key=save_bars(bars),classic=old["rows"])
                runs.append(result)
                print(code,result["start"],result["hours"],[r["count"] for r in result["rows"]],flush=True)
        path.write_text(json.dumps(runs,ensure_ascii=False,allow_nan=False),encoding="utf8")
    from studies.timeframe_report import report
    report(runs,OUT)


if __name__=="__main__":
    main()
