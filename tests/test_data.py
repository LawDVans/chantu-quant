import unittest
import tempfile
import base64
from pathlib import Path
from unittest.mock import patch

import app
import feeds as f
from engine import Bar


class Data(unittest.TestCase):
    def test_csv_chinese_english(self):
        src="报价文件\n日期,时间,开盘,最高,最低,收盘,成交量\n2025/1/2,093501,10,13,9,12,508\n2025/1/2,093000,12,13,10,10,80"
        a,b=f.read_csv(src.encode("gb18030"))
        self.assertEqual(a.t,"2025-01-02 09:30:00")
        self.assertEqual(b.v,508)
        self.assertEqual(f.parse_time("2025-01-02T17:35:01.999+08:00"),b.t)
        self.assertEqual(f.parse_time("20250102093501"),b.t)
        self.assertEqual(f.parse_time("1704067200000"),"2024-01-01 00:00:00")
        rows=f.read_csv(b"time;open;high;low;close\n20250101;3;4;2;3\n20250102;4;4;4;4")
        self.assertEqual(rows[0].v,0)

    def test_bad_rows_never_imputed(self):
        for row in ["20250101,1,2,1,1","20250102,2,1,0,1","20250102,nan,2,1,1",
                    "20250102,1,,1,1","20250102,1,2,1,3"]:
            with self.assertRaises(ValueError):
                f.read_csv(("time,open,high,low,close\n20250101,1,2,1,2\n"+row).encode())

    def test_no_incomplete_higher_period(self):
        bars=f.demo()[:10]
        higher=f.aggregate(bars,"1m","3m")
        self.assertEqual(len(higher),3)
        self.assertEqual(higher[0],Bar(bars[0].t,bars[0].o,max(b.h for b in bars[:3]),
                        min(b.l for b in bars[:3]),bars[2].c,sum(b.v for b in bars[:3])))
        with self.assertRaises(ValueError):
            f.aggregate(bars,"15m","5m")
        with self.assertRaises(ValueError):
            f.aggregate(bars,"1w","1mo")

    def test_market_adapters(self):
        rows=[[1000*k,"1","2","0.5","1","26",1000*(k+1)] for k in range(3)]
        with patch.object(f,"request_json",return_value=rows),patch.object(f.time,"time",return_value=2.5):
            self.assertEqual(len(f.online("binance","BTCUSDT","5m")[0]),2)
        with self.assertRaises(ValueError):
            f.online("yahoo","bad/code","1d")
        q={k:[1,1,1] for k in ["open","high","low","close"]}
        obj={"chart":{"result":[{"timestamp":[86400,172800,259200],"meta":{},"indicators":{"quote":[q]}}]}}
        with patch.object(f,"request_json",return_value=obj) as req:
            self.assertEqual(len(f.online("yahoo","GC=F","1w")[0]),2)
            self.assertIn("interval=1wk",req.call_args.args[0])

    def test_mainland_prices_use_open_close_high_low_order(self):
        rows=[["2024-01-02","10","11","12","9","900"],["2024-01-03","11","10","11","10","700"]]
        with patch.object(f,"request_json",return_value={"data":{"sh600519":{"qfqday":rows}}}):
            bars,note=f.online("tencent","SH600519","1d")
            self.assertEqual(bars[0],Bar("2024-01-02",10,12,9,11,900))
            self.assertIn("前复权",note)


class Application(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(f,"LOCAL",Path(tmp.name)/"data"))


    def test_import_through_analysis_and_backtest(self):
        raw=b"time,open,high,low,close\n20240101,2,4,2,3\n20240102,3,4,3,4\n"
        item=app.dispatch("/api/add",dict(raw=base64.b64encode(raw).decode(),market="期货",code="TEST"))
        self.assertIn(item,app.dispatch("/api/list",{}))
        key=item["id"]
        self.assertEqual(app.dispatch("/api/quotes",dict(ids=[key]))[key]["close"],4)
        v=app.dispatch("/api/analyze",dict(id=key))
        opts=dict(id=key,strategy={},revision=v["revision"])
        self.assertEqual(app.dispatch("/api/analyze",opts)["count"],0)
        opts["revision"]="old"
        with self.assertRaises(ValueError):
            app.dispatch("/api/analyze",opts)

    def test_filter_uses_confirmation_and_period(self):
        opts=dict(ids=["demo","unknown"],period="15m",filter=dict(level=0,age=2000,group="*",side=""))
        v,bad=app.dispatch("/api/scan",opts)
        self.assertIn("error",bad)
        self.assertEqual(v["period"],"15m")
        self.assertGreater(v["hit"]["date"],v["hit"]["turn"])
        opts["filter"]["age"]=v["hit"]["age"]
        self.assertNotIn("hit",app.dispatch("/api/scan",opts)[0])
        opts["filter"]["age"]+=1
        self.assertEqual(v,app.dispatch("/api/scan",opts)[0])

    def test_negative_price_chart_only(self):
        raw=b"time,open,high,low,close\n20240101,-2,4,-2,3\n20240102,3,4,3,4\n"
        item=app.register(dict(raw=base64.b64encode(raw).decode(),code="WTI"))
        self.assertEqual(app.compute(item,{})["bars"][0]["o"],-2)
        with self.assertRaises(ValueError):
            app.compute(item,dict(strategy={}))

