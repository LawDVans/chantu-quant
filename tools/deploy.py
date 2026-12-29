"""Install ChanDesk into this copy of the project. No global pip changes."""
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ("app.py", "web/index.html", "web/app.js", "browser_lifetime.py",
            "行情接口模板.json", "requirements.txt", "启动缠图.cmd")


def supported():
    return (sys.implementation.name == "cpython" and sys.version_info >= (3, 11)
            and sysconfig.get_platform() == "win-amd64"
            and not sysconfig.get_config_var("Py_GIL_DISABLED"))


def prepare(root):
    for name in REQUIRED:
        if not (root / name).is_file():
            raise ValueError(f"缺少 {name}，请重新完整解压。")
    template = (root / "行情接口模板.json").read_bytes()
    json.loads(template.decode("utf-8-sig"))
    local = root / ".local"
    local.mkdir(exist_ok=True)
    with tempfile.TemporaryFile(dir=local):
        pass
    # Do not read or replace an existing configuration, key or database.
    for path, data in ((root / "行情接口配置.json", template),
                       (local / "同花顺API密钥.txt", b"")):
        try:
            with path.open("xb") as handle:
                handle.write(data)
        except FileExistsError:
            if not path.is_file():
                raise ValueError(f"请检查文件路径 {path.name}。") from None


def install_args(root):
    wheels = root / "wheels"
    source = ["--no-index", "--find-links", str(wheels)] if wheels.is_dir() else [
        "--index-url", "https://pypi.org/simple"]
    return ["-m", "pip", "--isolated", "--disable-pip-version-check", "install",
            "--no-deps", "--only-binary=:all:", "--require-hashes", "--no-input",
            *source, "-r", str(root / "requirements.txt")]


def verify():
    # Run inside the new environment with the same import path as app.py.
    sys.path.insert(0, str(ROOT))
    import app
    import sqlite3
    with tempfile.TemporaryDirectory(dir=ROOT / ".local") as folder:
        parquet = Path(folder) / "check.parquet"
        duckdb = app.ashare.loader()
        db = duckdb.connect(":memory:")
        try:
            db.execute("COPY (SELECT 42 AS n) TO ? (FORMAT PARQUET)", [str(parquet)])
            if db.execute("SELECT n FROM read_parquet(?)", [str(parquet)]).fetchone() != (42,):
                raise ValueError("Parquet 读取失败")
        finally:
            db.close()
        print(f"DuckDB {duckdb.__version__}、SQLite {sqlite3.sqlite_version} 和网页模块检查通过。")


def deploy():
    print(f"[1/4] Python {sys.version.split()[0]} x64。检查文件并准备空白配置…", flush=True)
    prepare(ROOT)
    print("[2/4] 准备本项目独立的 Python 环境…", flush=True)
    env = ROOT / ".local" / "venv"
    python = env / "Scripts" / "python.exe"
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-m", "venv", str(env)],
                   cwd=ROOT, check=True)
    command = [str(python), "-I", "-B", "-X", "utf8"]
    if (ROOT / "wheels").is_dir():
        print("[3/4] 从交付包离线安装 A 股数据组件…", flush=True)
    else:
        print("[3/4] 源码版需联网，从 PyPI 安装 A 股数据组件…", flush=True)
    subprocess.run(command + install_args(ROOT), cwd=ROOT, check=True)
    print("[4/4] 验证网页、数据库和 A 股数据读取功能…", flush=True)
    subprocess.run(command + [str(Path(__file__).resolve()), "--verify"], cwd=ROOT, check=True)


if __name__ == "__main__":
    if not supported():
        sys.exit("需要标准版 CPython 3.11 或更高版本，Windows x64。")
    if sys.argv[1:] == ["--check-python"]:
        sys.exit(0)
    if sys.argv[1:] == ["--verify"]:
        verify()
        sys.exit(0)
    try:
        deploy()
    except subprocess.CalledProcessError as exc:
        if "venv" in exc.cmd:
            sys.exit("请先关闭缠图，确认有写入权限，并使用含 pip、venv 的完整版 Python。")
        if "--verify" in exc.cmd:
            sys.exit("组件自检失败。请检查上方报错及 Windows 运行库，参见 Windows部署指南.md。")
        if "--no-index" in exc.cmd:
            sys.exit("离线组件安装失败。请检查 wheels 文件夹是否完整，关闭缠图后重试。")
        sys.exit("在线安装失败。请检查 PyPI 网络连接，或改用含 wheels 的离线交付包。")
    except (ValueError, OSError) as exc:
        sys.exit(f"无法准备项目文件。请检查解压目录和写入权限。\n{exc}")
