"""Deterministic fixtures. No network, GUI or personal data required."""
import unittest
from collections import Counter
from dataclasses import asdict
from datetime import date, timedelta

import engine as e
from feeds import demo
from research import backtest


def points(values, direction=-1):
    return [e.Point(i, p, direction*(-1)**i, i, i, p+.1, p-.1)
            for i, p in enumerate(values)]


class Structure(unittest.TestCase):
    def test_containment_direction_and_extreme_time(self):
        seq = [e.Span(7, 3, 0, 0, 0), e.Span(10, 5, 1, 1, 1)]
        self.assertFalse(e.append_span(seq, e.Span(9, 6, 2, 2, 2)))
        self.assertEqual(seq[-1], e.Span(10, 6, 1, 2, 2))
        self.assertTrue(e.append_span(seq, e.Span(8, 4, 3, 3, 3)))
        self.assertFalse(e.append_span(seq, e.Span(10, 2, 4, 4, 4)))
        self.assertEqual(seq[-1], e.Span(8, 2, 3, 4, 4))

    def test_fractal_waits_for_independent_right_bar(self):
        bars = [e.Bar(str(j), p, p+1, p-1, p) for j,p in enumerate([3,8,5,5,6])]
        self.assertEqual(e.fractals(bars[:4])[1], [])
        fx=e.fractals(bars)[1]
        self.assertEqual([(x.i,x.p,x.at,x.d) for x in fx], [(1,9,4,1)])

    def test_stroke_modes(self):
        a=e.Point(1,5,-1,3,1,6,5)
        b=e.Point(5,7,1,7,4,7,6)
        self.assertEqual(e.strokes([a,b])[0],[])
        self.assertEqual(e.strokes([a,b],"raw")[0][0].at,7)
        self.assertEqual(e.strokes([a,b],"fast")[1],b)

    def test_characteristic_sequences(self):
        for vals,at in [([1,5,3,8,4,6,2],6),([1,5,3,10,6,8,4,7,5,9],9)]:
            for sign in [1,-1]:
                seq=points([v*sign for v in vals],-sign)
                self.assertEqual(len(e.segments(seq[:-1])),1)
                # The reverse sequence can also confirm its own pivot on the same bar.
                expected=[(0,3),(3,at)]+([(6,9)] if at==9 else [])
                self.assertEqual([(s.i,s.at) for s in e.segments(seq)],expected)
        self.assertFalse(e.segments(points([1,2,3,4])))

    def test_boundary_containment_and_first_break(self):
        for d in [-1,1]:
            seq=points([d*x for x in [1,5,3,9,2,7,4,8,1]],-d)
            self.assertEqual(len(e.segments(seq[:-1])),1)
            tip=e.segments(seq)[1]
            self.assertEqual((tip.i,tip.at,tip.note),(3,8,"首笔破坏后反向延伸"))
            failed=points([d*x for x in [1,5,3,9,2,7,4,10,1]],-d)
            self.assertEqual(len(e.segments(failed)),1)

    def test_history_starting_mid_move(self):
        for sign in [1,-1]:
            seq=points([v*sign for v in [9,5,12,8,16,10,14,6]],sign)
            self.assertEqual([x.i for x in e.segments(seq)][:2],[1,4])

    def test_three_types_and_mirrors(self):
        for sign in [1,-1]:
            for last in [98,106,109]:
                vals=[110,120,112,118,100,108,101,106,99,115,last]
                seq=points([v*sign for v in vals],-sign)
                zs,ss,ds=e.study(seq,0,[],[],"distance")
                self.assertEqual(len(zs),2)
                self.assertEqual(zs[-1]["trend"],-sign)
                self.assertEqual(ds[-1]["label"],"趋势背驰")
                sig={(s["i"],s["kind"],s["side"]) for s in ss}
                self.assertIn((5,"3",-sign),sig)
                self.assertIn((7,"L3",-sign),sig)
                self.assertIn((8,"1",sign),sig)
                self.assertIn((10,"2",sign),sig)
                # Touching ZG/ZD is still inside. Second and third can coincide.
                self.assertEqual((10,"3",sign) in sig,last>106)
                self.assertNotIn((8,"1",sign),[(s["i"],s["kind"],s["side"])
                        for s in e.study(seq,0,[],[],"distance",threshold=.3)[1]])

    def test_analogues_are_distinct(self):
        for sign in [1,-1]:
            ll=[110,120,112,118,100,111,101,108,99,105,102,106,103]
            seq=points([v*sign for v in ll],-sign)
            sig=e.study(seq,0,[],[],"distance")[1]
            self.assertTrue(any(s["kind"]=="L1" and s["side"]==sign for s in sig))
            ll[5]=108
            sig=e.study(points([v*sign for v in ll],-sign),0,[],[],"distance")[1]
            self.assertTrue(any(s["kind"]=="L2" and s["side"]==sign for s in sig))

    def test_fixed_events_do_not_move_on_append(self):
        bars=demo()
        for mode in ["strict","raw","fast"]:
            all_=e.analyze(bars,mode,enhanced=True)
            for cut in [2,10,90,230,606,1222,2384,3601,4567,4799]:
                part=e.analyze(bars[:cut],mode,enhanced=True)
                for k in ["fx","signals","divs"]:
                    self.assertEqual(part[k],[s for s in all_[k] if s["at"]<cut],(mode,cut,k))
                for layer,full in zip(part["layers"],all_["layers"]):
                    self.assertEqual(layer,[p for p in full if p["at"]<cut],(mode,cut))
                for s in part["signals"]:
                    self.assertLess(s["i"],s["at"])
                self.assertTrue(all(s["i"]==part["tail"]["i"] for s in part["candidates"]))

    def test_demo_has_real_structure(self):
        data=e.analyze(demo())
        # A layer with no valid starting triple must remain empty.
        self.assertEqual(len(data["layers"]),4)
        self.assertGreater(len(data["layers"][2]),3)
        self.assertEqual(data["layers"][3],[])
        self.assertGreater(len(e.analyze(demo(),"raw")["layers"][3]),0)
        events=Counter(s["label"] for s in data["signals"])
        for name in ["一买","二买","三买","一卖","二卖","三卖"]:
            self.assertGreater(events[name],0)
        for layer in data["layers"]:
            for a,b in zip(layer,layer[1:]):
                self.assertTrue(a["i"]<b["i"] and a["at"]<=b["at"] and a["d"]!=b["d"])


class Simulation(unittest.TestCase):
    def setUp(self):
        self.data=dict(bars=[asdict(e.Bar(str(date(2024,1,1)+timedelta(days=i)),p,p+1,p-1,p))
                        for i,p in enumerate([7,8,10,13,11,12])],
            signals=[dict(at=at,i=at-1,level=0,side=side,kind="1",label=e.describe("1",side),
                    **{"pass":True}) for at,side in [(1,1),(3,-1),(5,1)]])
        self.no_cost=dict(fee=0,slip=0)

    def test_confirm_and_next_open(self):
        t=backtest(self.data,self.no_cost)
        self.assertEqual(t["count"],1)
        self.assertIsNone(t["position"])
        self.assertAlmostEqual(t["total"],.1)
        self.assertEqual((t["trades"][0]["entry"],t["trades"][0]["exit"]),(10,11))
        self.assertAlmostEqual(backtest(self.data,{**self.no_cost,"size":50})["total"],.05)
        self.assertLess(backtest(self.data,{})["total"],.1)

    def test_no_candidate_or_filtered_orders(self):
        self.data["candidates"]=self.data["signals"].copy()
        self.data["signals"][0]["pass"]=False
        self.assertEqual(backtest(self.data,{})["total"],0)

    def test_close_stop_and_open_position(self):
        self.data["signals"]=self.data["signals"][:1]
        self.assertAlmostEqual(backtest(self.data,self.no_cost)["total"],.2)
        self.data["bars"][3].update(o=8,h=9,l=7,c=8)
        result=backtest(self.data,dict(stop=10,**self.no_cost))
        self.assertEqual(result["trades"][0]["trigger"],"收盘止损")
        self.assertEqual(result["trades"][0]["exit"],11)
        self.assertAlmostEqual(result["dd"],-.2)

