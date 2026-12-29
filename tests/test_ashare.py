"""Offline checks. No actual credentials, market data, or network requests."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from contextlib import closing

import app,ashare,feeds,hithink as ht,connectors

class AShares(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.enterContext(patch.object(feeds,"LOCAL",self.tmp))
        self.enterContext(patch.object(connectors,"CONFIG",self.tmp/"config.json"))
        self.enterContext(patch.dict(os.environ,{"HITHINK_FINANCE_API_KEY":""}))
        self.enterContext(patch.object(ht,"request",side_effect=AssertionError("network disabled")))
        self.code="600519.SH"
        self.key="ash-"+self.code

    def database(self):
        with closing(sqlite3.connect(ashare.path())) as db:
            db.executescript("create table bars(code text,data blob);create table info(value text)")
            rows=[[1704038400000+i*86400000,10,12,9,10+i,1000,10000] for i in range(3)]
            db.execute("insert into bars values(?,?)",(self.code,ashare.packed(rows)))
            db.execute("insert into info values(?)",(json.dumps({"stocks":{self.code:
                dict(name="测试",n=3,listed=None,last="2024-01-03",close=12,prior=11)}}),))
            db.commit()

    def test_local_prices_without_auth(self):
        connectors.CONFIG.write_text(json.dumps({"A股":{"source":"hithink"}}),encoding="utf8")
        self.database()
        self.assertFalse(ht.configured())
        result=app.dispatch("/api/analyze",{"id":self.key})
        self.assertEqual(result["bars"][-1]["t"],"2024-01-03")
        self.assertIn("未复权",result["note"])
        self.assertEqual(app.dispatch("/api/scan",dict(ids=[self.key],
            filter=dict(age=10,level=0,group="1",side="")))[0]["total"],3)
        with self.assertRaisesRegex(ValueError,"日线"):
            app.dispatch("/api/analyze",{"id":self.key,"period":"1m"})

    def test_secret_is_not_an_api_field(self):
        (self.tmp/ht.KEYFILE).write_text("test-key-123\n",encoding="utf-8-sig")
        self.assertTrue(ht.configured())
        self.assertNotIn("test-key",json.dumps(ashare.status()))
        with patch.dict(os.environ,HITHINK_FINANCE_API_KEY="from-env"):
            self.assertEqual(ht.secret(),"from-env")

    def test_directory_ashare_only(self):
        rows=[dict(thscode=code,name=code) for code in ["000001.SZ","600519.SH","920002.BJ","00001.HK"]]
        rows.append(dict(thscode="000001.SH",asset_type="a-share-index"))
        ht.request.side_effect=None
        ht.request.return_value=dict(item=rows)
        self.assertEqual(set(ht.directory()),{"000001.SZ","600519.SH","920002.BJ"})
        ht.request.assert_called_once_with("meta/tickers/list",asset_type="a-share",limit=1000,offset=0)

    def test_unsafe_query_and_wrong_market(self):
        self.assertEqual(ht.symbol("sz000001"),"000001.SZ")
        for bad in ("AAPL","00700.HK","600519.SH&x=1","600519.SH/"):
            with self.assertRaises(ValueError):
                ht.lookup("quote",bad)
        with self.assertRaises(ValueError):
            ht.lookup("https://example.org",self.code)
        ht.request.assert_not_called()

    def test_adjusted_prices_and_cutoff(self):
        ht.request.side_effect=None
        ht.request.return_value=dict(item=[dict(date_ms=t,open_price=3,high_price=4,low_price=1,close_price=2,volume=12)
            for t in [1704211200000,1704124800000,1704038400000]])
        with patch.object(ht,"cutoff",return_value="2024-01-02"):
            self.assertEqual([r.t for r in ht.history(self.code)],["2024-01-01","2024-01-02"])
        self.assertEqual(ht.request.call_args.kwargs["adjust"],"forward")

    def test_download_no_api_header_or_link_in_errors(self):
        ht.request.side_effect=None
        ht.request.return_value={"presigned_url":"https://example.org/file?signed=private"}
        opener=Mock()
        opener.open.side_effect=OSError("signed=private")
        with patch.object(ht,"build_opener",return_value=opener),patch.object(ht.time,"sleep"):
            with self.assertRaises(ValueError) as ctx:
                ht.download("daily-k",self.tmp/"test",lambda _:None)
            self.assertNotIn("private",str(ctx.exception))
            self.assertEqual(opener.open.call_args.args[0].header_items(),[])

    def test_session_survives_incomplete_update(self):
        self.database()
        with self.assertRaises(ValueError):
            ashare.ingest(self.tmp,{})
        self.assertEqual(len(ashare.prices(self.code)),3)

    def test_facts_never_change_prices(self):
        self.database()
        before=ashare.prices(self.code)
        ht.request.side_effect=[dict(total=1,item=[dict(thscode=self.code,last_price=900)]),
                                dict(item=[dict(thscode=self.code,pe_ttm=8)])]
        with patch.object(ashare.time,"sleep"):
            self.assertEqual(ashare.refresh_facts()["prices"],1)
        self.assertEqual(ashare.facts()["item"][0]["pe_ttm"],8)
        self.assertEqual(ashare.prices(self.code),before)

if __name__=="__main__":
    unittest.main()
