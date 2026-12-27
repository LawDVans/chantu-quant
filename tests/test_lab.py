"""Offline invariants for the stroke-based research model and public spot adapter."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import engine
import feeds
from core.dynamics import changes, compare
from core.structure import Layer, analyze
from market import binance as m
from strategies.compare import simulate,experiments
from studies.crypto import audit


def make(values):
    return [engine.Bar(str(i),p,p,p,p,5) for i,p in enumerate(values)]


def feed(values,sign=-1,wick=None):
    bars=make(values)
    if wick:
        bars[wick[0]]=wick[1]
    layer=Layer(0,bars,engine.macd(bars))
    for j,p in enumerate(values):
        layer.feed(engine.Point(j,p,sign*(-1)**j,j,j))
    return layer


class StructureTests(TestCase):
    def test_strokes_match_strict_baseline(self):
        _,fx=engine.fractals(feeds.demo())
        updates=list(changes(fx))
        frozen=[p for _,p in updates if p]
        self.assertEqual((frozen,updates[-1][0]),engine.strokes(fx))

    def test_three_same_level_legs_and_no_automatic_promotion(self):
        l=feed([10,16,12,15,11,15,12,15,11,16,12,14])
        self.assertEqual(len(l.zones),1)
        self.assertEqual((l.z['zd'],l.z['zg']),(12,15))
        self.assertEqual(l.up,[])
        self.assertFalse(any(s['kind']=='3' for s in l.signals))

    def test_retest_on_upper_and_lower_boundary(self):
        for sign in (1,-1):
            vals=[100+sign*v for v in (10,16,12,15,13,20,15)]
            l=feed(vals,-sign)
            self.assertTrue(any(s['kind']=='3' and s["side"]==sign for s in l.signals))
            self.assertEqual(l.zones[0]['brokenAt'],6)
            self.assertEqual(l.up[0].at,6)
            vals[-1]-=.1*sign
            self.assertFalse(any(s['kind']=='3' for s in feed(vals,-sign).signals))

    def test_strict_second_including_wicks_and_equal(self):
        for side in (1,-1):
            for equal,breach,wick in [(True,False,False),(False,True,False),(False,False,True),(False,False,False)]:
                prices=[100+side*v for v in [10,20,10 if equal else 9 if breach else 11,19,12]]
                bars=make(prices)
                if wick:
                    bars[2]=engine.Bar('2',prices[2],max(prices[2],100+side*9),
                                       min(prices[2],100+side*9),prices[2])
                layer=Layer(0,bars,engine.macd(bars))
                layer.mark[0]={'1'}
                for j,p in enumerate(prices):
                    layer.feed(engine.Point(j,p,-side*(-1)**j,j,j))
                self.assertEqual([s["i"] for s in layer.signals if s["kind"]=="2"],
                                 [] if breach or wick else [2])

    def test_macd_alone_cannot_classify(self):
        prices=[10,12,11,16,12]
        bars=make(prices)
        pts=[engine.Point(i,p,(-1)**(i+1),i) for i,p in enumerate(prices[:4])]
        force=compare(bars,[(0,0,v) for v in [0,10,0,1,0]],*pts,4)
        self.assertTrue(force["macdWeak"])
        self.assertFalse(force["slow"])

    def test_causal_recalculation_and_hierarchy(self):
        bars=feeds.demo()[:1800]
        result=analyze(bars)
        self.assertTrue(result["warnings"])
        self.assertTrue(result["layers"][1])
        self.assertGreater(audit(bars,result,range(15,len(bars),43)),8)
        for child,parent in zip(result['layers'],result['layers'][1:]):
            for p in parent:
                self.assertEqual(child[p['k']]['i'],p['i'])
                self.assertLessEqual(child[p['k']]['at'],p['at'])
            for a,b in zip(parent,parent[1:]):
                self.assertTrue(a["i"]<b["i"] and a["at"]<b["at"] and a["d"]!=b["d"])
        for s in result['signals']:
            for key in ('parentAt','jointAt'):
                if s.get(key) is not None:
                    self.assertLessEqual(s[key],s['at'])

    def test_no_segment_dependency(self):
        with patch("engine.segments",side_effect=AssertionError):
            analyze(feeds.demo()[:110])


class SimTests(TestCase):
    def test_next_open_both_sides_costs_and_mark(self):
        bars=[dict(o=v,c=v,t=str(i)) for i,v in enumerate([2,3,8,4,10,20])]
        buys={1:dict(label="一买",i=0),4:dict(label="二买",i=3)}
        sells={3:dict(label="一卖")}
        row=simulate(bars,buys,sells,10,20)
        self.assertEqual(row["count"],1)
        self.assertEqual(row["win"],1)
        self.assertEqual(row["position"]["start"],"5")
        self.assertAlmostEqual(row["total"]+1,10*.998*.999/8/(1.002*1.001)**2)
        self.assertIsNone(simulate(bars,{5:buys[1]},sells)["total"])

    def test_warning_does_not_know_its_outcome(self):
        d=dict(bars=[dict(o=v,c=v,t=str(i)) for i,v in enumerate([90,95,110,100])],
               signals=[],warnings=[dict(label="底预警",side=1,i=0,at=1,trend=True,status="撤销")],reference=[])
        result=experiments(d)
        self.assertIsNotNone(result[1]["position"])
        d["warnings"][0]["status"]="确认"
        self.assertEqual(result,experiments(d))
        self.assertIsNone(result[-1]["position"])


class BinanceTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        local=patch.object(feeds,"LOCAL",Path(temp.name))
        local.start()
        self.addCleanup(local.stop)
        self.t=1700000040000
        self.rows=[[self.t+i*60000,"1","3","1","2","1",self.t+(i+1)*60000-1] for i in range(6)]

    def test_live_never_cached_and_pinned_start(self):
        def calls(url):
            if url.endswith("time"):
                return dict(serverTime=self.t+5*60000)
            self.assertIn("timeZone=8",url)
            return self.rows
        with patch("feeds.request_json",side_effect=calls):
            bars,meta=m.snapshot("BTCUSDT","1m",1000)
            self.assertEqual(len(bars),5)
            self.assertEqual(meta["live"]["start"],self.rows[-1][0])
        with patch("feeds.request_json",side_effect=AssertionError):
            bars2,offline=m.snapshot("BTCUSDT","1m",1000,self.t+60000,True)
            self.assertIsNone(offline["live"])
            self.assertEqual(bars[1:],bars2)

    def test_cache_gap_is_not_filled_with_fiction(self):
        rows=[m.parse(r) for r in self.rows]
        with patch.object(m,"closed_history",return_value=(rows[:2]+rows[3:],None,None)):
            bars,info=m.snapshot('ETHUSDT','1m',1000,offline=True)
            self.assertEqual(info['gap'],bars[0].t)
            self.assertEqual(len(bars),3)

    def test_pagination_uses_past_only(self):
        rows=[m.parse(r) for r in self.rows]
        with patch.object(m,"request",side_effect=[rows[3:],rows[:3]]) as req:
            bars,live,gap=m.closed_history("BTCUSDT","1m",5,rows[-1][0],0,False)
            self.assertEqual(req.call_args.kwargs["endTime"],rows[3][0]-1)
            self.assertEqual(bars,rows[:-1])
            self.assertIsNone(gap)

    def test_bad_symbol_price_and_unordered_rows(self):
        for code in ("DOGEUSDT","", "BTCUSDT&foo"):
            with self.assertRaises(ValueError):
                m.snapshot(code,"1m")
        with self.assertRaises(ValueError):
            m.parse([999,1,2,1,"nan",1,1999])
        with patch("feeds.request_json",return_value=self.rows[::-1]),self.assertRaises(ValueError):
            m.request("BTCUSDT","1m",10)

    def test_partial_calendar_group_not_promoted(self):
        import datetime
        def ms(month):
            return int(datetime.datetime(2025,month,1,tzinfo=m.TZ).timestamp()*1000)
        rows=[(ms(i),ms(i+1)-1,10,20,9,13,1) for i in range(2,9)]
        closed,live=m.calendar(rows[:-1],rows[-1],"3mo")
        self.assertEqual(len(closed),1)
        self.assertEqual(closed[0][0],ms(4))
        self.assertEqual(live[-1],2)

    def test_fixed_report_roundtrip_is_offline(self):
        from core import lab
        from hashlib import sha256
        from dataclasses import asdict
        import json
        bars=[engine.Bar(m.stamp(int(r[0])),1,3,1,2,1) for r in self.rows]
        digest=sha256(repr(bars).encode()).hexdigest()
        folder=feeds.LOCAL/"crypto-samples"
        folder.mkdir()
        sample=folder/(digest+".json")
        sample.write_text(json.dumps([asdict(b) for b in bars]),encoding="utf8")
        last=m.stamp(self.rows[-1][6]+1)
        f={"BTCUSDT/1m":dict(sample=digest,gap=None,until=last)}
        (folder/"index.json").write_text(json.dumps(f),encoding="utf8")
        with patch("feeds.request_json",side_effect=AssertionError):
            result=lab.run(dict(symbol="BTCUSDT",period="1m",frozen=True))
            self.assertEqual(result["meta"]["closedAt"][-1],last)
            self.assertIsNone(result["meta"]["live"])
            self.assertEqual(len(result["strategies"]),9)
            sample.write_text("[]",encoding="utf8")
            with self.assertRaises(ValueError):
                lab.frozen("BTCUSDT","1m")

    def test_live_preview_is_independent_of_revision_and_trades(self):
        from core import lab
        bars=feeds.demo()[:400]
        with patch.object(lab,"snapshot",side_effect=[(bars,dict(symbol="BTCUSDT",period="60m",live=price))
                                                      for price in (100,200)]):
            a,b=lab.run({}),lab.run({})
            self.assertEqual(a["revision"],b["revision"])
            self.assertEqual(a["strategies"],b["strategies"])
            self.assertEqual(a["signals"],b["signals"])
