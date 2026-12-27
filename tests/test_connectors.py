import json
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import feeds
import connectors as co
from engine import Bar


class ApiTests(unittest.TestCase):
    def setUp(self):
        root=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(co,"CONFIG",Path(root)/"config.json"))
        self.enterContext(patch.object(feeds,"LOCAL",Path(root)/"instruments"))
        self.calls=[]
        calls=self.calls
        class Api(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_GET(self):
                body=self.rfile.read(int(self.headers.get("Content-Length",0)))
                calls.append((self.path,self.headers,body))
                if self.path.startswith("/redirect"):
                    self.send_response(302)
                    self.send_header("Location","/unexpected")
                    self.end_headers()
                    return
                if self.path.startswith("/bad"):
                    self.send_error(403)
                    return
                data=[dict(ts=(datetime(2026,3,2,9,30)+timedelta(minutes=i)).isoformat(),
                           o=20,h=22,l=17,c=19,v=100+i) for i in reversed(range(120))]
                raw=json.dumps({"result":{"rows":data}}).encode()
                self.send_response(200)
                self.send_header("Content-Length",str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            do_POST=do_GET
        server=ThreadingHTTPServer(("127.0.0.1",0),Api)
        th=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True)
        th.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url=f"http://127.0.0.1:{server.server_port}"

    def save(self,data):
        co.CONFIG.write_text(json.dumps({"A股":data}),encoding="utf-8-sig")

    def test_get_override_refresh_and_no_secret_in_response(self):
        cfg=dict(url=self.url+"/{symbol_lower}?s={code}",params=dict(k="{interval}",limit="{limit}"),
                 api_key="example-key",intervals={"1m":"M1"},drop_last=False)
        self.save(cfg)
        result=app.dispatch("/api/analyze",{"id":"web-SH000001","period":"3m"})
        self.assertEqual(len(result["bars"]),40)
        self.assertEqual(result["bars"][0]["v"],303)
        p,h,_=self.calls[-1]
        self.assertEqual(p,"/sh000001?s=000001&k=M1&limit=1000")
        self.assertEqual(h["X-API-Key"],"example-key")
        self.assertEqual(app.dispatch("/api/providers",{}),{"A股":["1m"]})
        self.assertNotIn("example-key",json.dumps(result))
        self.save(self.url+"/updated?name={symbol}")
        data=app.dispatch("/api/analyze",{"id":"web-SH000001","period":"1m"})
        self.assertEqual(self.calls[-1][0],"/updated?name=SH000001")
        self.assertEqual(len(data["bars"]),119)

    def test_post_headers_body_and_local_metadata(self):
        cfg=dict(url=self.url+"/prices",method="POST",api_key="demo_auth",
                 headers={"Authorization":"Bearer {api_key}"},
                 params={"query":{"ticker":"{symbol}","size":"{limit}"}},rows_path="result.rows")
        self.save(cfg)
        data=app.register(dict(provider="custom",base="1m",code="600519.SH",market="A股",withData=True))
        item=data["item"]
        self.assertEqual(len(data["bars"]),119)
        self.assertEqual(len(self.calls),1)
        p,h,body=self.calls[-1]
        self.assertEqual(h["Authorization"],"Bearer demo_auth")
        self.assertIsNone(h.get("X-API-Key"))
        self.assertEqual(json.loads(body),{"query":{"ticker":"600519.SH","size":1000}})
        self.assertNotIn("demo_auth",(feeds.LOCAL/(item["id"]+".meta")).read_text(encoding="utf8"))
        self.save("")
        with self.assertRaises(ValueError):
            feeds.fetch(item)

    def test_errors_and_redirect_never_forward_query_key(self):
        for path in ["redirect","bad"]:
            self.save(dict(url=self.url+"/"+path+"?apikey={api_key}",api_key="private-test"))
            with self.assertRaises(ValueError) as ctx:
                app.compute(next(feeds.available()),{"period":"1m"})
            self.assertNotIn("private-test",str(ctx.exception))
        self.assertEqual(len(self.calls),2)

    def test_maps_and_time_shift(self):
        rows={"data":{"klines":["2025-09-02 01:31,1,2,4,0,50","2025-09-02 01:32,2,3,4,1,30"]}}
        cfg=dict(fields={"close":2,"high":3,"low":4},timestamp="end",offset_minutes=480,drop_last=False)
        bars=co.convert(cfg,json.dumps(rows).encode(),"1m","code")
        self.assertEqual(bars[0],Bar("2025-09-02 09:30:00",1,4,0,2,50))
        self.assertEqual(co.resolve({"intervals":{"1m":"1","60m":"60"}},"4h"),"60m")
        with self.assertRaises(ValueError):
            co.resolve({"intervals":{"1d":"day"}},"1m")
        csv=b"time,open,high,low,close\n20250101,1,2,0,2\n20250102,1,2,0,2"
        self.assertEqual(len(co.convert({"format":"csv","drop_last":False},csv,"1d","X")),2)
        with self.assertRaises(ValueError):
            co.convert({"format":"csv"},csv,"1m","X")


class Intraday(unittest.TestCase):
    def test_china_lunch_and_hour_buckets(self):
        bars=[]
        for hour,minute in [(9,30),(13,0)]:
            start=datetime(2026,3,3,hour,minute)
            bars.extend(Bar((start+timedelta(minutes=n)).isoformat(" "),5,7,4,6,10) for n in range(120))
        bars+=[Bar(b.t.replace("03-03","03-04"),5,7,4,6,10) for b in bars]
        for period,count in [("3m",160),("5m",96),("15m",32),("30m",16),("60m",8),("4h",2)]:
            out=feeds.aggregate(bars,"1m",period,market="A股")
            self.assertEqual(len(out),count)
            self.assertEqual(sum(b.v for b in out),4800)
        self.assertEqual([x.t[11:16] for x in feeds.aggregate(bars,"1m","60m",market="A股")][:4],
                         ["09:30","10:30","13:00","14:00"])

    def test_auction_merged_once(self):
        rows=[["202512010930","10","10","10","10","300"],
              ["202512010931","11","12","12","11","20"],
              ["202512010932","12","13","13","12","10"]]
        with patch.object(feeds,"request_json",return_value={"data":{"sh000001":{"m1":rows}}}):
            bars,_=feeds.online("tencent","sh000001","1m")
        self.assertEqual(bars[0],Bar("2025-12-01 09:30:00",10,12,10,12,320))
        self.assertEqual(bars[1].v,10)

    def test_intraday_resolution_by_venue(self):
        self.assertEqual(feeds.source_period("tencent","3m"),"1m")
        self.assertEqual(feeds.source_period("yahoo","4h"),"60m")
        self.assertEqual(feeds.source_period("binance","4h"),"4h")
        for p in ["1m","3m","5m","15m","30m","60m","4h"]:
            result=app.dispatch("/api/analyze",{"id":"demo","period":p})
            self.assertGreaterEqual(len(result["bars"]),2)
            self.assertEqual(result["period"],p)

