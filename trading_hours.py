"""Session boundaries in the clock already used by the input bars."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import re

DAY = 1440
ONE_DAY = timedelta(days=1)
AUTO = {"kind": "auto"}
DEFAULTS = {
    "A股": "09:30-11:30,13:00-15:00",
    "港股": "09:30-12:00,13:00-16:00",
    "美股": "09:30-16:00",
}
PRESETS = {
    "day": ("自然日", "00:00-24:00", False),
    "cn23": ("夜盘至 23:00", "21:00-23:00,09:00-10:15,10:30-11:30,13:30-15:00", True),
    "cn01": ("夜盘至 01:00", "21:00-01:00,09:00-10:15,10:30-11:30,13:30-15:00", True),
    "cn02": ("夜盘至 02:30", "21:00-02:30,09:00-10:15,10:30-11:30,13:30-15:00", True),
    "east": ("美东跨日", "18:00-17:00", False),
    "central": ("美中跨日", "17:00-16:00", False),
}

def _minute(s, closing=False):
    if closing and s=="24:00":
        return DAY
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",s):
        raise ValueError("时刻请使用 24 小时制，如 09:00-11:30")
    return int(s[:2])*60+int(s[3:])


@dataclass(frozen=True)
class Schedule:
    slots: tuple
    duration: int
    windows: str
    roll: bool
    closed: frozenset
    @property
    def overnight(self):
        return self.slots[-1][1]>DAY

    def locate(self,dt):
        """Return trading date, minute after removing breaks, and daily minutes."""
        minute=dt.hour*60+dt.minute
        if minute<self.slots[0][0]:
            minute+=DAY
        for start,end,elapsed in self.slots:
            if start<=minute<end:
                anchor=dt.date()-timedelta(days=minute//DAY)
                day=anchor+timedelta(days=int(self.overnight))
                # A Friday evening and its Saturday continuation belong to
                # the same session as the following open daytime window.
                if self.roll and self.overnight and start<=DAY:
                    if anchor.weekday()>=5 or anchor in self.closed:
                        return None
                    while day.weekday()>=5 or day in self.closed:
                        day+=ONE_DAY
                elif (self.roll and day.weekday()>=5) or day in self.closed:
                    return None
                return day,elapsed+minute-start,self.duration
        return None


def compile_schedule(windows,roll=False,closed=""):
    if not isinstance(windows,str) or not isinstance(roll,bool) or not isinstance(closed,str):
        raise ValueError("请检查交易时段和休市日期的格式")
    if len(windows)>200 or len(closed)>4000:
        raise ValueError("时段或休市日期过长")
    slots=[]
    elapsed=0
    labels=[]
    for pair in re.split(r"[,，;；\n]+",windows.strip()):
        pieces=pair.strip().replace(" ","").split("-")
        if len(pieces)!=2:
            raise ValueError("请按开盘顺序填写起止时刻，多段用逗号分开")
        start,end=_minute(pieces[0]),_minute(pieces[1],True)
        if end==start:
            raise ValueError("起止时间相同时请改用 00:00-24:00 或拆分时段")
        if end<start:
            end+=DAY
        if slots and start<slots[0][0]:
            start+=DAY
            end+=DAY
        if slots and (start<slots[-1][1] or end>slots[0][0]+DAY):
            raise ValueError("时段有重叠或跨越超过 24 小时，请按开盘先后填写")
        slots.append((start,end,elapsed))
        elapsed+=end-start
        labels.append("-".join(pieces))
    try:
        holidays=frozenset(date.fromisoformat(s) for s in re.split(r"[,，;；\s]+",closed.strip()) if s)
    except ValueError:
        raise ValueError("休市日请填写 YYYY-MM-DD，多日用逗号分开") from None
    return Schedule(tuple(slots),elapsed,",".join(labels),roll,holidays)


def normalize(value):
    if value is None:
        return dict(AUTO)
    if isinstance(value,str):
        value={"kind":"custom","windows":value}
    if not isinstance(value,dict):
        raise ValueError("交易时段设置需要使用时段字符串或对象")
    kind=value.get("kind","custom")
    if kind=="auto":
        return dict(AUTO)
    if kind=="custom":
        windows=value.get("windows","")
        roll=value.get("roll",False)
    elif isinstance(kind,str) and kind in PRESETS:
        _,windows,roll=PRESETS[kind]
    else:
        raise ValueError("未知的交易时段类型")
    plan=compile_schedule(windows,roll,value.get("closed",""))
    return dict(kind=kind,windows=plan.windows,roll=plan.roll,
                closed=",".join(d.isoformat() for d in sorted(plan.closed)))


def resolve(item,cfg,note):
    selected=normalize(item.get("hours"))
    effective=selected
    origin="品种设置"
    if effective["kind"]=="auto":
        origin="自动"
        if cfg and cfg.get("trading_hours"):
            effective=normalize(cfg["trading_hours"])
            origin="接口配置"
        elif (not cfg and item.get("provider")=="yahoo" and
              item.get("code") in ("GC=F","CL=F") and item.get("market")=="期货"):
            if "America/New_York" in note:
                effective=normalize({"kind":"east"})
            elif "America/Chicago" in note:
                effective=normalize({"kind":"central"})
    kind=effective["kind"]
    plan=None
    if kind=="auto":
        windows=DEFAULTS.get(item["market"],"00:00-24:00")
        name="市场常规时段" if item["market"] in DEFAULTS else "自然日"
        plan=compile_schedule(windows)
    else:
        windows=effective["windows"]
        name=PRESETS[kind][0] if kind in PRESETS else "自定义"
        plan=compile_schedule(windows,effective["roll"],effective["closed"])
    info=dict(selected=selected,name=name,origin=origin,windows=windows,
              filtered=0,gaps=0,gapSamples=[],omitted=0,overnight=plan.overnight,
              duration=plan.duration,roll=plan.roll,closed=sorted(d.isoformat() for d in plan.closed))
    return plan,info


def inspect_bars(bars,clock,minutes,info):
    """Count in-session holes only, without guessing missing days or tail data."""
    previous=None
    prior_stamp=None
    samples=info.setdefault("gapSamples",[])
    for b in bars:
        cur=clock(datetime.fromisoformat(b.t))
        if cur is None:
            continue
        if previous and cur[0]==previous[0] and cur[2]==previous[2]:
            if cur[1]<=previous[1]:
                raise ValueError("同一交易日的时段重复，请核对夜盘顺延和休市日期")
            if cur[1]-previous[1]>minutes:
                info["gaps"]+=1
                samples.insert(0,dict(before=prior_stamp,after=b.t))
                del samples[4:]
        previous=cur
        prior_stamp=b.t


def label_bars(rows,plan,intraday,info):
    """Keep original timestamps for trades and navigation. Annotate separately."""
    recent=[]
    count=0
    previous=None
    for row in rows:
        stamp=row["t"]
        if intraday:
            date_key,minute,_=plan.locate(datetime.fromisoformat(stamp))
            day=date_key.isoformat()
            if previous and previous[0]==day and minute-previous[1]>info["minutes"]:
                row["gapBefore"]=True
            previous=day,minute
        else:
            day=stamp[:10]
        row["tradingDay"]=day
        if not recent or recent[-1]["day"]!=day:
            recent.append({"day":day,"start":stamp,"count":0})
            if len(recent)>5:
                recent.pop(0)
            count+=1
        recent[-1]["end"]=stamp
        recent[-1]["count"]+=1
    info.update(recent=recent[::-1],days=count,output=len(rows),intraday=intraday)

