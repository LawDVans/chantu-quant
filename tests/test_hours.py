"""Exchange-clock fixtures. No external data source or real user settings."""
import base64
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import connectors
from engine import Bar
import feeds
import trading_hours as hours


def calendar(kind="cn02",closed=""):
    value=hours.normalize({"kind":kind,"closed":closed})
    return hours.compile_schedule(value["windows"],value["roll"],value["closed"])


def minute_bars(first_day,day):
    start=datetime.fromisoformat(first_day+" 21:00")
    morning=datetime.fromisoformat(day+" 09:00")
    values=[]
    for base,count in [(start,330),(morning,75),(morning+timedelta(minutes=90),60),
                       (morning+timedelta(minutes=270),90)]:
        for i in range(count):
            p=100+len(values)
            values.append(Bar((base+timedelta(minutes=i)).isoformat(" "),p,p+2,p-1,p+1,10))
    return values


def sessions():
    return minute_bars("2026-12-17","2026-12-18")+minute_bars("2026-12-18","2026-12-21")


class SessionTests(unittest.TestCase):
    def test_friday_night_and_midnight_advance_to_monday(self):
        sch=calendar()
        for stamp,elapsed in [("18 21:00",0),("19 00:00",180),("19 02:29",329),
                              ("21 09:00",330),("21 10:30",405),("21 13:30",465),("21 14:59",554)]:
            self.assertEqual(sch.locate(datetime.fromisoformat("2026-12-"+stamp)),
                             (date(2026,12,21),elapsed,555))
        for stamp in ["18 20:59","19 02:30","19 09:10","19 21:00","20 21:00","21 10:15","21 15:00"]:
            self.assertIsNone(sch.locate(datetime.fromisoformat("2026-12-"+stamp)),stamp)

    def test_holiday_exclusion_and_roll(self):
        sch=calendar(closed="2026-12-21,2026-12-22")
        self.assertEqual(sch.locate(datetime(2026,12,19,1))[0],date(2026,12,23))
        self.assertIsNone(sch.locate(datetime(2026,12,21,11)))
        self.assertIsNone(sch.locate(datetime(2026,12,22,22)))
        self.assertEqual(calendar("east").locate(datetime(2026,12,20,18)),(date(2026,12,21),0,1380))

    def test_ranges_and_precedence(self):
        for invalid in ["","25:00-11:00","09:00-09:00","09:00-11:00,10:00-12:00",
                        "21:00-02:00,01:00-03:00","08:00-11:00,18:00-10:00"]:
            with self.assertRaises(ValueError):
                hours.compile_schedule(invalid)
        with self.assertRaises(ValueError):
            hours.normalize({"kind":"custom","windows":"12:00-14:00","closed":"yesterday"})
        item=dict(market="期货",provider="yahoo",code="GC=F")
        cfg={"trading_hours":"21:00-23:00,09:00-15:00"}
        self.assertEqual(hours.resolve(item,{},"America/New_York")[0].duration,1380)
        self.assertEqual(hours.resolve(item,cfg,"")[0].duration,480)
        self.assertEqual(hours.resolve(dict(item,hours={"kind":"day"}),cfg,"")[0].duration,1440)
        self.assertEqual(hours.resolve(dict(item,market="A股"),{},"")[0].duration,240)

    def test_daily_and_four_hour_groups(self):
        bars=sessions()
        out=feeds.aggregate(bars,"1m","1d",plan=calendar())
        self.assertEqual(out,[Bar(d,100,656,99,655,5550) for d in ["2026-12-18","2026-12-21"]])
        h=feeds.aggregate(bars,"1m","4h",plan=calendar())
        self.assertEqual([r.v for r in h],[2400,2400,750]*2)
        self.assertEqual(h[4].t,"2026-12-19 01:00:00")
        self.assertEqual(h[5].t,"2026-12-21 13:45:00")

    def test_missing_minutes_and_partial_edges(self):
        b=sessions()
        stats={"gaps":0}
        del b[89]
        hours.inspect_bars(b,calendar().locate,1,stats)
        self.assertEqual(stats["gaps"],1)
        self.assertEqual(stats["gapSamples"],[{"before":b[88].t,"after":b[89].t}])
        rows=[dict(t=x.t) for x in b]
        hours.label_bars(rows,calendar(),True,dict(minutes=1))
        self.assertEqual([row["t"] for row in rows if row.get("gapBefore")],[b[89].t])
        h=feeds.aggregate(b[1:-1],"1m","60m",plan=calendar(),stats=stats)
        self.assertEqual(stats["omitted"],3)
        self.assertEqual(len(h),17)
        self.assertEqual(h[0].t,"2026-12-17 23:00:00")
        with self.assertRaises(ValueError):
            feeds.aggregate(b,"1m","1d",plan=calendar())

    def test_early_close_and_lunch(self):
        bars=[Bar((datetime(2026,1,d,9,30)+timedelta(minutes=i)).isoformat(" "),5,7,4,6,10)
              for d in [5,6] for i in range(210)]
        with self.assertRaises(ValueError):
            feeds.aggregate(bars,"1m","1d",plan=hours.compile_schedule("09:30-16:00"))
        self.assertEqual(len(feeds.aggregate(bars,"1m","1d",plan=hours.compile_schedule("09:30-13:00"))),2)

    def test_default_market_excludes_after_hours_before_aggregation(self):
        bars=[Bar((datetime(2026,1,5,9,25)+timedelta(minutes=i)).isoformat(" "),5,7,4,6,10)
              for i in range(160)]
        stats={}
        out=feeds.aggregate(bars,"1m","60m",market="A股",stats=stats)
        self.assertEqual(len(out),2)
        self.assertEqual([b.t[11:16] for b in out],["09:30","10:30"])

    def test_cross_month_group_uses_trading_day(self):
        # The first night belongs to Monday 2026-02-02 despite starting in January.
        b=minute_bars("2026-01-30","2026-02-02")+minute_bars("2026-02-27","2026-03-02")
        b+=minute_bars("2026-03-31","2026-04-01")
        out=feeds.aggregate(b,"1m","1mo",plan=calendar())
        self.assertEqual([x.t for x in out],["2026-02-02","2026-03-02"])


class ApiSessions(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(feeds,"LOCAL",root/"local"))
        self.enterContext(patch.object(connectors,"CONFIG",root/"absent"))
        data=feeds.demo()
        lines=["time,open,high,low,close,volume"]
        for t,b in zip(sessions(),data):
            lines.append(f"{t.t},{b.o},{b.h},{b.l},{b.c},{b.v}")
        lines.append("2026-12-21 10:20:00,2,3,1,2,1")
        item=app.register(dict(raw=base64.b64encode("\n".join(lines).encode()).decode(),
                               code="NIGHT",market="期货",base="1m"))
        self.key=item["id"]
        self.req=dict(id=self.key,period="1m",hours={"kind":"cn02"})

    def test_preview_save_reload_revision_reset(self):
        endpoint="/api/hours"
        current=app.dispatch("/api/analyze",dict(id=self.key))
        report=app.dispatch(endpoint,self.req)
        self.assertEqual(report["filtered"],1)
        self.assertEqual(report["gaps"],0)
        self.assertEqual(report["recent"][0]["count"],555)
        self.assertFalse((feeds.LOCAL/"hours.json").exists())
        d=app.dispatch(endpoint,dict(self.req,action="save"))
        self.assertEqual(d["bars"][555]["tradingDay"],"2026-12-21")
        self.assertEqual(d["bars"][555]["t"],"2026-12-18 21:00:00")
        self.assertEqual(d["higher"][0]["total"],370)
        self.assertEqual(d["revision"],app.dispatch("/api/analyze",dict(id=self.key))["revision"])
        self.assertEqual(d["hours"]["days"],2)
        with self.assertRaisesRegex(ValueError,"BTCUSDT"):
            app.dispatch("/api/analyze",dict(id=self.key,revision=d["revision"],strategy={}))
        with self.assertRaises(ValueError):
            app.dispatch("/api/analyze",dict(id=self.key,revision=current["revision"],strategy={}))
        f=dict(level=-1,age=4000,group="*",side="")
        hit=app.dispatch("/api/scan",dict(ids=[self.key],filter=f))[0]["hit"]
        self.assertEqual(hit["tradingDay"],d["bars"][hit["at"]]["tradingDay"])
        app.dispatch(endpoint,dict(id=self.key,action="reset"))
        self.assertEqual(current["revision"],app.dispatch("/api/analyze",dict(id=self.key))["revision"])

    def test_failed_change_never_saved(self):
        app.dispatch("/api/hours",dict(self.req,action="save"))
        with self.assertRaises(ValueError):
            app.dispatch("/api/hours",dict(self.req,action="save",hours={"kind":"custom","windows":"04:00-05:00"}))
        self.assertEqual(app.saved_hours()[self.key]["kind"],"cn02")

    def test_same_bar_content_different_schedule_invalidates_revision(self):
        d=app.dispatch("/api/analyze",dict(id=self.key))
        other=app.dispatch("/api/hours",dict(self.req,action="save",hours={"kind":"day"}))
        self.assertEqual(d["bars"],other["bars"])
        self.assertNotEqual(d["revision"],other["revision"])

