"""ChanDesk local application. Launch with python app.py or python app.py --no-browser."""
import argparse
import base64
import hashlib
import json
import os
import re
import socket
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import astuple
from http.client import HTTPConnection,HTTPException
from http.server import BaseHTTPRequestHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
import uuid

from browser_lifetime import BrowserServer, SCRIPT, with_tracker
from core.structure import analyze
from core.labels import tag_lab
import feeds
import connectors
import trading_hours
import ashare
import hithink
from core import lab
from market import binance,spot,tencent
from research import backtest

STATIC=feeds.BASE/"web"
INSTANCE=hashlib.sha256(str(feeds.BASE.resolve()).casefold().encode()).hexdigest()[:20]
NESTED_REPORT=feeds.BASE/"交付"/"次级别二买研究"/"次级别与二买类型.html"
PAIR_REPORT=feeds.BASE/"交付"/"本级二买次级一卖"/"本级二买次级一卖.html"
data_lock=threading.Lock()


def safe_name(value):
    return re.sub(r"[^a-zA-Z0-9\u3400-\u9fff ._=\-^]","",str(value)).strip()[:32]


def save_file(path,value):
    path.parent.mkdir(exist_ok=True)
    tmp=path.with_suffix("."+uuid.uuid4().hex+".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False),encoding="utf8")
    os.replace(tmp,path)


def saved_hours():
    try:
        raw=json.loads((feeds.LOCAL/"hours.json").read_text(encoding="utf8"))
    except FileNotFoundError:
        return {}
    except (OSError,ValueError):
        raise ValueError("无法读取 .local/hours.json，请检查品种时段设置文件") from None
    if not isinstance(raw,dict):
        raise ValueError("品种时段设置文件格式有误")
    return raw


def write_hours(key,selection):
    with data_lock:
        current=saved_hours()
        if selection["kind"]=="auto":
            current.pop(key,None)
        else:
            current[key]=selection
        save_file(feeds.LOCAL/"hours.json",current)


def register(body):
    provider=body.get("provider","file")
    base=body.get("base","1d")
    if base not in feeds.PERIODS:
        raise ValueError("未知周期")
    code=safe_name(body["code"]) if provider=="file" else str(body["code"]).strip()
    if provider=="binance":
        code=code.replace("/","").upper()
        spot.check(code)
        item=spot.instrument(code,base)
        return compute(item,{}) if body.get("withData") else item
    if provider!="file" and not re.fullmatch(r"[A-Za-z0-9.^=_:/-]{1,28}",code):
        raise ValueError("请输入有效的品种代码")
    name=safe_name(body.get("name","")) or code
    if not code:
        raise ValueError("请填写品种代码")
    if provider=="file":
        raw=base64.b64decode(body["raw"],validate=True)
        bars=feeds.read_csv(raw)
        if feeds.PERIODS[base]<1440 and any(len(b.t)==10 for b in bars):
            raise ValueError("分钟线请提供带时分的 K 线，日线文件请选择日线")
        source="文件导入"
        market=safe_name(body.get("market","导入"))
        key="file-"+hashlib.sha256(raw+base.encode()+code.encode()+market.encode()).hexdigest()[:20]
    else:
        if provider not in (*feeds.SOURCES,"custom"):
            raise ValueError("未知接口")
        source=feeds.SOURCES.get(provider,"配置接口")
        market=safe_name(body.get("market","其他"))
        if provider!="custom":
            code=code.upper()
            if provider in ("ht-forward","ht-backward"):
                code=hithink.symbol(code)
                market="A股"
                if feeds.PERIODS[base]<1440:
                    raise ValueError("同花顺公开接口只支持日线及以上周期")
                if not body.get("name"):
                    name=ashare.manifest()[1].get("ash-"+code,{}).get("name",code)
            elif provider=="tencent" or code.endswith((".SS",".SZ")):
                market="A股"
            elif code.endswith(".HK"):
                market="港股"
            elif code.endswith("=X"):
                market="外汇"
            elif code.endswith("=F"):
                market="期货"
        if provider=="custom" and not connectors.settings().get(market):
            raise ValueError("请先在行情接口配置.json 填写该市场的 url 并保存")
        key="web-"+hashlib.sha256((provider+"/"+market+"/"+code+"/"+base).encode()).hexdigest()[:20]
    if market=="数字货币" and provider!="file":
        raise ValueError("数字货币使用币安现货，请直接在行情列表搜索交易对")
    item=dict(id=key,provider=provider,name=name,code=code,base=base,market=market,source=source)
    item["hours"]=trading_hours.normalize(saved_hours().get(key))
    preview=None
    if provider!="file":
        if body.get("withData"):
            preview=compute(item,{"rules":body.get("rules",{})})
        else:
            feeds.fetch(item,base)
    with data_lock:
        if provider=="file":
            save_file(feeds.LOCAL/(key+".json"),[astuple(b) for b in bars])
        save_file(feeds.LOCAL/(key+".meta"),{k:v for k,v in item.items() if k!="hours"})
    return preview or item


def summarize(data):
    b=data["bars"]
    zs=[z for z in data["zones"] if z["level"]==0]
    trend="结构形成中"
    if zs:
        z=zs[-1]
        trend={"上破":"向上离开","下破":"向下离开"}.get(z["state"],{0:"中枢震荡",1:"上升结构",-1:"下降结构"}[z["trend"]])
    sig=next((s for s in reversed(data["signals"]) if s["level"]==0 and s["pass"] and s["kind"] in ("1","2","3")),None)
    return dict(trend=trend,total=len(b),last=b[-1]["t"],price=b[-1]["c"],
                recent=sig and dict(sig,when=sig.get("confirmed",b[sig["at"]]["t"])))


def stock_item(stock,source):
    if source in ("auto","hybrid"):
        return dict(stock,hybrid=True,source="同花顺历史 · 腾讯报价")
    if source=="hithink":
        return stock
    code=stock["code"]
    if source=="tencent":
        if code.endswith(".BJ"):
            return None
        code=code[-2:]+code[:6]
    return dict(id=stock["id"],name=stock["name"],market="A股",base="1d",
                code=code,provider=source,source=feeds.SOURCES.get(source,"配置接口"))


def instruments(keys=None):
    """Keep one configured A-share universe. A saved file keeps its own bars."""
    prefs=saved_hours()
    items={}
    requested=set(keys) if keys is not None else None
    def add(item):
        if item and (requested is None or item["id"] in requested):
            items[item["id"]]=dict(item,hours=trading_hours.normalize(prefs.get(item["id"])))
    need_stocks=requested is None or any(k.startswith("ash-") for k in requested)
    if need_stocks:
        stocks=ashare.manifest()[1]
        try:
            source=connectors.ashare_source()
        except ValueError:
            if requested is not None:
                raise
            source="unavailable"
            stocks={}
        for key in (stocks if requested is None else requested):
            if key in stocks:
                add(stock_item(stocks[key],source))
    if requested is None or any(not k.startswith("ash-") for k in requested):
        for item in feeds.available():
            if item["market"]=="数字货币" and item.get("provider")!="file":
                continue
            if requested is None and item["market"]=="A股" and item.get("provider")!="file":
                if source=="unavailable":
                    continue
                if item.get("preset") and (stocks or source=="hithink"):
                    continue
                if item.get("provider") in ("ht-forward","ht-backward"):
                    continue
                if stocks:
                    try:
                        if "ash-"+hithink.symbol(item["code"]) in stocks:
                            continue
                    except ValueError:
                        pass
                if source=="hithink" or source=="tencent" and item["provider"]!="tencent":
                    continue
                if source=="custom":
                    item=dict(item,provider="custom",source="配置接口")
            add(item)
    if requested:
        codes=[key[4:] for key in requested if key.startswith("web-") and spot.allowed(key[4:])]
        if codes:
            available=set(spot.directory()["symbols"])
            for code in codes:
                if code in available:
                    item=spot.instrument(code)
                    items[item["id"]]=item
    return items


def compute(item,body):
    target=body.get("period") or item["base"]
    if target not in feeds.PERIODS:
        raise ValueError("周期无效")
    if "strategy" in body and (item.get("provider")!="binance" or item["code"] not in binance.SYMBOLS):
        raise ValueError("仅开放币安 BTCUSDT 和 ETHUSDT 现货回测")
    preview={}
    bars,note,plan,hours=feeds.prepare(item,target,preview=preview)
    rules="calibrated-v2"
    context=(item["id"],target,rules,hours["windows"],hours["closed"],hours["roll"],hours["selected"])
    revision=hashlib.sha256(repr((context,bars)).encode("utf8")).hexdigest()[:24]
    if "revision" in body and body["revision"]!=revision:
        raise ValueError("行情、时段或分析规则已更新，请刷新行情后重新回测")
    data=analyze(bars,calibrated=True)
    meta=preview or {"period":target,"closedAt":[b.t for b in bars]}
    tag_lab(data,meta)
    trading_hours.label_bars(data["bars"],plan,feeds.PERIODS[target]<1440,hours)
    if "strategy" in body:
        return backtest(data,body["strategy"])
    if "filter" in body:
        opts=body["filter"]
        level=int(opts["level"])
        age=int(opts["age"])
        group=opts["group"]
        m=summarize(data)
        def accepts(s):
            return ((level<0 or level==s["level"]) and s["pass"] and len(bars)-s["at"]<=age
                    and (not opts["side"] or s["side"]==int(opts["side"]))
                    and (group=="*" or s["kind"] in group.split(",")))
        hit=next((s for s in reversed(data["signals"]) if accepts(s)),None)
        if hit:
            m.update(hit=dict(hit,date=hit["confirmed"],turn=bars[hit["i"]].t,
                              tradingDay=data["bars"][hit["at"]]["tradingDay"],
                              age=len(bars)-1-hit["at"]))
        return dict(item=item,period=target,**m)
    levels=[]
    for p in ("3m","5m","15m","30m","60m","4h","1d","1w","1mo","3mo","1y"):
        if feeds.PERIODS[p]<=feeds.PERIODS[target]:
            continue
        try:
            hi=feeds.aggregate(bars,target,p,market=item["market"],plan=plan)
        except ValueError:
            continue
        if len(hi)<12:
            break
        levels.append(dict(period=p,**summarize(analyze(hi,calibrated=True))))
        if len(levels)==3:
            break
    return dict(**data,item=item,note=note,period=target,mode=rules,meta=meta,revision=revision,hours=hours,
                summary=summarize(data),higher=levels,live=preview.get("live"))


def message(exc):
    if isinstance(exc,HTTPError):
        return f"行情源 HTTP {exc.code}，请检查代码、区域限制或稍后重试"
    if isinstance(exc,(URLError,socket.timeout,TimeoutError,ConnectionError)):
        return "行情源连接失败，请检查网络，或使用本地数据"
    if isinstance(exc,(ValueError,UnicodeError)):
        return str(exc)[:180]
    if isinstance(exc,(KeyError,TypeError,IndexError,OverflowError)):
        return "参数或行情字段不完整，请确认品种及周期"
    return "无法完成操作 · "+type(exc).__name__


def dispatch(route,body):
    if route=="/api/ashare/quotes":
        ids=body.get("ids")
        if not isinstance(ids,list) or not 1<=len(ids)<=tencent.BATCH or not all(isinstance(k,str) and k.startswith(("ash-","web-")) and len(k)<=40 for k in ids):
            raise ValueError("腾讯报价每批 1 至 60 个本地品种")
        # Never resolve an unrelated exchange ticker through the Binance directory.
        allowed=[k for k in ids if not k.startswith("web-") or not spot.allowed(k[4:])]
        selected=instruments(allowed)
        direct=any(i.get("provider")=="tencent" for i in selected.values()) and connectors.ashare_source() in ("auto","hybrid","tencent")
        mapping={}
        for k in allowed:
            item=selected.get(k)
            if item and (item.get("hybrid") or direct and item.get("provider")=="tencent"):
                mapping[k]=tencent.symbol(item["code"])
        values=tencent.cache.get(mapping.values()) if mapping else {}
        return {k:values[s] for k,s in mapping.items() if s in values}
    if route=="/api/spot/catalog":
        return spot.listing(body.get("refresh") is True)
    if route=="/api/spot/quotes":
        return spot.quotes()
    if route=="/api/spot/latest":
        code,period=body["symbol"],body["period"]
        spot.check(code)
        _,meta=binance.snapshot(code,period,1000)
        return dict(live=meta["live"],serverTime=meta["serverTime"])
    if route=="/api/lab/periods":
        from core.periods import api
        return api(body)
    if route=="/api/lab":
        return dict(lab.run(body),hasNestedReport=NESTED_REPORT.is_file(),hasPairReport=PAIR_REPORT.is_file())
    if route=="/api/lab/quote":
        binance.check(body["symbol"],body["period"])
        _,meta=binance.snapshot(body["symbol"],body["period"],1000)
        return meta["live"]
    if route=="/api/ashare/status":
        return ashare.status()
    if route=="/api/ashare/sync":
        return ashare.start(body.get("mode"))
    if route=="/api/ashare/lookup":
        if body["kind"]=="facts":
            return ashare.facts()
        if body["kind"]=="events":
            return {"item":ashare.events(body["code"])}
        return hithink.lookup(body["kind"],body.get("code",""),body.get("report",""),body.get("date",""))
    if route=="/api/hour-options":
        return {k:dict(name=v[0],windows=v[1],roll=v[2]) for k,v in trading_hours.PRESETS.items()}
    if route=="/api/providers":
        return {market:list(cfg.get("intervals") or {}) for market,cfg in connectors.settings().items()}
    if route=="/api/ashare/source":
        return dict(source=connectors.ashare_source())
    if route=="/api/add":
        return register(body)
    incoming=body.get("ids",[]) if route in ("/api/scan","/api/quotes") else [body.get("id","")]
    items=instruments(None if route=="/api/list" else incoming)
    if route=="/api/hours":
        item=items[body["id"]]
        action=body.get("action","preview")
        if action not in ("preview","save","reset"):
            raise ValueError("未知时段操作")
        if action=="reset":
            write_hours(item["id"],trading_hours.AUTO)
            return dict(ok=True)
        item["hours"]=trading_hours.normalize(body["hours"])
        result=compute(item,dict(period=body.get("period"),rules=body.get("rules",{})))
        if action=="preview":
            return result["hours"]
        write_hours(item["id"],item["hours"])
        return result
    if route=="/api/list":
        demo=items.pop("demo",None)
        return [*items.values(),*([demo] if demo else [])]
    if route=="/api/quotes":
        result={}
        for key in body["ids"][:40]:
            if key.startswith(("web-","ash-")) or key not in items:
                continue
            try:
                bars,_=feeds.fetch(items[key])
                result[key]=dict(close=bars[-1].c,prior=bars[-2].c,t=bars[-1].t,
                                 line=[b.c for b in bars[-22:]])
            except (ValueError, OSError):
                continue
        return result
    if route=="/api/analyze":
        return compute(items[body["id"]],body)
    if route=="/api/scan":
        def run(key):
            try:
                return compute(items[key],body)
            except Exception as exc:
                return dict(id=key,error=message(exc))
        if not 1<=len(body["ids"])<=12:
            raise ValueError("每批 1 至 12 个品种")
        with ThreadPoolExecutor(max_workers=3) as pool:
            return list(pool.map(run,body["ids"]))
    raise ValueError("未知接口")


class Handler(BaseHTTPRequestHandler):
    def send_body(self,content,mime="application/json; charset=utf-8",status=200):
        if mime.startswith("text/html"):
            content=with_tracker(content)
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(content)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        port=self.server.server_port
        self.send_header("Content-Security-Policy",f"default-src 'self'; connect-src 'self' ws://127.0.0.1:{port} ws://localhost:{port} wss://data-stream.binance.vision; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(content)

    def valid(self):
        hosts={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
        return self.headers.get("Host") in hosts and self.headers.get("Origin","") in {"","http://"+self.headers.get("Host","")}

    def log_message(self,*args):
        return

    def do_GET(self):
        path=urlsplit(self.path).path
        if path=="/_page.js" and self.valid():
            self.send_body(SCRIPT,"text/javascript; charset=utf-8")
            return
        if path=="/_page":
            self.server.track(self)
            return
        if path=="/api/instance" and self.valid():
            self.send_body(INSTANCE.encode(),"text/plain")
            return
        types={"/":"text/html","/style.css":"text/css","/app.js":"text/javascript","/chart.js":"text/javascript","/icon.svg":"image/svg+xml"}
        types["/research.js"]="text/javascript"
        types["/details.js"]="text/javascript"
        types["/intraday.js"]="text/javascript"
        types["/hours.js"]="text/javascript"
        types["/ashare.js"]="text/javascript"
        types["/spot.js"]="text/javascript"
        types["/tencent.js"]="text/javascript"
        types["/second.js"]="text/javascript"
        types["/nested.js"]="text/javascript"
        types["/adjacent.js"]="text/javascript"
        types.update({"/period.html":"text/html","/period.js":"text/javascript","/period.css":"text/css"})
        reports={"/calibration.html":feeds.BASE/"交付"/"原著校准"/"六类买卖点校准.html",
                 "/timeframe-report.html":feeds.BASE/"交付"/"时间周期二买"/"小时二买对照.html"}
        if path in reports and self.valid() and reports[path].is_file():
            self.send_body(reports[path].read_bytes(),"text/html; charset=utf-8")
            return
        if path=="/adjacent-report.html" and self.valid() and PAIR_REPORT.is_file():
            self.send_body(PAIR_REPORT.read_bytes(),"text/html; charset=utf-8")
            return
        if path=="/nested-report.html" and self.valid() and NESTED_REPORT.is_file():
            self.send_body(NESTED_REPORT.read_bytes(),"text/html; charset=utf-8")
            return
        types.update({"/lab.html":"text/html","/lab.js":"text/javascript","/lab.css":"text/css"})
        if path not in types or not self.valid():
            self.send_error(404)
            return
        self.send_body((STATIC/("index.html" if path=="/" else path[1:])).read_bytes(),types[path]+"; charset=utf-8")

    def do_POST(self):
        if not self.valid() or self.headers.get_content_type()!="application/json" or self.headers.get("X-Chan")!="1":
            self.send_error(403)
            return
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=16*1024*1024:
                raise ValueError("单次文件过大")
            body=json.loads(self.rfile.read(length))
            result=dispatch(self.path,body)
            enc=json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
        except Exception as exc:
            self.send_body(json.dumps({"error":message(exc)}).encode(),status=400)
            return
        self.send_body(enc)


def same_instance(port):
    conn=HTTPConnection("127.0.0.1",port,timeout=.7)
    try:
        conn.request("GET","/api/instance")
        response=conn.getresponse()
        return response.status==200 and response.read(21)==INSTANCE.encode()
    except (HTTPException,OSError):
        return False
    finally:
        conn.close()


class LocalServer(BrowserServer):
    # On Windows address reuse can leave two listeners serving different builds.
    allow_reuse_address=os.name!="nt"

    def busy(self):
        return ashare.syncing()


def main():
    pa=argparse.ArgumentParser()
    pa.add_argument("--port",type=int,default=8765)
    pa.add_argument("--no-browser",action="store_true")
    args=pa.parse_args()
    try:
        feeds.LOCAL.mkdir(exist_ok=True,parents=True)
        (feeds.LOCAL/hithink.KEYFILE).open("x",encoding="utf8").close()
    except OSError:
        pass
    try:
        server=LocalServer(("127.0.0.1",args.port),Handler)
    except OSError:
        if args.port and same_instance(args.port):
            url=f"http://127.0.0.1:{args.port}/"
            print("ChanDesk  "+url+"   already running",flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            return
        server=LocalServer(("127.0.0.1",0),Handler)
    url=f"http://127.0.0.1:{server.server_port}/"
    print("ChanDesk  "+url+"   关闭最后一个网页约 2 秒后自动停止，也可按 Ctrl+C 退出。",flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__=="__main__":
    main()

