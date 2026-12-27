"""Causal center fixtures and single-rule L(n) second buy / L(n-1) first sell."""
from unittest import TestCase
from types import SimpleNamespace

import feeds
from core.centers import limits,overlap
from core.structure import Layer,RESET,analyze
from engine import Bar,Point,macd
from strategies.adjacent import strategy,strategies
from studies.adjacent import verify_boxes


def layer(values):
    bars=[Bar(str(i),p,p,p,p) for i,p in enumerate(values)]
    l=Layer(0,bars,macd(bars),canonical=True)
    for i,p in enumerate(values):
        l.feed(Point(i,p,(-1)**(i+1),i,i))
    verify_boxes(l)
    return l


class CenterChecks(TestCase):
    def test_confirmed_abc_both_directions(self):
        self.assertEqual(layer([10,16,12]).zones,[])
        z=layer([10,16,12,15]).z
        self.assertEqual((z["zd"],z["zg"],z["dd"],z["gg"]),(12,15,10,16))
        self.assertEqual([v["at"] for v in z["proof"]],[1,2,3])
        self.assertEqual(z["at"],3)
        z=layer([1,17,14,19,15]).z
        self.assertEqual((z["baseEnd"],z["end"],z["zd"],z["zg"]),(3,4,14,17))
        # First three ranges do not overlap. Shift forward one leg.
        z=layer([1,4,2,7,6,10,7,9]).zones[-1]
        self.assertEqual([v["d"] for v in z["proof"]],[-1,1,-1])
        self.assertEqual(z["start"],3)

    def test_break_excludes_outbound_and_retest(self):
        start=[10,16,12,15,13]
        pending=layer(start+[22]).z
        self.assertEqual((pending["pending"],pending["end"],pending["gg"]),(5,4,16))
        broken=layer(start+[22,17]).zones[0]
        self.assertEqual((broken["end"],broken["departure"],broken["retest"],broken["brokenAt"]),(4,5,6,6))
        self.assertEqual((broken["zd"],broken["zg"],broken["gg"]),(12,15,16))

    def test_boundary_touch_extends_core_without_changing_it(self):
        l=layer([10,16,12,15,13,22,15])
        self.assertIsNotNone(l.z)
        self.assertEqual((l.z["end"],l.z["gg"],l.z["zg"]),(6,22,15))
        self.assertNotIn("brokenAt",l.z)
        self.assertTrue(any(s["kind"]=="3" for s in l.signals))

    def test_disjoint_and_touching_core(self):
        self.assertEqual(overlap([(1,3),(2,5),(3,6)],0),(3,3))
        self.assertEqual(overlap([(1,3),(2,5),(4,6)],0),(4,3))
        with self.assertRaises(ValueError):
            overlap([(1,3),None,(3,4)],0)

    def test_internal_extremes_not_only_endpoint_prices(self):
        low=SimpleNamespace(ranges=[(10,16),(8,16),(8,13)])
        pair=[Point(0,10,-1,2,0),Point(3,13,1,5,3)]
        self.assertEqual(limits(pair,0,low),(8,16))
        low.ranges[1]=None
        with self.assertRaises(ValueError):
            limits(pair,0,low)

    def test_reset_cannot_cross_or_forge_higher_level(self):
        with self.assertRaises(ValueError):
            Layer(1,[],[],canonical=True)
        base=layer([10,16,12,15])
        base.feed(Point(4,13,-1,4,4,note=RESET))
        self.assertIsNone(base.z)
        self.assertIsNone(base.ranges[-1])
        self.assertEqual(base.zones[0]["end"],3)
        self.assertEqual(base.zones[0]["brokenAt"],4)

    def test_no_future_confirmation(self):
        bars=feeds.demo()[:1800]
        result=analyze(bars,canonical=True)
        self.assertTrue(result["zones"])
        for n in (120,405,960,1210,1550):
            part=analyze(bars[:n],canonical=True)
            for name in ("events","signals","promotions","divs"):
                self.assertEqual(part[name],[s for s in result[name] if s["at"]<n])
            for before,after in zip(strategies(part,3,2),strategies(result,3,2)):
                self.assertEqual(before["trades"],[s for s in after["trades"] if s["sellAt"]+1<n])
            for z in part["zones"]:
                self.assertLess(z["confirmedEnd"],n)
                self.assertEqual(z["at"],z["proof"][2]["at"])


def event(at,level,kind,side):
    return dict(i=at-1,at=at,level=level,kind=kind,side=side,label=kind)


class AdjacentChecks(TestCase):
    def setUp(self):
        self.bars=[dict(o=10+j,c=10+j,t=str(j)) for j in range(14)]

    def test_only_first_sell_on_immediately_lower_level(self):
        signals=[event(1,1,"1",-1),event(2,2,"2",1),event(3,1,"P",-1),
                 event(4,1,"W",-1),event(5,1,"2",-1),event(6,0,"1",-1),
                 event(7,2,"1",-1),event(8,2,"2",1),event(9,1,"1",-1),event(10,1,"1",-1)]
        row=strategy(self.bars,signals,2)
        self.assertEqual((row["count"],row["opened"],row["raw"]),(1,1,2))
        t=row["trades"][0]
        self.assertEqual((t["start"],t["end"],t["sellAt"]),("3","10",9))
        self.assertAlmostEqual(t["ret"],20*.9998*.9997/(13*1.0002*1.0003)-1)

    def test_no_sell_no_synthetic_exit(self):
        buy=event(1,1,"2",1)
        s=strategy(self.bars,[buy,event(13,0,"1",-1)],1)
        self.assertTrue(s["exitWaiting"])
        self.assertEqual(s["count"],0)
        self.assertIsNone(s["win"])
        self.assertIsNotNone(s["position"])
        self.assertEqual(strategy(self.bars,[event(13,1,"2",1)],1)["waiting"],1)

    def test_conflict_veto_and_no_base_entry(self):
        s=strategy(self.bars,[event(1,1,"2",1),event(1,0,"1",-1)],1)
        self.assertEqual((s["conflicts"],s["opened"]),(1,0))
        with self.assertRaises(ValueError):
            strategy(self.bars,[],0)
