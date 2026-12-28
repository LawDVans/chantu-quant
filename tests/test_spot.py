"""Offline integration checks for the market switch and research boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json

import app,connectors,feeds
from core import lab
from core.structure import analyze
from market import spot,binance


def record(asset,**kwargs):
    return dict(dict(baseAsset=asset,symbol=asset+"USDT",quoteAsset="USDT",
                     status="TRADING",isSpotTradingAllowed=True),**kwargs)


def frozen():
    bars=feeds.demo()[:1000]
    return bars,dict(period="1m",symbol="BTCUSDT",wire="1m",serverTime=123,
                     gap=None,closedAt=[b.t for b in bars[1:]]+["2025-03-01 16:40:00"],
                     live=dict(start=123,end=456,bar=dict(t="2025-03-01 16:40:00",o=4,l=2,h=5,c=3,v=10)))


class UnifiedMarkets(TestCase):
    def setUp(self):
        folder=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(feeds,"LOCAL",folder))
        self.enterContext(patch.object(connectors,"CONFIG",folder/"blank.json"))
        self.enterContext(patch.object(spot,"_catalog",None))
        self.enterContext(patch.object(spot,"_quotes",None))
        self.http=self.enterContext(patch.object(feeds,"request_json",return_value={
            "symbols":[record("SOL"),record("BTC"),record("ETH"),record("币安人生")]}))

    def test_complete_only_active_usdt_spot(self):
        self.http.return_value["symbols"].extend([record("SOL"),record("HALT",status="BREAK"),
            record("BNB",quoteAsset="USDC"),record("DEF",isSpotTradingAllowed=False)])
        res=app.dispatch("/api/spot/catalog",{})
        self.assertEqual([x["code"] for x in res["items"]],["BTCUSDT","ETHUSDT","SOLUSDT","币安人生USDT"])
        self.assertEqual(app.instruments(["web-币安人生USDT"])["web-币安人生USDT"]["provider"],"binance")
        self.assertEqual(self.http.call_count,1)
        with self.assertRaises(ValueError):
            spot.check("HALTUSDT")
        self.assertFalse(app.instruments(["web-DEFUSDT"]))

    def test_cached_catalog_distinguishes_offline_from_live(self):
        first=spot.listing()
        self.http.side_effect=OSError()
        spot._catalog=None
        later=spot.listing(True)
        self.assertTrue(later["stale"])
        self.assertEqual(first["items"],later["items"])

    def test_quotes_batched_and_read_only(self):
        spot.listing()
        self.http.return_value=[dict(symbol=x,lastPrice=price,openPrice="2",closeTime=1750000000000)
             for x,price in [("SOLUSDT","3"),("BADUSDT","4"),("ETHUSDT","nan")]]
        self.assertEqual(list(spot.quotes()),["web-SOLUSDT"])
        self.assertEqual(spot.quotes()["web-SOLUSDT"]["close"],3)
        self.assertEqual(self.http.call_count,2)

    def test_only_research_pair_may_run_strategy(self):
        with patch.object(binance,"snapshot",return_value=frozen()) as snap:
            for code in ["SOLUSDT","币安人生USDT"]:
                with self.assertRaisesRegex(ValueError,"BTCUSDT"):
                    app.dispatch("/api/analyze",dict(id="web-"+code,strategy={}))
                with self.assertRaises(ValueError):
                    lab.run(dict(symbol=code))
                with self.assertRaises(ValueError):
                    app.dispatch("/api/lab/periods",dict(action="recent",symbol=code))
            snap.assert_not_called()
            for code in binance.SYMBOLS:
                req=dict(id="web-"+code,period="1m")
                data=app.dispatch("/api/analyze",req)
                self.assertTrue(data["calibrated"])
                r=app.dispatch("/api/analyze",dict(req,revision=data["revision"],strategy={}))
                self.assertEqual(len(r["curve"]),len(data["bars"]))
                with self.assertRaisesRegex(ValueError,"已更新"):
                    app.dispatch("/api/analyze",dict(req,revision="old",strategy={}))

    def test_live_not_in_signals_and_old_preferences_ignored(self):
        bars,meta=frozen()
        with patch.object(binance,"snapshot",return_value=(bars,meta)):
            req=dict(id="web-BTCUSDT",period="1m")
            d=app.dispatch("/api/analyze",dict(req,rules={"mode":"fast"}))
            meta["live"]["bar"]["c"]=4.5
            b=app.dispatch("/api/analyze",req)
            self.assertEqual(d["revision"],b["revision"])
            self.assertEqual(d["bars"][-1]["t"],bars[-1].t)
            self.assertEqual(d["signals"],b["signals"])
            self.assertTrue(all(s["confirmed"]==meta["closedAt"][s["at"]] for s in b["signals"]))
            self.assertEqual(d["layers"],analyze(bars,calibrated=True)["layers"])

    def test_no_symbol_spoof_in_files_or_demo(self):
        for item in [dict(provider="file",code="BTCUSDT"),dict(provider="yahoo",code="ETHUSDT")]:
            with self.assertRaisesRegex(ValueError,"仅开放"):
                app.compute(dict(item,base="1m"),dict(strategy={}))
        with self.assertRaisesRegex(ValueError,"仅开放"):
            app.dispatch("/api/analyze",dict(id="demo",strategy={}))

    def test_stock_routing_and_no_old_quotes_when_switched(self):
        stock=dict(id="ash-600519.SH",name="测试",code="600519.SH",market="A股",provider="hithink",
                   base="1d",n=3,close=14,prior=12,source="同花顺 · 本地")
        with patch.object(app.ashare,"manifest",return_value=({}, {stock["id"]:stock})):
            def stocks():
                return [i for i in app.dispatch("/api/list",{}) if i["market"]=="A股"]
            self.assertEqual([s["provider"] for s in stocks()],["hithink"])
            cfg={"A股":dict(source="tencent",url="https://example.invalid",api_key="private")}
            connectors.CONFIG.write_text(json.dumps(cfg),encoding="utf8")
            self.assertEqual(stocks()[0]["code"],"SH600519")
            self.assertFalse(connectors.settings())
            self.assertNotIn("close",stocks()[0])
            cfg["A股"]["source"]="custom"
            connectors.CONFIG.write_text(json.dumps(cfg),encoding="utf8")
            self.assertNotIn("private",json.dumps(stocks()))
            with patch.object(connectors,"load_bars",return_value=(feeds.demo()[570:690],"配置接口")) as load:
                d=app.dispatch("/api/analyze",dict(id=stock["id"],period="1m"))
                self.assertEqual(load.call_args.args[1:],("600519.SH","1m","A股"))
                self.assertTrue(d["calibrated"])
            with self.assertRaisesRegex(ValueError,"BTCUSDT"):
                app.dispatch("/api/analyze",dict(id=stock["id"],strategy={}))

    def test_missing_custom_config_must_not_fall_back(self):
        connectors.CONFIG.write_text(json.dumps({"A股":{"source":"custom"}}),encoding="utf8")
        with self.assertRaisesRegex(ValueError,"url"):
            connectors.ashare_source()
        self.assertFalse(any(i["market"]=="A股" for i in app.dispatch("/api/list",{})))
        self.assertEqual(app.dispatch("/api/spot/catalog",{})["items"][0]["code"],"BTCUSDT")

    def test_automatic_source_and_suffixes(self):
        self.assertEqual(connectors.cn_symbol("600519.SH"),"sh600519")
        for code in ("SH600519","600519.SH","920002.BJ"):
            request=connectors._endpoint({"url":"https://test.invalid/{code}"},code,"1m","A股")
            self.assertEqual(request.full_url.split("/")[-1],"920002" if "BJ" in code else "600519")
        self.assertEqual(connectors.ashare_source(),"auto")
        connectors.CONFIG.write_text(json.dumps({"A股":{"url":"https://test.invalid"}}),encoding="utf8")
        self.assertEqual(connectors.ashare_source(),"custom")
