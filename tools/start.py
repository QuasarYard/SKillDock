"""Prepare a private Python environment and start the Windows source edition."""
from pathlib import Path
import os
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv-source"
PY = ENV / "Scripts/python.exe"
GUI = ENV / "Scripts/pythonw.exe"
ENTRY = ROOT / "src/SkillDock.pyw"
REQUIREMENTS = ROOT / "requirements.txt"

PROBE = """
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
import sys
try:
    for line in Path('requirements.txt').read_text(encoding='utf-8').splitlines():
        line=line.strip()
        if line and not line.startswith('#'):
            name, pin = line.split('==')
            if version(name) != pin:
                sys.exit(1)
    import yaml, win32api
    from PySide6.QtWebEngineWidgets import QWebEngineView
except (ImportError, PackageNotFoundError, OSError):
    sys.exit(1)
"""


def ready():
    return (PY.is_file() and GUI.is_file() and
            subprocess.run([str(PY), "-I", "-c", PROBE], cwd=ROOT).returncode == 0)


def prepare():
    if not PY.is_file():
        print("正在创建独立的 Python 环境…", flush=True)
        venv.EnvBuilder(with_pip=True).create(ENV)
    if not ready():
        print("正在安装项目依赖…", flush=True)
        subprocess.run([str(PY), "-m", "pip", "install", "--disable-pip-version-check",
                        "--only-binary=:all:", "--no-input", "-r", str(REQUIREMENTS)],
                       cwd=ROOT, check=True)
        if not ready():
            raise RuntimeError("项目依赖未通过校验，请检查 Python 版本和 .venv-source 目录。")


def main(args):
    if os.name != "nt" or sys.version_info[:2] != (3,13) or sys.maxsize<=2**32:
        print("请安装 Windows 64 位 Python 3.13。")
        return 1
    prepare()
    if args == ["--prepare"]:
        print("SkillDock 运行环境已就绪。")
        return 0
    if args == ["--test"]:
        return subprocess.call([str(PY), "-X", "utf8", "-m", "unittest", "-v"], cwd=ROOT)
    if args:
        if args[0] not in ("--install", "--check", "--pull", "--disable-watch"):
            print("支持的命令有 --prepare、--test、--install、--check、--pull 和 --disable-watch。")
            return 2
        return subprocess.call([str(PY), "-X", "utf8", str(ENTRY), *args], cwd=ROOT)
    subprocess.Popen([str(GUI), str(ENTRY)], cwd=ROOT, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


if __name__=="__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError,RuntimeError,subprocess.CalledProcessError) as exc:
        print("启动失败。",exc)
        raise SystemExit(1)
