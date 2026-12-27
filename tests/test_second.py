"""Tests for observable confirmation times, comparable entries and recursion breaks."""
import unittest
from unittest.mock import patch

import engine
import feeds
from core.structure import analyze, Layer, RESET
from strategies.second import follow, compare_exits, reclaim
from studies.second import audit,paired,verify_returns
from market import archive
from strategies.entry import screen


def candle(i,o,c):
    return dict(t=str(i),o=o,c=c,h=max(o,c)+.1,l=min(o,c)-.1)


def warning(side=-1,ended=5,status="撤销"):
    return dict(i=0,at=1,price=110 if side<0 else 90,swing=12.,side=side,level=0,
                label="顶预警" if side<0 else "底预警",ended=ended,status=status)


class Confirmation(unittest.TestCase):
    def setUp(self):
        self.bars=[candle(i,high,low) for i,(high,low) in enumerate(
            [(109,108),(108,107),(107,105),(106,104),(104,103),(100,99)])]

    def test_later_confirmation_never_backdated(self):
        self.assertIsNone(follow(self.bars[:2],warning(ended=None,status="观察")))
        e=follow(self.bars,warning())
        self.assertEqual((e['source'],e['at']),(1,2))
        self.assertEqual(e,follow(self.bars,warning(status="确认")))
        self.assertEqual(e,follow(self.bars[:3],warning(ended=None,status="观察")))
        self.assertIsNone(follow(self.bars,warning(ended=2)))

    def test_bottom_symmetry(self):
        bars=[candle(i,200-b["o"],200-b["c"]) for i,b in enumerate(self.bars)]
        self.assertEqual(follow(bars,warning(side=1))['at'],2)

    def test_late_break_does_not_count(self):
        self.bars[2:4]=[candle(2,108,107),candle(3,108,107)]
        self.assertIsNone(follow(self.bars,warning()))

    def test_reclaim_is_causal_and_cancelled_when_invalid(self):
        prices=[90,100,103,106,109]
        bars=[candle(i,x,x) for i,x in enumerate(prices)]
        entries={1:dict(i=0,at=1,price=95,retest=dict(high=104))}
        points=[dict(at=1),dict(at=4)]
        self.assertEqual(reclaim(bars[:3],entries,points[:1],{}),{})
        self.assertEqual(reclaim(bars,entries,points,{})[3]["original"],1)
        self.assertEqual(reclaim(bars,entries,points,{2:True}),{})
        self.assertEqual(reclaim(bars,entries,[dict(at=1),dict(at=3)],{}),{})
        bars[2]['l']=94
        self.assertEqual(reclaim(bars,entries,points,{}),{})

    def test_same_bar_exit_and_paired_entries(self):
        buys=[dict(i=0,at=t,kind="2",side=1,level=0,price=90,retest=dict(high=110),parent=0,label="二买")
              for t in (0,1)]
        data=dict(bars=self.bars,warnings=[warning()],signals=buys,layers=[[dict(at=0),dict(at=1)]])
        results=compare_exits(data)
        self.assertEqual(len(results['rows']),14)
        self.assertEqual(results['rows'][1]['conflicts'],1)
        pair=paired(data,results)["trades"][0]
        self.assertEqual((pair["start"],pair["endRaw"],pair["endFirm"]),("1","2","3"))


class Recursion(unittest.TestCase):
    def layer(self,prices):
        bars=[engine.Bar(str(i),v,v,v,v) for i,v in enumerate(prices)]
        l=Layer(0,bars,engine.macd(bars),require_center=True)
        l.points=[engine.Point(i,v,(-1)**(i+1),i,i) for i,v in enumerate(prices)]
        l.up=[l.points[0]]
        l.direction=1
        l.z=dict(start=0)
        l.promote(-1,l.points[-1])
        return l

    def test_local_overlap_can_justify_leg(self):
        l=self.layer([90,110,95,120,115])
        e=l.promotions[0]
        self.assertTrue(e['accepted'])
        self.assertEqual(e['source'],"内部三段重合")
        self.assertEqual(e['children'][0],dict(i=0,end=3,at=3,zd=95,zg=110))

    def test_single_jump_must_restart_upper_order(self):
        l=self.layer([90,110,95])
        self.assertFalse(l.promotions[0]['accepted'])
        self.assertEqual(l.up[-1].note,RESET)
        higher=Layer(1,l.bars,l.osc,require_center=True)
        for p in l.up:
            higher.feed(p)
        self.assertEqual(higher.chain,1)
        self.assertEqual(higher.events[-1]['action'],RESET)
        self.assertFalse(higher.zones)

    def test_no_cross_gap_center(self):
        prices=[90,100,92,110,95,101,97]
        bars=[engine.Bar(str(i),v,v,v,v) for i,v in enumerate(prices)]
        l=Layer(1,bars,engine.macd(bars),require_center=True)
        for i,v in enumerate(prices):
            l.feed(engine.Point(i,v,(-1)**(i+1),i,i,note=RESET if i==3 else ""))
        self.assertEqual([x['start'] for x in l.zones],[3])
        self.assertEqual(l.zones[0]["trend"],0)

    def test_prefix_and_trade_invariants(self):
        bars=feeds.demo()
        checked=analyze(bars,require_center=True)
        old=analyze(bars)
        key=lambda d:[(s["at"],s["kind"],s["side"]) for s in d["signals"] if s['level']==0]
        self.assertEqual(key(checked),key(old))
        result=compare_exits(checked)
        self.assertTrue(result['firm'])
        self.assertGreaterEqual(audit(bars,checked,result,False),4)
        for row in result["rows"]:
            verify_returns(row,bars)
        for p in checked['promotions']:
            self.assertEqual(p['accepted'],bool(p['children']))
            for z in p['children']:
                self.assertLessEqual(p["first"],z['i'])
                self.assertLessEqual(z["end"],p['i'])
                self.assertLessEqual(z["at"],p["at"])


class EntryTiming(unittest.TestCase):
    def fixture(self):
        candles=[candle(i,p,p) for i,p in enumerate((95,96,100,106,106,108,102))]
        return dict(bars=candles,signals=[dict(label="二买",at=1,i=0,price=90,side=1,level=0,
                    kind="2",retest=dict(high=110))],layers=[[dict(at=1),dict(at=4)]],
                    warnings=[dict(at=5,side=-1,label="顶预警")])

    def test_no_price_lookahead(self):
        d=self.fixture()
        d['bars'][2]=candle(2,115,112)
        row=screen(d)['rows'][1]
        self.assertEqual(row['count'],1)
        self.assertTrue(row['trades'][0]['gapAbove'])
        self.assertGreater(row['trades'][0]['entry'],115.)
        self.assertLess(row['total'],0.)

    def test_wait_decides_on_close_and_fills_next(self):
        d=self.fixture()
        d['bars'][1]=candle(1,103,106)
        study=screen(d)
        self.assertEqual(study['cases'][0]['trigger'],2)
        self.assertEqual(study['rows'][1]['count'],0)
        trade=study['rows'][2]['trades'][0]
        self.assertEqual((trade['original'],trade['at'],trade['start']),(1,2,'3'))
        for t in (1,2):
            d=self.fixture()
            d['bars'][1]=candle(1,103,106)
            d['warnings'][0]['at']=t
            self.assertEqual(screen(d)['rows'][2]['raw'],0)

    def test_pending_does_not_survive_break_or_next_stroke(self):
        for test in ("breach","next"):
            d=self.fixture()
            d['bars'][1]=candle(1,102,105)
            if test=="breach":
                d['bars'][2]['l']=89
            else:
                d['layers'][0][1]['at']=2
            self.assertIsNone(screen(d)['cases'][0]['trigger'])


class Archive(unittest.TestCase):
    def test_ms_and_us(self):
        from io import BytesIO
        from zipfile import ZipFile
        buf=BytesIO()
        with ZipFile(buf,'w') as z:
            z.writestr("example.csv","1640995200000,1,2,1,2,3,1640996099999\n1640996100000000,1,2,1,2,3,1640996999999999\n")
        with patch.object(archive,"archive",return_value=buf.getvalue()):
            a,b=archive.read("BTCUSDT","2022-01")
        self.assertEqual(a[1]+1,b[0])
        self.assertEqual(b[1]-b[0],899999)

    def test_invalid_market_rejected(self):
        with self.assertRaises(ValueError):
            archive.archive("ABC","2022-01")
