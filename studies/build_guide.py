"""Build the offline 2018–2025 review. Frozen narrative: fail if research results shift."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean, median
from math import isclose
from zipfile import ZipFile, ZIP_DEFLATED
from html import escape
from studies.chan_daily import OUT, PANEL, SPECS

def read(name):
    with (OUT/name).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.reader(f))[1:]

def build():
    # Numbers in the explanatory paragraphs describe this particular run.
    for name,ref in {"样本清单.csv":"616a583d43c55b8518","统计结果.json":"d7df6dae8c757a9f20",
                     "固定持有观察.csv":"ac423c187a30b9682b","平仓明细.csv":"baf194c0036a4c763e"}.items():
        norm=(OUT/name).read_bytes().replace(b"\r\n",b"\n").replace(b"\n",b"\r\n")
        if hashlib.sha256(norm).hexdigest()[:len(ref)]!=ref:
            raise ValueError(name+" 已变动，请先复核静态解读和样本再更新校验值")
    rows=json.loads((OUT/"统计结果.json").read_text(encoding="utf8"))
    manifest=read("样本清单.csv")
    bad=read("未纳入样本.csv")
    assert len(manifest)==36 and len(bad)==12 and sum(int(r[4]) for r in manifest)==73585
    panel=""
    for market in PANEL:
        codes=[r[1] for r in manifest if r[0]==market]
        panel+="<p><b>"+market+"</b>　"+escape("、".join(codes))+"</p>"
    panel+="<p><b>校验排除</b>　"+escape("、".join(r[1] for r in bad))+"</p>"
    closed,opened=read("平仓明细.csv"),read("期末持仓.csv")
    assert len(rows)==400 and len(closed)==1957
    def key(s):
        return (s["window"],s["cost"],s["market"])
    for scope in set(map(key,rows)):
        assert [r["name"] for r in rows if key(r)==scope]==[s[0] for s in SPECS]
    for s in rows:
        if s["window"]!="全期" or s["cost"]!=1:
            continue
        def match(r):
            return (s["market"]=="合计" or s["market"]==r[0]) and s["name"]==r[2]
        trades=[r for r in closed if match(r)]
        unclosed=[r for r in opened if match(r)]
        returns=[float(r[14]) for r in trades]
        assert len(trades)==s["count"] and len(unclosed)==s["open"]
        assert sum(t>0 for t in returns)==s["wins"]
        assert s["wins"]+sum(float(r[-1])>0 for r in unclosed)==s["end_wins"]
        if returns:
            assert isclose(s["win"],s["wins"]/len(returns)) and isclose(median(returns),s["med"])
        for r in trades:
            assert r[4]<=r[5]<r[7]<=r[10]<r[11]
            assert isclose(float(r[12])*(1-.0003)/(float(r[8])*(1+.0003))-1,float(r[14]),abs_tol=1e-12)
    full=[s for s in rows if key(s)==("全期",1,"合计")]
    assert [(s["wins"],s["count"]) for s in full[:4]]==[(21,42),(18,44),(134,256),(150,288)]
    assert (full[8]["wins"],full[8]["count"],full[8]["open"],full[8]["end_wins"])==(60,72,32,83)
    assert median(int(r[6]) for r in closed if r[2]=="三买")==9
    fw=read("固定持有观察.csv")
    parts=[]
    for horizon in ("20","60"):
        for k in ("一买","二买","三买"):
            a=[r for r in fw if r[2]==k and r[3]==horizon]
            normal=mean(float(r[7]) for r in a)
            wins=sum(float(r[6])>0 for r in a)
            win=wins/len(a)
            parts.append("<tr>"+"".join("<td>"+v+"</td>" for v in
                         [k,horizon,f"{wins} / {len(a)}",f"{win:.2%}",f"{normal:.2%}",f"{(win-normal)*100:+.2f}"])+"</tr>")
    out=OUT/"缠图买卖点与胜率报告.html"
    template=Path(__file__).with_name("guide.html").read_text(encoding="utf8")
    page=template.replace("@@PANEL@@",panel).replace("@@HORIZONS@@","".join(parts))
    page=page.replace("@@RESULTS@@",json.dumps(rows,ensure_ascii=False,separators=(',',':')))
    assert "@@" not in page
    out.write_text(page,encoding="utf8")
    files=[out.name,"方案对照.csv","平仓明细.csv","固定持有观察.csv","期末持仓.csv","样本清单.csv","未纳入样本.csv"]
    archive=OUT.parent/"缠图-买卖点与胜率研究.zip"
    with ZipFile(archive,"w",ZIP_DEFLATED,compresslevel=9) as z:
        for name in files:
            z.write(OUT/name,name)
    with ZipFile(archive) as z:
        assert z.testzip() is None and z.namelist()==files
        assert all(z.read(name)==(OUT/name).read_bytes() for name in files)
    print(len(closed),"closed,",len(opened),"open,",len(fw),"fixed-horizon events,",len(files),"files checked")

if __name__=="__main__":
    build()
