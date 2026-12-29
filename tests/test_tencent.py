"""No credentials or network required for the hybrid market tests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import app, connectors, feeds
from market import tencent as tx


def quote(code="sh600519", date="20260302105512", price="12"):
    fields = ["1","示例",code[2:],price,"11","11.5","500","300","200"]
    for side in (-1,1):
        for n in range(1,6):
            fields.extend([str(12+side*n/100),str(100*n)])
    fields.extend(["",date,"1","9.09","12.2","10.8"])
    return ('v_'+code+'="'+"~".join(fields)+'";\n').encode("gbk")


def stock(code):
    return dict(id="ash-"+code,code=code,name="样本",source="同花顺 · 本地",provider="hithink",
                market="A股",base="1d",n=3,last="2026-02-27",close=11,prior=10)


class TestHybrid(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(feeds,"LOCAL",root))
        self.enterContext(patch.object(connectors,"CONFIG",root/"test.json"))
        self.stocks={s["id"]:s for s in map(stock,["600519.SH","000001.SZ","920002.BJ"])}
        self.enterContext(patch.object(app.ashare,"manifest",return_value=({},self.stocks)))
        self.enterContext(patch.object(tx,"cache",tx.QuoteCache()))
        self.fetch=self.enterContext(patch.object(tx,"download",side_effect=AssertionError("no network")))

    def source(self,s):
        connectors.CONFIG.write_text(json.dumps({"A股":{"source":s}}),encoding="utf8")

    def snapshots(self,keys=None):
        return app.dispatch("/api/ashare/quotes",{"ids":keys or list(self.stocks)})

    def test_batch_routing_and_book(self):
        self.fetch.side_effect=None
        self.fetch.return_value=b"".join(quote(code) for code in ("bj920002","sh600519","sz000001"))
        result=self.snapshots()
        self.assertEqual(set(result),set(self.stocks))
        q=result["ash-600519.SH"]
        self.assertEqual((q["close"],q["prior"],q["lots"],q["t"]),(12,11,500,"2026-03-02 10:55:12"))
        self.assertEqual(q["asks"][0],[12.01,100])
        self.assertEqual(q["bids"][-1],[11.95,500])
        self.assertEqual(self.fetch.call_args.args[0].full_url,"https://qt.gtimg.cn/q=sh600519,sz000001,bj920002")
        self.snapshots()
        self.fetch.assert_called_once()

    def test_reject_unknown_and_invalid(self):
        self.assertEqual(self.snapshots(["ash-000000.SH","web-BTCUSDT"]),{})
        with self.assertRaises(ValueError):
            self.snapshots(["ash-600519.SH"]*61)
        with self.assertRaises(ValueError):
            tx.symbol("600519.SH&url=x")
        for raw in (quote(price="NaN"),quote(price="-1"),quote(date="20261232108022"),quote("sz000001"),b"v_pv_none_match="):
            self.assertFalse(tx.parse(raw,{"sh600519"}))

    def test_source_isolation(self):
        self.source("hybrid")
        self.assertTrue(all(i["hybrid"] for i in app.instruments(list(self.stocks)).values()))
        self.assertNotIn("hybrid",self.stocks["ash-000001.SZ"])
        self.source("hithink")
        self.assertFalse(self.snapshots())
        self.assertFalse(app.instruments(["ash-600519.SH"])["ash-600519.SH"].get("hybrid"))
        connectors.CONFIG.write_text(json.dumps({"A股":{"url":"https://example.invalid/"}}),encoding="utf8")
        self.assertFalse(self.snapshots())
        self.fetch.assert_not_called()

    def test_no_daily_quote_in_confirmed_signals(self):
        k="ash-600519.SH"
        self.fetch.side_effect=None
        self.fetch.return_value=quote()
        self.snapshots([k])
        bars=[feeds.Bar("2026-02-"+str(i),11,12,10,11,50000) for i in (25,26,27)]
        with patch.object(app.ashare,"prices",return_value=bars):
            result=app.dispatch("/api/analyze",dict(id=k))
        self.assertEqual(result["bars"][-1]["t"],"2026-02-27")
        self.assertEqual(len(result["bars"]),3)
        self.assertIsNone(result["live"])
        self.fetch.assert_called_once()

    def test_intraday_units_auction_and_pending(self):
        class LocalTime(datetime):
            @classmethod
            def now(cls,tz=None):
                return cls(2026,3,2,9,37,20,tzinfo=tz)
        rows=[[f"2026030209{i}",11,11,12,10,2] for i in range(30,39)]
        obj={"data":{"sz000001":{"m1":rows}}}
        self.fetch.side_effect=None
        self.fetch.return_value=json.dumps(obj).encode()
        with patch.object(feeds,"datetime",LocalTime):
            r=app.dispatch("/api/analyze",dict(id="ash-000001.SZ",period="1m"))
            self.assertEqual(len(r["bars"]),7)
            self.assertEqual(r["bars"][0]["v"],400)
            self.assertEqual(r["meta"]["cnBar"]["t"],"2026-03-02 09:37:00")
            self.assertNotIn(r["meta"]["cnBar"]["t"],r["meta"]["closedAt"])
            r=app.dispatch("/api/analyze",dict(id="ash-000001.SZ",period="3m"))
            self.assertEqual(len(r["bars"]),2)
            self.assertEqual(r["bars"][0]["v"],800)
            self.assertEqual(r["meta"]["cnBar"]["v"],400)
        self.assertIn("param=sz000001,m1",self.fetch.call_args.args[0].full_url)

    def test_bj_history_minutes_unavailable(self):
        with self.assertRaisesRegex(ValueError,"北交所"):
            app.dispatch("/api/analyze",dict(id="ash-920002.BJ",period="1m"))
        self.fetch.assert_not_called()

    def test_failure_recovery_and_no_time_reversal(self):
        self.fetch.side_effect=[quote(),quote(date="20260302105510"),TimeoutError(),quote(price="12.1")]
        k="ash-600519.SH"
        with patch.object(tx.time,"monotonic",return_value=100) as clock:
            self.assertFalse(self.snapshots([k])[k]["stale"])
            clock.return_value=104
            self.assertTrue(self.snapshots([k])[k]["stale"])
            clock.return_value=110
            self.assertTrue(self.snapshots([k])[k]["stale"])
            clock.return_value=420
            self.assertEqual(self.snapshots([k])[k]["close"],12.1)

    def test_parallel_snapshots_coalesced(self):
        self.fetch.side_effect=None
        self.fetch.return_value=quote()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda i:tx.cache.get(["sh600519"]),range(5)))
        self.assertTrue(all("sh600519" in r for r in results))
        self.fetch.assert_called_once()


class Throttle(unittest.TestCase):
    def test_quote_and_both_kline_hosts_share_the_same_gate(self):
        from unittest.mock import MagicMock
        calls=[]
        def start(request,timeout):
            calls.append((request.host,time.monotonic()))
            response=MagicMock()
            response.__enter__.return_value.read.return_value=quote() if request.host=="qt.gtimg.cn" else b"{}"
            return response
        with patch.object(tx,"gate",tx.RequestGate()),patch.object(tx,"build_opener") as opener:
            opener.return_value.open.side_effect=start
            with ThreadPoolExecutor(max_workers=3) as pool:
                jobs=[pool.submit(tx.QuoteCache().get,["sh600519"]),
                      pool.submit(feeds.request_json,"https://ifzq.gtimg.cn/appstock/app/kline/mkline"),
                      pool.submit(feeds.request_json,"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get")]
                for job in jobs:
                    job.result()
        self.assertEqual({key for key,_ in calls},{"qt.gtimg.cn","ifzq.gtimg.cn","web.ifzq.gtimg.cn"})
        self.assertTrue(all(b[1]-a[1]>.39 for a,b in zip(calls,calls[1:])),calls)

    def test_parallel_start_spacing(self):
        gate=tx.RequestGate()
        actual=[]
        def send(_):
            with gate.slot():
                actual.append(time.monotonic())
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(send,range(4)))
        self.assertEqual(len(actual),4)
        self.assertTrue(all(y-x>=.395 for x,y in zip(actual,actual[1:])),actual)

    def test_rate_limit_blocks_other_endpoints(self):
        gate=tx.RequestGate()
        with self.assertRaises(HTTPError):
            with gate.slot():
                raise HTTPError("https://qt.gtimg.cn",429,"rate",{"Retry-After":"75"},None)
        self.assertGreater(gate.pause_until-time.monotonic(),74)
        with self.assertRaises(OSError):
            with gate.slot():
                self.fail("request should not run during cooldown")

    def test_host_boundary(self):
        for host in ["qt.gtimg.cn","web.ifzq.gtimg.cn","ifzq.gtimg.cn"]:
            self.assertTrue(tx.matches("https://"+host+"/"))
        self.assertFalse(tx.matches("https://gtimg.cn.example.org"))
        self.assertFalse(tx.matches("https://example.org/gtimg.cn"))
