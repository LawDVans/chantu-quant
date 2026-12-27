"""Official HiThink A-share REST client. Credentials never leave the API origin."""
import json
import os
import re
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, Request, HTTPRedirectHandler
from urllib.error import HTTPError

import feeds

HOST = "https://fuyao.aicubes.cn/api/"
SYMBOL = re.compile(r"[0-9]{6}\.(SH|SZ|BJ)")
KEYFILE = "同花顺API密钥.txt"

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def secret():
    value = os.getenv("HITHINK_FINANCE_API_KEY","").strip()
    if not value:
        try:
            value = (feeds.LOCAL / KEYFILE).read_text(encoding="utf-8-sig").strip()
        except (OSError,UnicodeError):
            value = ""
    if not value:
        raise ValueError("未找到密钥，请填写 .local/同花顺API密钥.txt 或设置 HITHINK_FINANCE_API_KEY")
    if not re.fullmatch(r"[!-~]{1,2048}",value):
        raise ValueError("密钥文件只需一行 API Key，请检查空格及编码")
    return value

def configured():
    try:
        return bool(secret())
    except ValueError:
        return False

def request(path, **params):
    key = secret()
    url = HOST + path + ("?"+urlencode(params) if params else "")
    query = Request(url,headers={"X-api-key":key,"User-Agent":"ChanDesk/1.1","Accept":"application/json"})
    for attempt in range(3):
        try:
            with build_opener(NoRedirect).open(query,timeout=35) as f:
                obj=json.loads(f.read(24_000_000))
            break
        except HTTPError as e:
            if e.code in (401,403):
                raise ValueError("同花顺授权失败，请检查密钥和数据权限") from None
            if e.code==429 and attempt==2:
                raise ValueError("同花顺调用达到频率或日配额上限，请稍后再试") from None
            if e.code not in (429,500,502,503,504) or attempt==2:
                raise ValueError(f"同花顺接口 HTTP {e.code}") from None
        except (ValueError,OSError):
            if attempt==2:
                raise ValueError("同花顺连接失败或响应格式异常，请检查网络") from None
        time.sleep(2**(attempt+1))
    if not isinstance(obj,dict):
        raise ValueError("同花顺响应格式异常")
    code=obj.get("code")
    if code in (2002,2004):
        raise ValueError("同花顺密钥无效或无数据权限，请在官方管理页核对")
    if code==4040:
        raise ValueError("官方数据暂未就绪，请稍后同步")
    if code!=0 or not isinstance(obj.get("data"),dict):
        raise ValueError("同花顺接口未返回有效数据，业务代码 "+(str(code) if type(code)==int else "未知"))
    return obj["data"]

def directory():
    out={}
    for offset in range(0,100000,1000):
        rows=request("meta/tickers/list",asset_type="a-share",limit=1000,offset=offset).get("item")
        if not isinstance(rows,list):
            raise ValueError("股票目录格式异常")
        for r in rows:
            code=r.get("thscode","")
            if r.get("asset_type","a-share")!="a-share" or not SYMBOL.fullmatch(code):
                continue
            if code in out:
                raise ValueError("股票目录分页重复，请重试")
            out[code]=dict(name=r.get("name") or code,listed=r.get("list_date"),end=r.get("end_date"))
        if len(rows)<1000:
            if not out:
                raise ValueError("同花顺未返回 A 股目录")
            return out
        time.sleep(.55)
    raise ValueError("股票目录分页异常")

def download(kind, dest, progress):
    if kind not in ("daily-k","daily-k-10d","adjustment-factors"):
        raise ValueError("未知文件")
    for attempt in range(2):
        url=request("dump/market-dumps/"+kind+"/download-url").get("presigned_url","")
        if not isinstance(url,str) or not url.startswith("https://") or not urlsplit(url).hostname:
            raise ValueError("同花顺下载地址格式异常")
        try:
            # No key on the second request. Do not persist the signed link or original errors.
            with build_opener(NoRedirect).open(Request(url),timeout=120) as f, dest.open("wb") as out:
                size=0
                while chunk:=f.read(1024*1024):
                    size+=len(chunk)
                    if size>3_500_000_000:
                        raise ValueError("文件异常大")
                    out.write(chunk)
                    progress(size)
                if size!=int(f.headers.get("Content-Length",size)) or size<12:
                    raise ValueError("文件不完整")
            with dest.open("rb") as f:
                if f.read(4)!=b"PAR1":
                    raise ValueError("数据文件格式异常")
                f.seek(-4,2)
                if f.read()!=b"PAR1":
                    raise ValueError("文件尾缺失")
            return
        except Exception:
            if attempt:
                raise ValueError("官方数据文件下载未完成，请检查网络、磁盘空间与权限后重新同步") from None
            time.sleep(2)

def now():
    return datetime.now(feeds.BEIJING)

def day(ms):
    return datetime.fromtimestamp(int(ms)/1000,feeds.BEIJING).date().isoformat()

def cutoff():
    dt=now()
    return (dt.date()-timedelta(days=int(dt.hour<16))).isoformat()

def symbol(value):
    code=str(value).strip().upper()
    if re.fullmatch(r"(SH|SZ|BJ)\d{6}",code):
        code=code[2:]+"."+code[:2]
    if not SYMBOL.fullmatch(code):
        raise ValueError("请填写股票代码，如 600519.SH、000001.SZ、920001.BJ")
    return code

def history(code,adjust="forward"):
    if adjust not in ("none","forward","backward"):
        raise ValueError("请检查复权方式")
    dt=now()
    data=request("a-share/prices/historical",thscode=symbol(code),interval="1d",adjust=adjust,
                 start=int((dt-timedelta(days=3650)).timestamp()*1000),end=int(dt.timestamp()*1000))
    rows=data.get("item") or []
    end=cutoff()
    bars=[]
    for r in rows:
        date=day(r["date_ms"])
        if date<=end:
            bars.append(feeds.Bar(date,*[float(r[k]) for k in ("open_price","high_price","low_price","close_price","volume")]))
    return feeds.validate(sorted(bars,key=lambda b:b.t))


def lookup(kind,code="",period="",trade_date=""):
    """Narrow, typed queries. No client-controlled host, paths or credential parameters."""
    if kind=="calendar":
        return request("a-share/calendar/trading-days")
    if kind in ("limit-up-pool","limit-down-pool","limit-break-pool"):
        try:
            dt=datetime.strptime(trade_date,"%Y-%m-%d").replace(tzinfo=feeds.BEIJING)
        except ValueError:
            raise ValueError("请选择有效的查询交易日") from None
        return request("a-share/special-data/"+kind,date_ms=int(dt.timestamp()*1000),page=1,size=200)
    code=symbol(code)
    if kind in ("quote","value"):
        return request("a-share/"+("prices" if kind=="quote" else "valuations")+"/snapshot",thscodes=code)
    if kind in ("income-statements","cash-flow-statements","balance-sheets"):
        return request("a-share/financials/"+kind,thscode=code,period="quarterly",limit=8)
    if kind=="indicators":
        if not re.fullmatch(r"20[0-9]{2}-[1-4]",str(period)):
            raise ValueError("请填财报期，如 2025-4")
        return request("a-share/financials/indicators",thscode=code,report=period)
    raise ValueError("不支持此查询")
