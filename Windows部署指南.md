# 缠图 2.1 在 Windows 上的安装与迁移

**首次使用建议先跑通离线示例，再打开数字货币。** 只看行情和做 BTC、ETH 网页回测，完成第 1 至 4 步即可。旧电脑有数据要带走，请在第 3 步验证后按第 6 节迁移。A 股全量同步及多年研究报告可单独准备。

| 需要的功能 | 需要准备 |
| --- | --- |
| 启动网页、离线示例、导入 CSV、读取已有数据库 | Windows 64 位电脑、Python、Edge 或 Chrome、可写文件夹 |
| 币安 USDT 现货行情、BTCUSDT 和 ETHUSDT 在线回测 | 电脑和浏览器能访问币安公开行情，无需交易账户和密钥 |
| 从同花顺下载或更新 A 股全市场日线 | 联网安装 DuckDB，并在新电脑配置同花顺数据密钥 |
| 复现多年研究报告 | 对应历史缓存与报告，或按第 7 节下载并计算 |

## 1. 取得完整的 2.1 项目

任选一种方式。**请勿把正在使用的项目目录直接打包发给其他人。**

- **已有交付包**。把「缠图-2.1腾讯行情版.zip」复制到新电脑，右键选「全部解压」。打开其中的 `ChanDesk` 文件夹。包中只有空白行情配置。
- **从 GitHub 下载**。用有仓库权限的账号登录 [2.1 分支](https://github.com/LawDVans/chantu-quant/tree/2.1)，确认左上角显示 `2.1`，再点 **Code → Download ZIP**。解压后进入 `chantu-quant-2.1`。也可在已安装 Git 的电脑上执行下面的命令。两种 GitHub 方式都不含个人配置。

~~~bat
git clone --branch 2.1 --single-branch https://github.com/LawDVans/chantu-quant.git ChanDesk
~~~

把含有 `启动缠图.cmd`、`app.py`、`web`、`core`、`market`、`studies` 的整层目录放到个人可写的位置，例如 `C:\Users\你的用户名\ChanDesk`。避免在压缩包预览窗口、只读目录或同步盘中启动。

从 GitHub 取得的版本若没有 `行情接口配置.json`，请在此目录复制一份 `行情接口模板.json` 并把副本改名为 `行情接口配置.json`。在资源管理器启用「文件扩展名」，避免多出 .txt 或第二个 .json。也可在下述命令窗口执行这一行，已有文件会保留。

~~~bat
if not exist "行情接口配置.json" copy "行情接口模板.json" "行情接口配置.json"
~~~

## 2. 安装和确认 Python

本次开发机使用 **64 位 Python 3.15.3**。主程序使用 Python 标准库，网页资源已经随包提供。无需编译网页、安装 Rust、Node.js 或单独搭建数据库。

1. 在项目文件夹地址栏输入 `cmd`，按回车。本文命令均在该文件夹的 Windows 命令提示符内执行，逐行运行。
2. 先运行下方检查。已有合适的 Python 时可直接跳到第 3 步。

~~~bat
python --version
python -c "import struct, sys, sqlite3; print(sys.executable, struct.calcsize('P')*8)"
~~~

第二行应显示 Python 路径和 `64`。如果找不到 Python 或打开了应用商店，请从 [Python Windows 官网](https://www.python.org/downloads/windows/) 安装 **Python install manager**，重新打开命令提示符执行以下命令。安装后再运行上面的两行检查。详见 [官方 Windows 安装说明](https://docs.python.org/3/using/windows.html)。

~~~bat
pymanager install 3.15
~~~

双击启动器与 A 股组件安装器都调用 `python`。若电脑同时装有几个版本，用 `where python` 查看实际顺序。可以用 `py -3.15 -B -X utf8 app.py` 指定启动版本，并在第 5 步的安装命令中同样用 `py -3.15` 替换 `python`。

## 3. 启动并先做离线检查

1. 双击 **启动缠图.cmd**，保留弹出的窗口。浏览器应显示「缠图 2.1 · 综合行情」。若浏览器没自动打开，在浏览器输入窗口里显示的地址，通常是 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。端口被其他程序占用时会自动换端口。
2. 在左侧市场下拉框选择「示例」，点「模拟行情 DEMO」。切换 5 分钟和 15 分钟，确认能看到 K 线，滚轮缩放有效。即使默认在线行情加载失败，也可以用这个步骤单独检查本地服务。
3. 从首页进入「研究台」，再进入「多周期买卖点」。新安装没有历史归档，先检查页面是否打开。归档数据可在第 7 步准备。
4. 使用期间保持启动窗口开启。退出时在该窗口按 **Ctrl+C**。下次仍双击同一个启动文件。关闭浏览器后，本地服务会继续运行，网页监控会停止。

如需单独验证程序，在项目目录另开命令提示符运行下列离线测试。2.1 腾讯行情版本次共 133 项，末尾应显示 `OK`。

~~~bat
python -B -X utf8 -m unittest discover -s tests
~~~

## 4. 打开数字货币行情和网页回测

1. 选择「数字货币」，点「刷新行情列表」。搜索 BTCUSDT，切换至 1 小时，查看最后一根 K 线的时间与最新报价。再搜索 ETHUSDT。列表按币安当前可交易的 USDT 现货目录加载，数量会变。
2. 点「策略回测」，选 BTC 或 ETH，查看成交记录。再换另一个币验证。其他交易对可看图与筛选。首次联机需要获取行情，历史较短时可能没有符合条件的交易。
3. 研究台优先使用在线行情。多周期页可选「最近已收盘行情」。看到「报告样本」或历史报告缺失时，按第 7 节处理。日常网页回测无需先生成全年报告。

## 5. 按需接入 A 股与其他市场

**已有本地日线库**，选择「A股」，查看报价时间，点「五档」核对盘口，打开沪深股票切换到分时或 5 分钟。默认 `auto` 优先使用已启用的自定义地址，其次使用同花顺历史与腾讯报价，空白机回退到沪深预设。要明确指定混合模式，打开 `行情接口配置.json`，将 A股 的 `source` 设成 `hybrid`，以 UTF-8 保存并点「刷新行情列表」。`hithink` 仅使用同花顺本地日线，其他选项见 [行情接口说明](行情接口说明.md)。

**首次建立同花顺全量库**，请按以下顺序操作。

1. 停止服务，双击 **安装A股导入组件.cmd**。仅需安装一次。它通过 pip 把 [DuckDB 2.0.1](https://pypi.org/project/duckdb/2.0.1/) 装到本项目 `.local\ashare_lib`。可运行下方命令检查，预期打印 `2.0.1`。
2. 首次启动后，项目中会出现 `.local\同花顺API密钥.txt`。在本机用记事本把自己的数据密钥写在第一行，保存为 UTF-8。也可以设置用户环境变量 `HITHINK_FINANCE_API_KEY`，它优先于文本文件。重新打开启动窗口使环境变量生效。密钥只用于同花顺官方接口。
3. 重新启动缠图，点「A 股数据」→「全量同步」。保持服务运行，直到同步完成。核对股票数量、日线起止日期，并打开一只股票核对末日。以后可选「更新近 10 个交易日」。数据间隔太长时重新全量同步。
4. 选择「A股」查看。混合模式下沪深京报价、五档和沪深分钟行情自动从腾讯获取。北交所仅支持报价及日线以上图表。正式日线信号需要本地库更新。美股、港股、期货、外汇或其他数据按 [配置说明](行情接口说明.md) 接入，也可通过「接入行情」导入 CSV。

~~~bat
python -B -X utf8 -c "import ashare; print(ashare.loader().__version__)"
~~~

若组件安装窗口提示错误，在项目目录运行相同安装命令查看完整信息。仅在缺少 pip 时先运行 `python -m ensurepip --upgrade`。

~~~bat
python -m pip install --only-binary=:all: --disable-pip-version-check --no-deps --target ".local\ashare_lib" duckdb==2.0.1
~~~

## 6. 从旧电脑迁移、升级与回退

先关闭两台电脑上的缠图服务，确认没有数据同步和研究任务。保留旧目录，在新目录完成第 3 步。只在本人受控设备间按需迁移有权使用的数据，保持相对路径。先备份目标同名文件。

| 希望保留 | 从旧项目复制到新项目的相同位置 |
| --- | --- |
| A 股日线、快照 | `.local\ashare.sqlite`、`.local\ashare-latest.json` |
| 币安已收盘行情与历史研究缓存 | `.local\binance-v2.sqlite`，以及 `.local` 下的 `binance-archive`、`nested`、`crypto-samples`、`hourly-pairs`、`calibrated` 等已有研究目录 |
| 导入的 CSV 与手动时段 | `.local` 中对应的 `file-*.json` 和同名 `.meta` 成对复制，另带 `hours.json` |
| 历史研究报告 | `交付` 下对应报告子目录，保留原目录名，包括名称中带 2.0 的目录 |

数据库应在正常停服后复制。若仍有同名 `-wal`、`-shm` 文件，先确认没有进程在写库，保留整组文件。不要带走旧电脑的 `ashare_lib`，需要时在新电脑重装。个人接口参数和密钥在新机重新填写，不要把整个 `.local`、个人配置或密钥发给他人或提交到 GitHub。浏览器中的自选、偏好及日志与浏览器和访问地址绑定，复制项目目录不会迁移它们。

重新启动后核对 A 股最后日期、导入品种、研究样本，确认无误再停用旧目录。如有问题，停止新服务，回到原目录启动原版。升级时同样采用独立目录，保留原版备份。

## 7. 可选的多年回测与研究报告

新安装没有开发机的行情、报告或历史交易。只需要查看原有结果时可按第 6 节迁移。重新计算会更新同名报告，请先备份。首次下载包含多年分钟数据，耗时及占用空间随网络和行情量变化。保持网络和磁盘空间充足，上一条成功后再执行下一条。

**小时二买与 30 分钟、15 分钟一卖对照，及原著校准**。首次运行下载币安公开分钟月包，然后计算并核验。已有完整月包可去掉 `--online`。

~~~bat
python -B -X utf8 -m studies.timeframe --online
python -B -X utf8 -m studies.verify_timeframe
python -B -X utf8 -m studies.calibrate
python -B -X utf8 -m studies.verify_calibration
~~~

查看 `交付\时间周期二买` 与 `交付\原著校准`。另需同一走势的本级二买与次级一卖报告时，有上述月包后执行下面两行。若单独从空白安装开始，第一行加 `--online`。

~~~bat
python -B -X utf8 -m studies.adjacent
python -B -X utf8 -m studies.verify_adjacent
~~~

**早期研究台全部对照实验**。只在需要重建旧研究时执行。在线取得的首轮样本随日期变化，数值可能与原报告不同。执行顺序如下，说明见 [项目使用手册](README.md)。

~~~bat
python -B -X utf8 -m studies.crypto --online --steps 24
python -B -X utf8 -m studies.verify_crypto
python -B -X utf8 -m market.archive
python -B -X utf8 -m studies.second --archive
python -B -X utf8 -m studies.entry --online
python -B -X utf8 -m studies.recursive_second --online
python -B -X utf8 -m studies.nested_samples
python -B -X utf8 -m market.nested
python -B -X utf8 -m studies.nested_study
python -B -X utf8 -m studies.verify_nested
~~~

## 8. 常见故障与重新打包

| 现象 | 处理 |
| --- | --- |
| 双击立即关闭 | 在项目目录的 cmd 执行 `python -B -X utf8 app.py --no-browser`，根据提示检查 Python、当前文件夹和写权限 |
| 页面打不开、仍显示 2.0 | 看新窗口的实际地址，关掉旧服务，按 Ctrl+F5 刷新。请勿直接打开 web 目录的 HTML |
| 示例正常，在线市场空白 | 核对电脑时间、网络、数据商可用范围、授权和调用限额。推送失败会回退轮询，公开接口也不可用时只能读取已有缓存或导入文件 |
| 配置读取失败 | 检查文件扩展名、UTF-8、英文双引号、逗号和花括号。保留原配置备份再对照空白模板修改 |
| A 股没有全市场数据 | 核对组件版本、密钥和同步进度。首次同步完成后刷新列表，检查 A 股来源及数据末日 |
| 报告链接返回 404 | 先迁移相应的报告目录，或完成第 7 节对应实验 |

要给另一台电脑制作干净程序包，请在项目目录执行下列命令。它只使用发布清单和空白模板，并在临时目录解压运行测试。成功后取走 `交付\缠图-2.1腾讯行情版.zip` 即可。请勿在模板里填写个人信息。

~~~bat
python -B -X utf8 tools\package_lab.py
~~~
