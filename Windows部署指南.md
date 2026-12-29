# 缠图 2.1 Windows 安装指南

1. 解压压缩包。右键选择「全部解压」，打开里面的 ChanDesk 文件夹。请放在自己能写入的目录，例如 D:\ChanDesk，不要从压缩包预览窗口运行。
2. 安装 Python 和浏览器。请用 Windows 10 或 11 x64，安装标准版 Python 3.11 或更高版本（Windows x64，保留 pip 和 venv），浏览器用 Edge 或 Chrome。已有合适版本可跳过此步。
3. 双击「安装部署.bat」。看到「部署完成」后按任意键关闭窗口。交付包已包含 A 股导入组件，安装时无需联网。
4. 双击「启动缠图.cmd」。浏览器会打开「缠图 2.1 · 综合行情」。以后每次使用只需做第 4 步。

Python 下载地址 https://www.python.org/downloads/windows/

使用时保留启动窗口。关闭最后一个缠图网页约 2 秒后，服务自动停止。如果正在同步 A 股历史数据，服务会等同步完成再退出。

想先试用，选择「示例」里的「模拟行情 DEMO」。在线行情需要联网。首次下载同花顺历史日线需要自己的数据密钥，详见 Windows部署指南.md。

## 安装前后常见问题

- **选择 Python**。最低支持标准版 CPython 3.11 x64。已用 3.11.9 和 3.15.3 验证。请选 [Windows 64 位正式版](https://www.python.org/downloads/windows/)，不要选 32 位、嵌入式或自由线程版。用传统安装程序时可勾选添加到 PATH。若使用 [Python 安装管理器](https://docs.python.org/3/using/windows.html)，请确认已装好 Python 运行时。无需安装 Git、Rust、Node.js、数据库服务或编译器。
- **安装器做了什么**。在 `.local\venv` 创建项目独立环境，安装 [DuckDB 2.0.1](https://pypi.org/project/duckdb/2.0.1/)，检查网页模块、SQLite 和 Parquet 读写，补齐缺少的空白配置和密钥文件。可关闭缠图后重复运行，不会覆盖已有配置、密钥和行情库。整个文件夹换位置或更换 Python 后请重新部署。
- **交付包与源码包**。「缠图-2.1-Windows离线部署包.zip」带有两个经过校验的 Windows 组件包。用 [GitHub 2.1 分支](https://github.com/LawDVans/chantu-quant/tree/2.1) 的 Code → Download ZIP 也可按相同四步操作，解压后进入 `chantu-quant-2.1`。源码包不带 `wheels`，首次部署需联网访问 PyPI。两种包均不含个人密钥和行情库。
- **浏览器未自动打开**。在浏览器输入启动窗口显示的地址，通常为 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。若端口已由其他程序占用，缠图会改用空闲端口。刷新、最小化和切换标签页不会停服。研究台、多周期和服务提供的报告页也算打开的网页。可在启动窗口按 Ctrl+C 手动停止。

## 数字货币行情和网页回测

1. 选择「数字货币」，点「刷新行情列表」。搜索 BTCUSDT 或 ETHUSDT，查看报价和 K 线。币安公开行情无需交易账户或密钥。
2. 点「策略回测」选择 BTC 或 ETH。其他 USDT 现货可看图与筛选。研究台和多周期页也可以直接用在线行情。多年研究报告按需准备。

## A 股历史库与其他行情

已有本地日线库时，选「A股」即可查看腾讯报价、五档和沪深分钟行情。北交所仅支持报价和日线以上图表。空白电脑默认提供预设股票。全市场目录和正式日线分析需要同步或迁移历史库。

1. 在本机用记事本打开 `.local\同花顺API密钥.txt`，在第一行填写自己的数据密钥，以 UTF-8 保存。也可设置用户环境变量 `HITHINK_FINANCE_API_KEY` 后重新启动，环境变量优先。
2. 打开缠图，点「A 股数据」→「全量同步」。完成后核对股票数量和日线日期。以后可选「更新近 10 个交易日」。间隔过长时请重新全量同步。
3. 默认 `auto` 优先使用已启用的自定义地址，其次使用同花顺历史与腾讯报价。其他市场、数据源切换和 CSV 导入详见 [行情接口说明](行情接口说明.md)。

## 从旧电脑迁移、升级与回退

先关闭两台电脑上的缠图服务，确认没有数据同步和研究任务。保留旧目录，在新目录完成第 3 步。只在本人受控设备间按需迁移有权使用的数据，保持相对路径。先备份目标同名文件。

| 希望保留 | 从旧项目复制到新项目的相同位置 |
| --- | --- |
| A 股日线、快照 | `.local\ashare.sqlite`、`.local\ashare-latest.json` |
| 币安已收盘行情与历史研究缓存 | `.local\binance-v2.sqlite`，以及 `.local` 下的 `binance-archive`、`nested`、`crypto-samples`、`hourly-pairs`、`calibrated` 等已有研究目录 |
| 导入的 CSV 与手动时段 | `.local` 中对应的 `file-*.json` 和同名 `.meta` 成对复制，另带 `hours.json` |
| 历史研究报告 | `交付` 下对应报告子目录，保留原目录名，包括名称中带 2.0 的目录 |

数据库应在正常停服后复制。若仍有同名 `-wal`、`-shm` 文件，先确认没有进程在写库，保留整组文件。不要带走旧电脑的 `venv` 或 `ashare_lib`，需要时在新电脑重装。个人接口参数和密钥在新机重新填写，不要把整个 `.local`、个人配置或密钥发给他人或提交到 GitHub。浏览器中的自选、偏好及日志与浏览器和访问地址绑定，复制项目目录不会迁移它们。

重新启动后核对 A 股最后日期、导入品种、研究样本，确认无误再停用旧目录。如有问题，停止新服务，回到原目录启动原版。升级时同样采用独立目录，保留原版备份。

## 可选的多年回测与研究报告

新安装没有开发机的行情、报告或历史交易。只需要查看原有结果时可按上节迁移。重新计算会更新同名报告，请先备份。首次下载包含多年分钟数据，耗时及占用空间随网络和行情量变化。保持网络和磁盘空间充足，上一条成功后再执行下一条。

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

## 常见故障与重新打包

| 现象 | 处理 |
| --- | --- |
| 双击立即关闭 | 先确认完整解压，重新运行「安装部署.bat」。若双击只打开文本，请检查 Windows 对 .bat 和 .cmd 文件的打开方式 |
| 提示找不到 Python | 确认安装标准版 Python x64，安装时保留 pip、venv，并启用 Python 启动器或加入 PATH |
| 缺少 DLL 或 DuckDB 无法加载 | 检查 Python 架构与安装完整性。若缺少 Visual C++ 运行库，从 [微软官方页面](https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist) 安装 x64 运行库，再重新部署 |
| 组件校验失败 | 重新取得完整的离线部署包。请勿跳过校验或混用其他版本的 wheels |
| 页面打不开、仍显示 2.0 | 看新窗口的实际地址，关掉旧服务，按 Ctrl+F5 刷新。请勿直接打开 web 目录的 HTML |
| 示例正常，在线市场空白 | 核对电脑时间、网络、数据商可用范围、授权和调用限额。推送失败会回退轮询，公开接口也不可用时只能读取已有缓存或导入文件 |
| 配置读取失败 | 检查文件扩展名、UTF-8、英文双引号、逗号和花括号。保留原配置备份再对照空白模板修改 |
| A 股没有全市场数据 | 核对组件版本、密钥和同步进度。首次同步完成后刷新列表，检查 A 股来源及数据末日 |
| 报告链接返回 404 | 先迁移相应的报告目录，或完成上节对应的研究实验 |

仅制作交付包时，在项目目录运行以下命令。首次打包需联网从 PyPI 下载两个 Windows 安装包，后续可复用 `tmp\win-wheels` 内的已校验缓存。打包程序按发布清单和空白模板取文件，解压复测后生成 `交付\缠图-2.1-Windows离线部署包.zip`。请只分享此压缩包，不要直接压缩正在使用的项目。

~~~bat
python -B -X utf8 tools\package_lab.py
~~~
