"""Inputs for nested divergence studies. Freeze and separate every continuous run."""
from core.lab import frozen
from core.structure import analyze
from core.nested import windows
from market.archive import SYMBOLS,history
from studies.entry import earlier
import feeds
import json

def samples():
    for code in SYMBOLS:
        for period in ('15m','60m','4h','1d'):
            bars,meta=frozen(code,period)
            yield code,period,'固定',bars,meta['closedAt'][-1]
            if period in ('15m','60m'):
                for j,(bars,end) in enumerate(history(code,period),1):
                    yield code,period,'补充'+str(j),bars,end
                for j,(bars,end) in enumerate(earlier(code,period),1):
                    yield code,period,'较早'+str(j),bars,end


def plan():
    spans=[]
    for code,tf,batch,bars,end in samples():
        if tf=='1d':
            continue
        data=analyze(bars,require_center=True)
        for j,bounce,armed,stop in windows(data):
            first=data['layers'][0][j]
            if min(b.l for b in bars[first['i']+1:armed+1])<first['p']:
                continue
            spans.append((code,tf,bars[bounce].t,bars[stop].t if stop<len(bars) else end))
        del data
    folder=feeds.LOCAL/'nested'
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'periods.json').write_text(json.dumps(spans),encoding='utf8')
    print(len(spans),"windows")


if __name__=='__main__':
    plan()
