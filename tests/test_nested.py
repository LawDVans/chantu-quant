from dataclasses import asdict,replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from engine import Bar,Point
from core.nested import STYLES,classify,divergence,same_parent
from market import nested
from strategies.nested import study,release_entries
from studies.nested_report import precision,totals
from studies.recursive_second import decide,streams


def fixture():
    bars=[Bar(str(i),92,95,90,93) for i in range(13)]
    bars[2]=Bar("2",85,86,80,84)
    bars[4]=Bar("4",94,96,93,95)
    bars[6]=Bar("6",93,95,88,91)
    bars[8]=Bar("8",90,92,88,89)
    pts=[Point(0,100,1,1),Point(2,80,-1,3),Point(4,96,1,5),Point(8,88,-1,10)]
    one=dict(at=3,kind="1",side=1,level=1,i=2)
    two=dict(at=10,kind="2",side=1,level=1,i=8,price=88,retest={"first":2},label="二买")
    high=SimpleNamespace(points=pts,signals=[one,two])
    low=SimpleNamespace(divs=[dict(side=1,at=7,i=6,price=88,entering=4,label="盘整背驰"),
                              dict(side=-1,at=11,label="顶背驰")])
    return bars,low,high


def series(bars,high):
    return dict(bars=[asdict(b) for b in bars],layers=[[asdict(p) for p in high.points]],
                signals=[dict(s,level=0) for s in high.signals],warnings=[dict(side=-1,at=11,label="顶预警")])


def row(data,key,group="rows"):
    return next(d for d in data[group] if d["rule"]==key)


class NestedTests(TestCase):
    def test_speed_and_depth_equality_and_future_low(self):
        bars,_,h=fixture()
        data=series(bars,h)
        prices=data["bars"]
        points=data["layers"][0]
        prices[11]["l"]=79
        s=classify(points,1,prices,10)
        self.assertEqual((s["speed"],s["depth"],s["style"]),(1,.5,STYLES[0]))
        prices[10]["l"]=87
        self.assertEqual(classify(points,1,prices,10)["style"],STYLES[1])
        points[0]["p"]=110
        self.assertEqual(classify(points,1,prices,10)["style"],STYLES[3])
        prices[10]["l"]=89
        self.assertEqual(classify(points,1,prices,10)["style"],STYLES[2])

    def test_minute_aggregation_checks_all_prices(self):
        bars,_,_=fixture()
        expected=[dict(o=92,h=95,l=80,c=84,t="0")]
        self.assertTrue(same_parent(bars[:3],expected,3))
        for key in "ohlc":
            self.assertFalse(same_parent(bars[:3],[dict(expected[0],**{key:0})],3))
        self.assertFalse(same_parent(bars[:2],expected,3))

    def test_child_context_and_reversal(self):
        pts=[Point(j,p,1 if j%2==0 else -1,j+1) for j,p in enumerate([120,96,108,98,104,90])]
        bars,_,_=fixture()
        with patch("core.nested.compare",return_value={"slow":True,"reverse":.12}) as force:
            self.assertIsNotNone(divergence(pts,bars,[]))
            self.assertIsNone(divergence(pts[:-1]+[replace(pts[-1],p=97)],bars,[]))
            self.assertIsNone(divergence(pts[:-1],bars,[]))
            force.return_value={"slow":True,"reverse":.119}
            self.assertIsNone(divergence(pts,bars,[]))
            force.return_value={"slow":False,"reverse":.5}
            self.assertIsNone(divergence(pts,bars,[]))

    def test_missing_evidence_never_fills_with_formal(self):
        bars,_,high=fixture()
        data=series(bars,high)
        r=study(data,"BTCUSDT","15m","end",reader=lambda *a:[])
        self.assertEqual((r["missing"],r["available"]),(1,False))
        self.assertNotIn("early",r)
        self.assertEqual(row(r,"formal")["count"],1)
        daily=study(data,"BTCUSDT","1d","end")
        self.assertFalse(daily["available"])
        self.assertEqual(daily["rows"],r["rows"])

    def test_early_loss_of_anchor_is_retained(self):
        bars,_,h=fixture()
        bars[9]=replace(bars[9],l=79)
        h.signals.pop()
        def signal(*args):
            return {"locked":dict(at=7,i=6,price=88)}
        with patch("strategies.nested.same_parent",return_value=True),patch("strategies.nested.detect",side_effect=signal):
            r=study(series(bars,h),"BTCUSDT","15m","end",reader=lambda *a:[])
        s=next(a for a in r["alerts"] if a["rule"]=="locked")
        self.assertEqual((s["state"],s["resolved"]),("跌破一买",9))
        self.assertEqual(row(r,"locked","early")["trades"][0]["start"],"8")
        self.assertEqual(row(r,"formal")["raw"],0)

    def test_conflict_can_only_release_before_invalidation(self):
        buys={1:dict(at=1,price=88)}
        sells={1:dict(price=100)}
        points=[dict(at=1),dict(at=4)]
        bars=[dict(l=88,c=100) for i in range(5)]
        bars[3]["c"]=101
        def get():
            return release_entries(buys,sells,bars,points)
        self.assertEqual(get()[3]["original"],1)
        bars[2]["l"]=87
        self.assertFalse(get())
        bars[2]["l"]=89
        sells[3]=dict(price=103)
        self.assertFalse(get())
        sells.pop(3)
        points[1]["at"]=3
        self.assertFalse(get())

    def test_cache_never_substitutes_a_different_minute(self):
        with TemporaryDirectory() as tmp,patch.object(nested.feeds,"LOCAL",Path(tmp)):
            args=("ETHUSDT","2024-01-01 00:00:00","2024-01-01 00:02:00")
            t=nested.ms(args[1])
            with patch.object(nested,"request") as req:
                self.assertEqual(nested.candles(*args),[])
                req.assert_not_called()
                req.return_value=[(t+60000,t+119999,1,2,1,2,5)]
                with self.assertRaises(ValueError):
                    nested.candles(*args,True)
                req.return_value=[(i,i+59999,1,2,1,2,5) for i in (t,t+60000)]
                self.assertEqual(len(nested.candles(*args,True)),2)
                req.reset_mock()
                self.assertEqual(len(nested.candles(*args)),2)
                req.assert_not_called()


class RecursiveTests(TestCase):
    def test_entry_timing_and_prior_flag(self):
        result=decide(*fixture())
        self.assertTrue(result["cases"][0]["prior"])
        self.assertEqual(row(result,"other")["raw"],0)
        self.assertEqual(row(result,"after")["trades"][0]["start"],"11")
        self.assertEqual(row(result,"lower")["trades"][0]["start"],"8")
        self.assertEqual(row(result,"range")["trades"],row(result,"lower")["trades"])
        self.assertEqual(row(result,"trend")["count"],0)
        self.assertEqual(result["alerts"][0]["lead"],3)
        self.assertEqual(totals([result],"rows","formal")[:3],[1,0,1])

    def test_no_alert_from_outside_retest_or_same_bar(self):
        for fields in (dict(entering=3),dict(at=10),dict(price=89)):
            bars,low,h=fixture()
            low.divs[0].update(fields)
            r=decide(bars,low,h)
            self.assertFalse(r["alerts"])
            self.assertEqual(row(r,"other")["count"],1)

    def test_tip_at_end_remains_unresolved_and_failure_survives(self):
        bars,low,h=fixture()
        h.signals.pop()
        h.points.pop()
        before=decide(bars[:8],SimpleNamespace(divs=low.divs[:1]),h)
        self.assertEqual(precision(before["alerts"])[:5],[1,0,0,1,"—"])
        bars[9]=replace(bars[9],l=79)
        later=decide(bars,low,h)
        self.assertEqual(precision(later["alerts"])[:5],[1,0,1,0,"0.00%"])
        self.assertEqual(row(later,"lower")["count"],1)

    def test_time_gap_or_short_bar_starts_new_run(self):
        data=[(t,t+59999 if t!=240000 else t+50,1,2,1,2,0)
              for t in (60000,120000,180000,240000,300000,360000,480000,540000)]
        with patch("studies.recursive_second.read",return_value=data):
            self.assertEqual([len(b) for b,_ in streams("BTCUSDT",["m"])],[3,2,2])
