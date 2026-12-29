"""Native window. Only the bundled local page can access the narrow Qt bridge."""
import json
from pathlib import Path
import sys
import threading

from PySide6.QtCore import QObject, QUrl, QRunnable, QThreadPool, Signal, Slot, Qt
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QApplication, QMainWindow, QFileDialog
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from manager import Manager
import briefs
import intake
import local_skills
import shared
import sources
import doclinks
import transfer
import windows

ROOT = Path(__file__).resolve().parents[1] / "web"
INDEX = QUrl.fromLocalFile(str(ROOT / "index.html"))


class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main_frame):
        return url == INDEX

    def createWindow(self, kind):
        return None

    def javaScriptConsoleMessage(self, level, msg, line, source):
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            print("UI error", line, msg, file=sys.stderr)


class Work(QRunnable):
    def __init__(self, bridge, op, expected):
        super().__init__()
        self.bridge, self.op, self.expected = bridge, op, expected

    def run(self):
        result = {"op": self.op}
        m = self.bridge.manager
        def notify(count):
            self.bridge.summarizing.emit(count)
        try:
            if self.op == "check":
                self.bridge.manager.check()
            elif self.op == "install":
                result.update(self.bridge.manager.install_missing())
            elif self.op == "pull":
                result.update(self.bridge.manager.pull())
            elif self.op == "preview":
                result.update(intake.preview(m,self.expected["urls"],self.bridge.cancel,notify))
            elif self.op == "add":
                result.update(intake.add(m,self.expected["picks"]))
            elif self.op == "addGlobal":
                result.update(shared.add_link(m,self.expected["picks"]))
            elif self.op == "installGlobal":
                result.update(shared.install(m,self.expected["keys"]))
            elif self.op == "review":
                result.update(shared.preview(m,self.expected["action"],self.expected["keys"]))
            elif self.op == "manage":
                result.update(shared.confirm(m,self.expected,self.bridge.cancel,notify))
            elif self.op == "scan":
                result.update(local_skills.scan(m))
            elif self.op == "bindLocal":
                result.update(local_skills.scan(m,self.expected["key"],doclinks.github(self.expected["url"]).url))
            elif self.op == "localBrief":
                keys=self.expected["keys"]
                if not isinstance(keys,list) or not keys:
                    raise ValueError("请先选择本机技能。")
                notify(len(keys))
                result.update(local_skills.summarize(m,keys,self.bridge.cancel,self.expected.get("force") is True))
            elif self.op == "brief":
                keys=self.expected["keys"]
                if not isinstance(keys,list) or not 1<=len(keys)<=intake.LIMIT:
                    raise ValueError("每次最多生成 20 条简述。")
                notify(len(keys))
                result.update(briefs.installed(m,keys,self.bridge.cancel,force=self.expected.get("force") is True))
            elif self.op == "location":
                result.update(self.bridge.manager.change_location(self.expected["path"]))
            elif self.op == "export":
                result.update(transfer.export_file(self.bridge.manager,self.expected["path"]))
            elif self.op == "import":
                result.update(transfer.restore(self.bridge.manager,self.expected["path"]))
            else:
                result.update(self.bridge.manager.apply(self.expected))
            if self.op in ("apply","pull","install","installGlobal") and result.get("done"):
                state=m.load()
                keys=[k for k in result["done"] if k in state.get("custom",{}) and
                      not briefs.cached(m,state["installed"][k].get("briefRef"))]
                if keys and state.get("autoBrief",True) and briefs.executable():
                    notify(len(keys))
                    try:
                        result.update(briefs.installed(m,keys,self.bridge.cancel))
                    except Exception:
                        result["warning"]="可稍后在详情中生成中文简述。"
        except Exception as exc:
            result["error"] = str(exc)
        self.bridge.completed.emit(json.dumps(result))


class Bridge(QObject):
    completed = Signal(str)
    event = Signal(str)
    summarizing = Signal(int)

    def __init__(self, manager, parent):
        super().__init__(parent)
        self.manager = manager
        self.busy = ""
        self.chosen = {}
        self.cancel = threading.Event()
        self.completed.connect(self.finished)

    @Slot(str)
    def finished(self, payload):
        self.busy = ""
        self.event.emit(payload)

    @Slot(str, result=str)
    def request(self, raw):
        try:
            p = json.loads(raw)
            op, key = p["op"], p.get("key")
            m = self.manager
            result = {}
            if op == "state":
                result = dict(m.view(), watch=windows.enabled(), running=windows.active(), busy=self.busy)
            elif op == "choose":
                kind=p.get("kind")
                if kind=="location":
                    path=QFileDialog.getExistingDirectory(self.parent(),"选择技能存放目录",str(m.skills))
                elif kind=="export":
                    path,_=QFileDialog.getSaveFileName(self.parent(),"导出离线换机包",str(windows.DESKTOP.parent/"SkillDock.skills"),"技能换机包 (*.skills)")
                elif kind=="import":
                    path,_=QFileDialog.getOpenFileName(self.parent(),"选择可信来源的换机包","","技能换机包 (*.skills)")
                else:
                    raise ValueError("无效的文件选择操作")
                self.chosen[kind]=path
                result={"path":path}
            elif op in ("check", "apply", "install", "pull","preview","add","import","export","location","brief","localBrief","scan","bindLocal","addGlobal","installGlobal","review","manage"):
                if self.busy:
                    raise RuntimeError("操作仍在进行，请稍后再试")
                expected=p.get("expected",{})
                if op in ("import","export","location"):
                    path=self.chosen.pop(op,None)
                    if not path or expected.get("path")!=path:
                        raise ValueError("请重新选择文件或目录")
                self.busy = op
                self.cancel.clear()
                QThreadPool.globalInstance().start(Work(self, op, expected))
            elif op == "skipBrief":
                self.cancel.set()
            elif op == "autoBrief":
                m.set_auto_brief(p["value"])
            elif op == "diff":
                result = {"rows": m.diff(key)}
            elif op in ("folder", "source", "backups"):
                local=local_skills.discover(m)[0].get(key) if key else None
                if op == "source":
                    if local:
                        info=local_skills.row(m,m.load(),local)
                        if not info["tracked"]:
                            raise ValueError("该技能没有已核实的上游地址")
                        url=QUrl(info["url"])
                    elif key in sources.catalog(m.load()):
                        url = QUrl(m.skill(key).public()["url"])
                    else:
                        url = QUrl(shared.catalog(m)[key]["url"])
                else:
                    path = m.data / "backups" if op == "backups" else m.skills
                    if op == "folder" and key:
                        path = local.path if local else path / m.skill(key).key
                    if not path.is_dir() or path.is_symlink() or path.is_junction():
                        raise ValueError("目录不存在或为链接")
                    url = QUrl.fromLocalFile(str(path))
                if not QDesktopServices.openUrl(url):
                    raise RuntimeError("无法打开该位置")
            elif op == "copy":
                QApplication.clipboard().setText(str(p["text"])[:4096])
            elif op == "watch":
                windows.toggle(bool(p["value"]))
            elif op == "gitOnly":
                m.set_git_only(p["value"])
            else:
                raise ValueError("未知操作")
            return json.dumps(result, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": str(exc) or type(exc).__name__})


class MainWindow(QMainWindow):
    def __init__(self, manager):
        super().__init__()
        self.setWindowTitle("SkillDock  ·  Codex 技能管理器")
        self.setWindowIcon(QIcon(str(ROOT / "logo.svg")))
        self.setMinimumSize(1010, 650)
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1380, screen.width()-48), min(900, screen.height()-66))
        self.move(screen.center() - self.rect().center())
        self.web = QWebEngineView(self)
        self.setCentralWidget(self.web)
        self.profile = QWebEngineProfile(self)
        self.page = LocalPage(self.profile, self.web)
        self.web.setPage(self.page)
        self.web.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        settings = self.web.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, False)
        self.channel = QWebChannel(self.page)
        self.bridge = Bridge(manager, self)
        self.channel.registerObject("backend", self.bridge)
        self.page.setWebChannel(self.channel)
        self.web.load(INDEX)

    def closeEvent(self, event):
        if self.bridge.busy:
            self.bridge.cancel.set()
        if self.bridge.busy in ("apply", "install", "pull","import","add","export","location","manage","installGlobal","addGlobal"):
            event.ignore()
            return
        if self.bridge.busy:
            self.hide()
            event.ignore()
            self.bridge.event.connect(lambda _: self.close() if self.isHidden() else None)
            return
        super().closeEvent(event)


def main():
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(windows.APP_ID)
    app = QApplication(sys.argv)
    app.setApplicationName("SkillDock")
    socket = QLocalSocket()
    socket.connectToServer(windows.APP_ID)
    if socket.waitForConnected(700):
        socket.write(b"activate")
        socket.waitForBytesWritten(500)
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(windows.APP_ID):
        raise RuntimeError(server.errorString())
    manager = Manager()
    windows.launch()
    win = MainWindow(manager)
    def activate():
        client = server.nextPendingConnection()
        if client:
            client.deleteLater()
        if win.isMinimized():
            win.showNormal()
        win.show()
        win.raise_()
        win.activateWindow()
    server.newConnection.connect(activate)
    win.show()
    return app.exec()
