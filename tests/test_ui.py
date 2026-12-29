"""Native Qt WebChannel test with a disposable Codex home and real UI buttons."""
from pathlib import Path
import gc
import shiboken6
import tempfile
import time
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QThreadPool

from desktop import MainWindow
from manager import Manager
from tests.test_manager import fixture,install,pending


class DesktopTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.m = Manager(Path(self.temp.name))
        self.m.set_auto_brief(False)
        install(self.m)
        self.m.check(pending())
        self.w = MainWindow(self.m)
        self.w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.w.show()
        self.wait("typeof data!=='undefined' && data && rows.length===20")
        self.addCleanup(self.close_window)
        self.addCleanup(self.finish_work)

    def close_window(self):
        # Destroy the page and profile on the main thread before a subsequent worker runs GC.
        self.w.close()
        shiboken6.delete(self.w)
        self.app.processEvents()
        gc.collect()

    def finish_work(self):
        while QThreadPool.globalInstance().activeThreadCount():
            self.app.processEvents()
            time.sleep(.01)

    def js(self, expression):
        found = []
        self.w.page.runJavaScript(expression,found.append)
        end = time.monotonic()+4
        while not found and time.monotonic()<end:
            self.app.processEvents()
            time.sleep(.005)
        self.assertTrue(found,expression)
        return found[0]

    def wait(self, expression):
        end=time.monotonic()+6
        while time.monotonic()<end:
            if self.js(expression): return
            self.app.processEvents()
            time.sleep(.03)
        self.fail(expression + str(self.js("[rows.length,busy,document.body.innerText.slice(-200)]")))

    def click(self,selector):
        self.assertTrue(self.js(f"!!document.querySelector({selector!r})"),selector)
        self.js(f"document.querySelector({selector!r}).click()")

    def snap(self,name):
        import os
        if os.getenv("SKILLDOCK_CAPTURE"):
            QTest.qWait(350)
            self.w.web.grab().save(str(Path(os.environ["SKILLDOCK_CAPTURE"])/name))

    def test_desktop(self):
        self.click('[data-key="auto"]')
        self.assertEqual("tdd",self.js("selected"))
        self.click('[data-key="manual"]')
        self.assertEqual(14,self.js("rows.length"))
        self.js("$('#search').value='TDD';$('#search').dispatchEvent(new Event('input'))")
        self.assertTrue(self.js("rows.some(i=>i.key==='tdd-bugfix') && rows.some(i=>i.key==='tdd')"))
        self.click('[data-act="clear"]')
        self.click('[data-key="all"]')
        self.click('[data-key="grill-me"]')
        self.click('[data-key="usage"]')
        with patch.object(QApplication,"clipboard") as cb:
            self.click('[data-act="copy"]')
            self.wait("!$('#toast').hidden")
            self.assertTrue(cb.return_value.setText.call_args.args[0].startswith("$grill-me "))
        self.click('[data-act="dep"]')
        self.assertEqual("grilling",self.js("selected"))
        self.click('[data-key="pending"]')
        self.assertEqual(3,self.js("rows.length"))
        self.wait("document.querySelector('pre') && document.querySelector('pre').textContent.includes('+updated')")
        self.snap("test-update.png")
        self.click('[data-act="update"]')
        self.click('[data-act="close"]')
        self.assertEqual(3,self.js("rows.length"))
        self.click('[data-act="batch"]')
        self.assertEqual(3,self.js("document.querySelectorAll('dialog .record').length"))
        self.click('[data-act="confirm"]')
        self.wait("rows.length===0 && busy===''")
        self.assertTrue(all(i['status']=='current' for i in self.m.view()['items']))
        self.click('[data-act="history"]')
        self.assertTrue(self.js("!document.querySelector('[data-act=backups]').disabled"))
        self.click('[data-act="close"]')
        self.click('[data-act="settings"]')
        self.assertTrue(self.js("!!document.querySelector('[role=switch]')"))
        self.click('[data-act="gitOnly"]')
        self.wait('data.gitOnly')
        self.assertTrue(self.m.view()["gitOnly"])
        self.click('[data-act="close"]')
        self.click('[data-key="all"]')
        self.w.resize(1010,650)
        self.click('[data-key="improve-codebase-architecture"]')
        self.snap("test-small.png")
        self.assertTrue(self.js("Array.from(document.querySelectorAll('#sidebar,#rows,#inspector')).every(n=>n.clientWidth>=n.scrollWidth)"))
        with patch.object(self.m, "check", side_effect=lambda: Manager.check(self.m, fixture(4))):
            self.click('#check')
            self.wait("!busy && list('pending').length===3")
        self.assertTrue(self.js("!!document.querySelector('[data-key=pending] .counter')"))

    def test_one_click_from_clean_machine(self):
        clean=Manager(Path(self.temp.name)/"全新环境")
        self.w.bridge.manager=clean
        self.js("void load()")
        self.wait("!!document.querySelector('[data-act=install]')")
        self.snap("first-open.png")
        self.click('[data-act=install]')
        self.wait("data.items.every(i=>i.status==='bundled') && !busy")
        self.assertEqual(20, len(clean.load()["installed"]))
        self.assertTrue(self.js("$('#onboarding').hidden"))
        with patch.object(clean,"check",side_effect=lambda:Manager.check(clean,pending())):
            self.click('#pull')
            self.wait("data.items.every(i=>i.status==='current') && !busy")
        self.assertTrue(all(i["status"]=="current" for i in clean.view()["items"]))

    def test_local_scan_bind_and_summarize(self):
        from tests.test_migration import raw
        from tests.test_briefs import response
        from manager import write_tree
        write_tree(self.m.skills/"extra",raw())
        with patch("briefs.executable",return_value="codex.exe"),patch("briefs.invoke",side_effect=response), \
             patch("local_skills.remote_files",return_value=("c"*40,raw(),"git")):
            self.click('[data-act=view][data-key=local]')
            self.click('[data-act=scan]')
            self.wait("!!$('.localStats') && !busy")
            self.assertEqual(21,self.js("rows.length"))
            self.click('[data-act=close]')
            self.click('[data-act=localMissing]')
            self.click('#generateLocal')
            self.wait("getItem('extra').localized && !busy")
            self.click('[data-act=select][data-key=extra]')
            self.click('[data-act=bindLocal]')
            self.js("$('#bindUrl').value='https://github.com/example/extra'")
            self.click('[data-act=verifyLocal]')
            self.wait("getItem('extra').tracked && !busy")
            self.click('[data-act=localGroup][data-key=tracked]')
            self.assertEqual(21,self.js("rows.length"))
            self.assertEqual("current",self.js("getItem('extra').status"))
            self.click('[data-act=localGroup][data-key=local]')
            self.assertEqual(1,self.js("rows.length"))

    def test_share_and_delete_selection(self):
        from manager import write_tree
        from tests.test_migration import raw
        for name in ("alpha","beta"):
            write_tree(self.m.skills/name,raw(name))
        self.js("void load()")
        self.wait("list('local').length===22 && list('all').length===20")
        self.click('[data-act=view][data-key=local]')
        self.click('[data-act=localGroup][data-key=local]')
        self.click('[data-act=markAll]')
        self.click('[data-act=promote]')
        self.wait("!!$('#manageSelected') && !busy")
        self.assertTrue(self.js("$('#manageSelected').disabled"))
        self.click('.allowFiles[value=alpha]')
        self.snap("file-consent.png")
        self.click('#manageSelected')
        self.wait("!busy && active==='all' && list('all').length===21")
        self.assertTrue(self.js("getItem('alpha').shared && !getItem('beta').shared"))
        self.click('[data-act=view][data-key=local]')
        self.click('[data-pick=alpha]')
        self.click('[data-act=removeLocal]')
        self.wait("!!$('#manageSelected') && !busy")
        self.assertTrue(self.js("$('#modal').innerText.includes('永久删除')"))
        self.click('#manageSelected')
        self.wait("!busy && getItem('alpha').libraryOnly && list('local').length===21")
        self.assertFalse((self.m.skills/"alpha").exists())
        self.assertTrue((self.m.skills/"beta").exists())
        self.click('[data-act=view][data-key=all]')
        self.click('[data-pick=alpha]')
        self.click('[data-act=installMarked]')
        self.wait("!busy && getItem('alpha').exists")
        self.assertTrue((self.m.skills/"alpha/SKILL.md").exists())
        self.click('[data-pick=alpha]')
        self.click('[data-act=unshare]')
        self.wait("!!$('#manageSelected') && !busy")
        self.click('#manageSelected')
        self.wait("!busy && !getItem('alpha').shared")
        self.assertTrue((self.m.skills/"alpha/SKILL.md").exists())

    def test_global_from_readme(self):
        from tests.test_migration import raw, URL
        link=URL.replace("/tree/","/blob/")+"/README.md"
        with patch('git_source.fetch',return_value='a'*40),patch('git_source.discover',return_value=['library/extra']),patch('git_source.read',return_value={'pick':raw()}):
            self.click('#newSkill')
            self.js(f"$('#githubUrl').value={link!r}")
            self.click('[data-act=preview]')
            self.wait("!!$('#callName')")
            self.click('[data-act=addGlobal]')
            self.wait("!busy && selected==='extra' && getItem('extra').libraryOnly")
            self.assertFalse((self.m.skills/"extra").exists())
            self.assertTrue(self.js("$('#inspector').innerText.includes('example/tools')"))
            self.click('[data-act=installOne]')
            self.wait("!busy && getItem('extra').exists && getItem('extra').shared")
            self.assertEqual(1,self.js("list('custom').length"))

    def test_multilink_briefs_and_retry(self):
        from tests.test_migration import raw, URL
        from tests.test_briefs import response
        links=URL+"\n"+URL.replace("extra","second")
        with patch('briefs.executable',return_value='codex.exe'),patch('briefs.invoke',side_effect=response) as ai, \
             patch('git_source.fetch',return_value='a'*40),patch('git_source.discover',side_effect=lambda r,*a:[r.path]), \
             patch('git_source.read',side_effect=lambda r,*a,**kw:{"pick":raw(r.path.split('/')[-1],r.path)}):
            self.js("void load()")
            self.wait("data.codex==='codex.exe'")
            self.click('#newSkill')
            self.click('[data-act=autoBrief]')
            self.wait("data.autoBrief")
            self.js(f"$('#githubUrl').value={links!r}; $('#githubUrl').dispatchEvent(new Event('paste'))")
            self.wait("document.querySelectorAll('.candidate').length===2")
            self.assertIn("提取要点",self.js("$('#modal').innerText"))
            self.assertEqual(1,ai.call_count)
            self.click('[data-act=add]')
            self.wait("active==='custom' && rows.length===2 && !busy")
            self.assertIn("提取要点",self.js("$('#rows').innerText"))
            self.assertIn("Codex 中文简述",self.js("$('#inspector').innerText"))
            self.click('[data-act=brief]')
            self.wait("!busy && !$('#modal').open")
            self.assertEqual(2,ai.call_count)
            self.assertTrue(self.js("getItem('extra').localized"))

    def test_add_export_and_import(self):
        from tests.test_migration import raw, URL
        self.click('#newSkill')
        self.js(f"$('#githubUrl').value={URL!r}")
        with patch('git_source.fetch',return_value='a'*40),patch('git_source.discover',return_value=['library/extra']),patch('git_source.read',return_value={'pick':raw()}):
            self.click('[data-act=preview]')
            self.wait("!!$('#callName')")
        self.snap("add.png")
        self.click('[data-act=add]')
        self.wait("selected==='extra' && active==='custom' && !busy")
        self.assertTrue(self.js("document.querySelector('#inspector').innerText.includes('example/tools')"))
        self.assertTrue(self.js("$('#sidebar').innerText.includes('example/tools')"))
        self.assertEqual(1,self.js("list(getItem('extra').repo).length"))
        dest=Path(self.temp.name)/'SkillDock.skills'
        self.click('[data-act=transfer]')
        self.snap("transfer.png")
        with patch('desktop.QFileDialog.getSaveFileName',return_value=(str(dest),'')):
            self.click('[data-key=export]')
            self.wait("$('#modal').innerText.includes('已导出')")
        self.assertTrue(dest.is_file())
        self.click('[data-act=close]')
        self.click('[data-act=transfer]')
        with patch('desktop.QFileDialog.getOpenFileName',return_value=(str(dest),'')):
            self.click('[data-key=import]')
            self.wait("!!$('[data-act=execute]')")
            self.click('[data-act=execute]')
            self.wait("$('#modal').innerText.includes('导入结果')")
        self.click('[data-act=close]')
        self.click('[data-act=settings]')
        with patch('desktop.QFileDialog.getExistingDirectory',return_value=str(Path(self.temp.name)/'new')):
            self.click('[data-key=location]')
            self.wait("!!$('[data-act=execute]')")
            self.click('[data-act=execute]')
            self.wait("data.path.endsWith('new') && !busy")
        self.assertTrue((self.m.home/'skills/extra').is_junction())


if __name__ == '__main__':
    unittest.main()
