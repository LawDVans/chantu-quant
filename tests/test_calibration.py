"""Causal, offline fixtures for the revised pen, yellow observations and clock labels."""
from datetime import datetime,timedelta
from unittest import TestCase
from unittest.mock import patch

import feeds
from core.dynamics import changes
from core.labels import attach,period_name
from core.periods import project,prepare,draw
from core.structure import Layer,RESET,analyze
from engine import Bar,Point,fractals,macd
from strategies.timeframe import evaluate,group
from studies.adjacent import build
from studies.verify_calibration import inspect


def quarter(values,minute=0):
    dt=datetime(2024,1,1,0,minute)
    return [Bar((dt+timedelta(minutes=15*i)).isoformat(' '),v,v+1,v-1,v) for i,v in enumerate(values)]


def pullback(end,side=1,extra=None,reset=False):
    prices=([10,18] if side>0 else [18,10])+[end]+([] if extra is None else [extra])
    bars=[Bar(str(i),p,p,p,p) for i,p in enumerate(prices)]
    layer=Layer(0,bars,macd(bars),calibrated=True)
    layer.feed(Point(0,prices[0],-side,0))
    layer.mark[0]={"1"}
    layer.feed(Point(1,prices[1],side,1,note=RESET if reset else ""))
    layer.feed(Point(2,end,-side,len(bars)-1))
    return layer


class Calibration(TestCase):
    def test_low_second_buy_is_drawing_only(self):
        l=pullback(9)
        self.assertEqual(len(l.weakBuys),1)
        s=l.weakBuys[0]
        self.assertEqual((s["kind"],s["price"],s["retest"]["anchor"]),("2",9,10))
        self.assertTrue(s["displayOnly"] and s["weak"])
        self.assertFalse(l.signals)
        self.assertNotIn(2,l.mark)
        self.assertEqual(l.review[0]["why"],"低于一买·黄色标注")

    def test_same_and_higher_are_red_when_held(self):
        for end in (10,11):
            l=pullback(end)
            self.assertEqual(l.weakBuys,[])
            self.assertEqual(l.signals[0]["kind"],"2")
            self.assertIn("2",l.mark[2])

    def test_lower_wick_after_higher_endpoint_not_yellow(self):
        l=pullback(11,extra=9)
        self.assertFalse(l.signals or l.weakBuys)
        self.assertEqual(l.review[0]["why"],"确认前失守")

    def test_never_color_sellers_or_bridge_missing_child(self):
        self.assertFalse(pullback(19,side=-1).weakBuys)
        self.assertEqual(pullback(17,side=-1).signals[0]["side"],-1)
        self.assertFalse(pullback(9,reset=True).weakBuys)

    def test_right_bar_closes_before_fourth_and_survives_inclusion(self):
        bars=[Bar(str(i),h,h,l,l) for i,(h,l) in enumerate([(4,2),(6,4),(5,3),(4,3),(7,2),(8,5)])]
        self.assertFalse(fractals(bars[:2],right_close=True)[1])
        self.assertFalse(fractals(bars[:3])[1])
        point=fractals(bars[:3],right_close=True)[1][0]
        self.assertEqual((point.at,point.i,point.k),(2,1,1))
        for n in range(4,len(bars)+1):
            self.assertEqual(fractals(bars[:n],right_close=True)[1][0],point)

    def test_revised_stroke_separation(self):
        def locked(i,k,rev=True):
            low=Point(1,1,-1,2,1,2,1)
            top=Point(i,8,1,i+1,k,8,7)
            return list(changes([low,top],revised=rev))[-1][1]
        self.assertIsNone(locked(4,4))
        self.assertIsNone(locked(5,3))
        self.assertIsNone(locked(5,4,False))
        self.assertEqual(locked(5,4).at,6)

    def test_pending_departure_rejoins_before_calling_trend(self):
        bars=[Bar(str(i),p,p,p,p) for i,p in enumerate([10,16,12,15,13,22,17,20,18,21,14,24])]
        layer=Layer(0,bars,macd(bars),calibrated=True)
        for i,b in enumerate(bars[:-1]):
            layer.feed(Point(i,b.c,(-1)**(i+1),i,i))
        # In a rising pair of centers, a pending downside excursion overlaps
        # the previous fluctuation range before the next high can be assessed.
        self.assertIsNotNone(layer.z)
        self.assertEqual(layer.z["pending"],10)
        self.assertEqual(layer.z["trend"],1)
        with patch("core.structure.compare",return_value={"slow":True}):
            layer.feed(Point(11,24,1,11,11))
        self.assertTrue(layer.divs and not layer.divs[-1]["force"]["trend"])
        self.assertFalse(any(s["kind"]=="1" for s in layer.signals))

    def test_recompute_on_prefix(self):
        bars=feeds.demo()[:1900]
        full=analyze(bars,calibrated=True)
        for size in (100,520,1127,1800):
            prefix=analyze(bars[:size],calibrated=True)
            for name in ("signals","weakBuys","review","promotions","divs","events"):
                self.assertEqual(prefix[name],[s for s in full[name] if s["at"]<size])
        for layer in build(bars,"calibrated"):
            inspect(layer)


class PeriodLabels(TestCase):
    def test_same_price_and_class_no_early_merge(self):
        base=dict(kind="2",side=1,price=100,turn="10:00",pivot="10:15",confirmed="11:00",source="15分钟")
        later=dict(base,source="1小时",confirmed="12:00")
        first,second,*other=attach([base,later]+[dict(later,**kw) for kw in [
            dict(price=99),dict(pivot="10:30"),dict(side=-1),dict(weak=True),dict(kind="3"),dict(ambiguous=True)]])
        self.assertEqual(len(first["peers"]),2)
        self.assertFalse(first["multiAtClose"])
        self.assertTrue(second["multiAtClose"])
        self.assertTrue(all(not s["peers"] for s in other))

    def test_aggregates_discard_partial_buckets(self):
        base=quarter([10,14,13,15,14,12,13,14,11],15)
        series,offset,step=group(base,60)
        self.assertEqual((len(series),offset,step),(1,3,4))
        s=project(base,series,offset,step,dict(i=0,at=0,side=1,price=11))
        self.assertEqual((s["rawI"],s["rawAt"],s["source"]),(5,6,"1小时"))
        self.assertEqual(s["confirmed"],base[7].t)
        self.assertFalse(s["ambiguous"])

    def test_duplicate_extreme_and_nonexistent_price(self):
        series=quarter([10,11,10,12])
        candles,offset,step=group(series,60)
        s=project(series,candles,offset,step,dict(i=0,at=0,side=1,price=9))
        self.assertTrue(s["ambiguous"])
        with self.assertRaises(ValueError):
            project(series,candles,offset,step,dict(i=0,at=0,side=1,price=8))

    def test_history_clock_and_missing_quarter(self):
        base=quarter([10]*20)
        self.assertEqual(evaluate(base)["hours"],5)
        with self.assertRaises(ValueError):
            evaluate(base[:3]+base[4:])
        frames,items=prepare(base)
        self.assertEqual(draw(frames,items,0,None)["minutes"],15)
        self.assertEqual(len(draw(frames,items,60,None)["bars"]),5)
        self.assertEqual([period_name(p) for p in ["15m","60m","4h","1mo"]],["15分钟","1小时","4小时","月线"])

    def test_zoom_rare_observations(self):
        bars=quarter([10]*1900)
        frames,_=prepare(bars)
        items=[dict(i=30,at=40,rawI=30,rawAt=40,minutes=15,label="二买",weak=True,pivot=bars[30].t)]
        self.assertFalse(draw(frames,items,0,None)["weakBuys"])
        self.assertEqual(len(draw(frames,items,0,None,"黄色二买")["weakBuys"]),1)

    def test_previous_page_keeps_overlapping_history(self):
        bars=quarter([10]*4250)
        frames,items=prepare(bars)
        last=draw(frames,items,0,None)
        prior=draw(frames,items,0,last["earlier"])
        self.assertEqual(last["bars"][:750],prior["bars"][-750:])
        self.assertEqual(draw(frames,items,0,prior["later"])["bars"],last["bars"])
