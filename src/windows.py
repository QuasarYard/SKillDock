"""Per-user shortcuts and a single lightweight read-only watcher."""
import hashlib
from pathlib import Path
import subprocess
import time
import sys

import win32api
import win32event
from win32com.client import Dispatch
from win32com.shell import shell, shellcon

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(sys.executable).with_name("pythonw.exe")
START = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_STARTUP, None, 0)) / "SkillDock 更新检查.lnk"
DESKTOP = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0)) / "SkillDock 技能管理器.lnk"
WORKER = str(ROOT / "src" / "watch.pyw")
WINDOW = str(ROOT / "src" / "SkillDock.pyw")
APP_ID = "SkillDock." + hashlib.sha256(str(ROOT).encode()).hexdigest()[:15]
RUNNING = "Local\\" + APP_ID + ".watcher"
STOP = "Local\\" + APP_ID + ".stop"


def arguments(target):
    return f'"{target}"'


def shortcut(path, target, description):
    if not EXE.is_file() or not Path(target).is_file():
        raise FileNotFoundError("找不到启动程序")
    link = Dispatch("WScript.Shell").CreateShortcut(str(path))
    args = arguments(target)
    if path.exists() and (Path(link.TargetPath) != EXE or link.Arguments != args):
        raise ValueError(f"同名快捷方式已存在，未覆盖 {path}")
    link.TargetPath = str(EXE)
    link.Arguments = args
    link.WorkingDirectory = str(ROOT)
    link.Description = description
    link.IconLocation = str(ROOT / "web" / "app.ico") + ",0"
    link.Save()


def active():
    try:
        handle = win32event.OpenMutex(0x00100000, False, RUNNING)
        handle.Close()
        return True
    except win32api.error:
        return False


def enabled():
    if not START.is_file():
        return False
    link = Dispatch("WScript.Shell").CreateShortcut(str(START))
    return Path(link.TargetPath) == EXE and link.Arguments == arguments(WORKER)


def launch():
    if not enabled() or active():
        return
    subprocess.Popen([str(EXE), str(WORKER)], cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def toggle(value):
    if value:
        shortcut(START, WORKER, "SkillDock · 登录后每 6 小时检查技能更新")
        launch()
    elif enabled():
        link = Dispatch("WScript.Shell").CreateShortcut(str(START))
        if Path(link.TargetPath) != EXE or link.Arguments != arguments(WORKER):
            raise ValueError("启动项已被修改，未删除")
        START.unlink()
        if active():
            stop = win32event.CreateEvent(None, True, False, STOP)
            win32event.SetEvent(stop)


if __name__ == "__main__":
    if "--desktop" in sys.argv:
        shortcut(DESKTOP, WINDOW, "打开 SkillDock 技能管理器")
        print(DESKTOP)
    if "--enable" in sys.argv:
        toggle(True)
        time.sleep(1)
    if "--disable" in sys.argv:
        toggle(False)
        time.sleep(.3)
    print("watcher", enabled(), active())
