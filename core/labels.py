"""Presentation metadata only. Never merge, remove or promote trading events."""
from collections import defaultdict

PERIOD_NAMES={"1d":"日线","1w":"周线","1mo":"月线","3mo":"季线","1y":"年线",
              "60m":"1小时","1h":"1小时","2h":"2小时","4h":"4小时"}


def period_name(period):
    return PERIOD_NAMES.get(period,period[:-1]+"分钟" if period.endswith("m") else period)


def attach(items):
    """A multi-level mark needs the same turn, direction, class and price.
    A confirmation label only knows its peers as of its own close.
    """
    groups=defaultdict(list)
    for s in items:
        if s["kind"] not in ("1","2","3"):
            continue
        # Ambiguous, repeated highs/lows in an aggregated candle cannot be attributed.
        key=(s["pivot"],s["side"],s["kind"],s["price"],bool(s.get("weak")),s["source"] if s.get("ambiguous") else None)
        groups[key].append(s)
    for members in groups.values():
        members.sort(key=lambda s:s["confirmed"])
        refs=[dict(source=s["source"],confirmed=s["confirmed"],turn=s["turn"]) for s in members]
        for s in members:
            s["peers"]=refs if len({r["source"] for r in refs})>1 else []
            s["multiAtClose"]=any(r["source"]!=s["source"] and r["confirmed"]<=s["confirmed"] for r in refs)
    return items


def tag_lab(data,meta):
    label=period_name(meta["period"])
    for s in data["signals"]+data["warnings"]+data["weakBuys"]:
        level=s["level"]
        s.update(source=label+(f"·L{level}" if level else ""),turn=data["bars"][s["i"]]["t"],
                 pivot=data["bars"][s["i"]]["t"],confirmed=meta["closedAt"][s["at"]])
    attach(data["signals"]+data["weakBuys"])
