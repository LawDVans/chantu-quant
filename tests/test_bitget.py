"""Public quote tests. No account, external requests, or user configuration."""
from datetime import datetime
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs

import app,bitget,feeds

def ms(t):
    return int(datetime.fromisoformat(t).replace(tzinfo=feeds.BEIJING).timestamp()*1000)

def candle(n):
    return (n,n+3,n-1,n+1,.25)

class Bitget(unittest.TestCase):
    def setUp(self):
        self.item=dict(provider="bitget-spot",id="web-bitget-spot-BTCUSDT",
                       code="BTCUSDT",base="1m",market="数字货币")
        self.get=self.enterContext(patch.object(feeds,"request_json"))
        bitget.older.cache_clear()
        self.addCleanup(bitget.older.cache_clear)

    def test_symbol(self):
        self.assertEqual(bitget.symbol(" btc/usdt "),"BTCUSDT")
        for code in ["https://x.com","a?key=10","ETH USDT",""]:
            with self.assertRaises(ValueError):
                bitget.symbol(code)

    def test_public_route_and_isolated_preview(self):
        t=ms("2026-08-03 09:52")
        rows=[[t-i*60000,*candle(10+i)] for i in range(44)]
        self.get.return_value={"requestTime":t+1300,"data":rows,"code":"00000"}
        with patch("connectors.settings",side_effect=AssertionError("private config read")):
            d=app.compute(self.item,{})
            self.assertEqual(len(d["bars"]),43)
            self.assertEqual(d["bars"][-1]["t"],"2026-08-03 09:51:00")
            self.assertEqual(d["live"]["bar"]["t"],"2026-08-03 09:52:00")
            rows[0]=[t,*candle(99)]
            r=app.compute(self.item,dict(strategy={},revision=d["revision"]))
            self.assertEqual(len(r["curve"]),43)
            rows[1]=[t-60000,*candle(12)]
            with self.assertRaisesRegex(ValueError,"刷新"):
                app.compute(self.item,dict(strategy={},revision=d["revision"]))
        url=urlsplit(self.get.call_args.args[0])
        self.assertEqual((url.scheme,url.netloc,url.path),("https","api.bitget.com","/api/v3/market/candles"))
        self.assertEqual(set(parse_qs(url.query)),{"category","symbol","interval","limit"})

    def test_contract_2h_does_not_count_volume_twice(self):
        t=ms("2026-11-06 13:00")
        self.get.return_value=dict(code="00000",requestTime=t+1000,
            data=[[t-i*3600000,*candle(10+i)] for i in range(8)])
        live={}
        closed,_=bitget.load(dict(self.item,provider="bitget-usdt"),"2h",live)
        self.assertEqual(len(closed),3)
        self.assertEqual((live["instType"],live["interval"]),("usdt-futures","1H"))
        self.assertEqual((live["bar"]["v"],live["prefix"][-1]),(.5,.25))
        self.assertEqual(live["bar"]["t"],"2026-11-06 12:00:00")
        self.assertEqual(closed[-1].t,"2026-11-06 10:00:00")

    def test_annual_combines_complete_months(self):
        edge=ms("2026-03-02")
        months={ms(f"{year}-{month:02d}-01"):candle(month+5) for year in (2023,2024,2025,2026)
                for month in range(1,13) if year<2026 or month<3}
        months.pop(ms("2023-01-01"))
        self.get.return_value=dict(code="00000",requestTime=edge+1,
            data=[[edge-bitget.DAY,*candle(10)],[edge,*candle(12)]])
        live={}
        with patch.object(bitget,"older",return_value=months):
            bars,_=bitget.load(self.item,"1y",live)
        self.assertEqual([x.t for x in bars],["2024-01-01","2025-01-01"])
        self.assertEqual(live["bar"]["t"],"2026-01-01")
        self.assertEqual(live["bar"]["v"],1.)

    def test_calendar_boundaries(self):
        t=ms("2026-12-27 20:10:12")
        for period,day in [("1w","2026-12-21"),("1mo","2026-12-01"),("3mo","2026-10-01"),("1y","2026-01-01")]:
            self.assertEqual(bitget.start(t,period),ms(day))
        self.assertEqual({bitget.wire(p) for p in feeds.PERIODS},set(bitget.INTERVAL))

    def test_bad_or_stale_data(self):
        t=ms("2026-12-27 13:30")
        self.get.return_value=dict(code="00000",requestTime=t,data=[[t-60000,*candle(10)]])
        with self.assertRaisesRegex(ValueError,"时间未对齐"):
            bitget.quote(self.item,"1m")
        self.get.return_value["data"]=[[t,1,3,2,4,1]]
        with self.assertRaisesRegex(ValueError,"字段异常"):
            bitget.quote(self.item,"1m")

if __name__=="__main__":
    unittest.main()
