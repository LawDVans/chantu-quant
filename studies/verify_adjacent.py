"""Replay the available prefix at both signal times on the two public examples."""
import json
from core.lab import pair_example,run
from studies.adjacent import OUT,run as research
from market.archive import SYMBOLS


def main():
    if not __debug__:
        raise RuntimeError("核验需要启用断言")
    runs=json.loads((OUT/"独立区间.json").read_text(encoding="utf8"))
    for code in SYMBOLS:
        example=run(dict(symbol=code,example=True,calibrated=False))
        bars,_=pair_example(code)
        original=next(r for r in runs if r["code"]==code)
        first=original["rows"][0]["trades"][0]
        trade=example["adjacent"][0]["trades"][0]
        assert all(first[k]==v for k,v in trade.items())
        buy,sell=first["at"],first["sellAt"]
        for length in (buy,buy+1,buy+2,sell,sell+1,sell+2):
            row=research(code,bars[:length],bars[length].t)["rows"][0]
            assert row["raw"]==int(length>buy)
            assert row["opened"]==int(length>buy+1)
            assert row["count"]==int(length>sell+1)
            assert row["exitWaiting"]==(length==sell+1)
            if row["position"]:
                assert row["position"]["start"]==first["start"]
            if row["count"]:
                assert row["trades"][0]==first
        print(code,first["start"],first["end"],"6 cuts verified")


if __name__=="__main__":
    main()
