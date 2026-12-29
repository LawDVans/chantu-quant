"""Build an offline-tested distribution from a fixed allowlist, never the user configuration."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
FILES=""".gitignore AGENTS.md README.md 工作交接.md Windows部署指南.md 启动缠图.cmd 安装A股导入组件.cmd 行情接口说明.md 行情接口模板.json
app.py ashare.py market/spot.py market/tencent.py web/tencent.js tests/test_tencent.py check_feeds.py connectors.py engine.py feeds.py hithink.py research.py trading_hours.py
core/dynamics.py core/lab.py core/structure.py market/binance.py market/archive.py strategies/compare.py strategies/second.py docs/算法说明.md docs/二买实验.md
web/second.js studies/second.py studies/second_report.py tests/test_second.py
strategies/entry.py studies/entry.py
core/nested.py market/nested.py strategies/nested.py studies/nested_samples.py studies/nested_study.py
studies/nested_report.py studies/recursive_second.py studies/verify_nested.py web/nested.js tests/test_nested.py docs/次级别背驰.md
core/centers.py strategies/adjacent.py studies/adjacent.py studies/adjacent_report.py studies/verify_adjacent.py
web/adjacent.js tests/test_adjacent.py docs/本级二买次级一卖.md
core/labels.py core/periods.py studies/calibrate.py studies/calibration_report.py studies/verify_calibration.py
strategies/timeframe.py studies/timeframe.py studies/timeframe_report.py studies/verify_timeframe.py
web/period.html web/period.js web/period.css tests/test_calibration.py docs/买卖点校准.md
studies/crypto.py studies/crypto_report.py studies/verify_crypto.py
web/app.js web/ashare.js web/spot.js web/chart.js web/details.js web/hours.js web/icon.svg web/index.html web/intraday.js
web/research.js web/style.css web/lab.html web/lab.css web/lab.js
tests/test_ashare.py tests/test_spot.py tests/test_connectors.py tests/test_data.py tests/test_engine.py tests/test_hours.py tests/test_lab.py
risk/.gitkeep portfolio/.gitkeep execution/.gitkeep simulation/.gitkeep tools/package_lab.py""".split()


def main():
    template=ROOT/"行情接口模板.json"
    parsed=json.loads(template.read_text(encoding="utf8"))
    if any(v.get("url") or v.get("api_key") or v.get("headers") or v.get("params") for v in parsed.values() if isinstance(v,dict)):
        raise ValueError("请使用空白模板")
    output=ROOT/"交付"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        zipfile=Path(temp)/"缠图-2.1腾讯行情版.zip"
        with ZipFile(zipfile,"w",compression=ZIP_DEFLATED) as z:
            for path in FILES:
                z.write(ROOT/path,"ChanDesk/"+path)
            z.write(template,"ChanDesk/行情接口配置.json")
        with ZipFile(zipfile) as z:
            assert z.testzip() is None
            assert not any('/.local/' in name or '/tmp/' in name for name in z.namelist())
            assert z.read("ChanDesk/行情接口配置.json")==template.read_bytes()
            z.extractall(temp)
        subprocess.run([sys.executable,"-B","-X","utf8","-m","unittest","discover","-s","tests"],
                       cwd=Path(temp)/"ChanDesk",check=True)
        zipfile.replace(output/zipfile.name)
        print("Packaged and tested",len(FILES)+1,"files")


if __name__=="__main__":
    main()
