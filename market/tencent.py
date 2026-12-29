"""Public Tencent A-share snapshots. All Tencent transports share this process-wide gate."""
from contextlib import contextmanager
from datetime import datetime
from http.client import HTTPException
import math
import re
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

BATCH = 60
INTERVAL = 0.4


class RequestGate:
    def __init__(self):
        self.lock = threading.Lock()
        self.next_start = self.pause_until = 0
        self.failures = 0

    @contextmanager
    def slot(self):
        # Serialize the actual send, not merely the callers reserving a timestamp.
        with self.lock:
            if time.monotonic() < self.pause_until:
                raise OSError("腾讯行情暂缓请求")
            while (delay := self.next_start - time.monotonic()) > 0:
                time.sleep(delay)
            self.next_start = time.monotonic() + INTERVAL
            try:
                yield
            except (OSError,HTTPException) as exc:
                self.failures = min(6,self.failures+1)
                if isinstance(exc,HTTPError) and exc.code in (403,429):
                    wait = max(60,2**self.failures)
                    retry = (exc.headers or {}).get("Retry-After","")
                    if retry.isdecimal():
                        wait = max(wait,int(retry[:6]))
                else:
                    wait = 2**self.failures
                self.pause_until = time.monotonic()+wait
                if isinstance(exc,HTTPError):
                    exc.close()
                raise
            else:
                self.failures = 0


gate = RequestGate()


def matches(url):
    host = (urlsplit(url).hostname or "").rstrip(".")
    return host=="gtimg.cn" or host.endswith(".gtimg.cn")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def download(request,limit):
    with gate.slot():
        with build_opener(NoRedirect).open(request,timeout=8) as res:
            data = res.read(limit+1)
        if len(data)>limit:
            raise ValueError("腾讯响应过大")
        return data


def symbol(code):
    code = re.sub(r"^(\d{6})\.(sh|sz|bj)$",r"\2\1",code.lower())
    if not re.fullmatch(r"(?:sh|sz|bj)\d{6}",code):
        raise ValueError("A 股代码无效")
    return code


def parse(raw,requested):
    result = {}
    for code,data in re.findall(r'v_((?:sh|sz|bj)\d{6})="([^"]*)"',raw.decode("gb18030","replace")):
        if code not in requested:
            continue
        fields = data.split("~")
        if len(fields)<35 or fields[2]!=code[2:] or not re.fullmatch(r"\d{14}",fields[30]):
            continue
        try:
            t = datetime.strptime(fields[30],"%Y%m%d%H%M%S")
            close,prior,op,volume,hi,lo = (float(fields[i]) for i in (3,4,5,6,33,34))
            if not all(map(math.isfinite,(close,prior,op,volume,hi,lo))):
                continue
            if min(close,prior)<=0 or volume<0 or min(op,hi,lo)<0:
                continue
            def depth(i):
                try:
                    price,size = float(fields[i]),float(fields[i+1])
                    if price>0 and size>=0 and math.isfinite(price+size):
                        return [price,size]
                except ValueError:
                    pass
                return None
            # Snapshot and depth volumes are in lots. Local unadjusted bars use shares.
            result[code] = dict(t=t.isoformat(" "),close=close,prior=prior,open=op,high=hi,low=lo,
                                lots=volume,bids=[depth(i) for i in range(9,19,2)],
                                asks=[depth(i) for i in range(19,29,2)])
        except (ValueError,OverflowError):
            continue
    return result


class QuoteCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = {}
        self.retry = 0

    def get(self,codes):
        keys = list(dict.fromkeys(symbol(c) for c in codes))
        if not 1<=len(keys)<=BATCH:
            raise ValueError("腾讯报价每批 1 至 60 只")
        with self.lock:
            now = time.monotonic()
            missing = [k for k in keys if k not in self.data or now-self.data[k][0]>=3]
            updated = {}
            if missing and now>=self.retry:
                try:
                    req = Request("https://qt.gtimg.cn/q="+",".join(missing),headers={"User-Agent":"ChanDesk/2.1"})
                    updated = parse(download(req,512_000),set(missing))
                except (OSError,HTTPException,ValueError):
                    pass
                if not updated:
                    self.retry = time.monotonic()+5
                for k,q in updated.items():
                    if k not in self.data or q["t"]>=self.data[k][1]["t"]:
                        self.data[k] = (time.monotonic(),q)
            result = {}
            for k in keys:
                if k in self.data:
                    cached_at,q = self.data[k]
                    stale = k in missing and updated.get(k) is not q
                    if not stale or time.monotonic()-cached_at < 300:
                        result[k] = dict(q,stale=stale)
            return result


cache = QuoteCache()
