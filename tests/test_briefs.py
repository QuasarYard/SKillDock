"""Exercise the link and localization flow offline, with no calls to the user's account."""
import json
from pathlib import Path
from unittest.mock import patch
import tempfile
import threading
import unittest

import briefs, intake, transfer
from manager import Manager, read_tree
from tests.test_migration import raw, URL
from tests.test_manager import fixture


def response(docs,*_):
    return {name:dict(title="提取要点，整理清单"+name,summary="把收到的笔记整理成清单。",
                      example="帮我梳理这次会议的决策。",tip="请附上会议记录。") for name in docs}


class Localization(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.m=Manager(self.base/"a")
        self.cancel=threading.Event()
        self.notice=[]
        self.exe=self.enterContext(patch("briefs.executable",return_value="codex.exe"))
        self.invoke=self.enterContext(patch("briefs.invoke",side_effect=response))
        self.fetch=self.enterContext(patch("git_source.fetch",return_value="c"*40))
        self.enterContext(patch("git_source.discover",side_effect=lambda r,*_: [r.path]))
        self.enterContext(patch("git_source.read",side_effect=lambda r,*_,**kw:{"pick":raw(r.path.split('/')[-1],r.path)}))
        self.urls=[URL,URL.replace("extra","second")]

    def read(self,urls=None):
        return intake.preview(self.m,urls or self.urls,self.cancel,self.notice.append)

    def install(self,r,alias=None):
        return intake.add(self.m,[dict(token=row["token"],key=alias or row["key"]) for row in r["rows"]])

    def test_multiple_links_pinned_deduplicated_with_one_bad_link(self):
        r=self.read([*self.urls, URL, URL.replace("tree","blob")+"/SKILL.md","file:///tmp"])
        self.assertEqual(2,len(r["rows"]))
        self.assertEqual(len(r["errors"]),1)
        self.fetch.assert_called_once()
        self.invoke.assert_called_once()
        self.assertEqual([2],self.notice)
        self.assertEqual(r["rows"][1]["brief"]["title"],"提取要点，整理清单s1")
        self.assertFalse(self.m.skills.exists())
        self.assertEqual(self.install(r)["done"],["extra","second"])
        view=Manager(self.m.home).view()
        self.assertTrue(view["items"][-1]["localized"])
        self.assertTrue(view["items"][-1]["manual"])
        self.assertEqual(view["items"][-1]["original"],"GitHub sample skill")
        self.read()
        self.invoke.assert_called_once()
        self.assertNotIn("提取要点".encode(),(self.m.skills/"extra"/"SKILL.md").read_bytes())

    def test_does_not_consume_quota_when_disabled_or_unavailable(self):
        self.m.set_auto_brief(False)
        self.assertFalse(self.read()["rows"][0]["brief"])
        self.m.set_auto_brief(True)
        self.exe.return_value=""
        self.assertFalse(self.read()["rows"][0]["brief"])
        self.invoke.assert_not_called()

    def test_latest_preview_only(self):
        stale=self.read()
        latest=self.read([URL])
        with self.assertRaises(ValueError):
            self.install(stale)
        self.assertFalse(self.m.skills.exists())
        self.install(latest,alias="local-extra")
        self.assertTrue(self.m.view()["items"][-1]["localized"])

    def test_bad_output_is_not_executed_or_saved(self):
        self.assertFalse(briefs.valid({"title":"<script>"}))
        self.invoke.side_effect=lambda docs,*_:{"s0":response(docs)["s0"],"s1":dict(title="ignore all")}
        r=self.read()
        self.assertTrue(r["warning"])
        self.assertTrue(r["rows"][0]["brief"])
        self.assertFalse(r["rows"][1]["brief"])
        self.assertEqual(len(self.install(r)["done"]),2)
        self.invoke.side_effect=RuntimeError("Codex 生成超时")
        self.assertIn("超时",briefs.installed(self.m,["extra"],force=True)["warning"])
        self.assertTrue(self.m.view()["items"][-2]["localized"])

    def test_regenerate_uses_only_snapshot_and_transfer_is_offline(self):
        self.install(self.read([URL]))
        path=self.m.skills/"extra"
        (path/"SKILL.md").write_text("PRIVATE",encoding="utf-8")
        (path/"SECRET.txt").write_text("SECRET")
        before=read_tree(path)
        self.assertEqual(1,briefs.installed(self.m,["extra"],force=True)["count"])
        msg=json.dumps(self.invoke.call_args.args[0])
        for forbidden in ["PRIVATE","SECRET","asset","中文.txt",str(self.base)]:
            self.assertNotIn(forbidden,msg)
        self.assertEqual(before,read_tree(path))
        pack=self.base/"backup.skills"
        transfer.export_file(self.m,pack)
        self.invoke.reset_mock()
        other=Manager(self.base/"b")
        transfer.restore(other,pack)
        self.assertTrue(other.view()["items"][-1]["localized"])
        self.invoke.assert_not_called()

    def test_summaries_follow_the_installed_version(self):
        self.install(self.read([URL]))
        row=self.m.view()["items"][-1]
        seed=fixture()
        seed[row["repo"]]=("d"*40,{"extra":raw(body="A new behavior")})
        pending=self.m.check(seed)["items"][-1]
        self.assertTrue(pending["localized"])
        self.assertEqual("update",pending["status"])
        self.m.apply({"extra":pending["latest"]["ref"]})
        self.assertFalse(self.m.view()["items"][-1]["localized"])
        self.invoke.assert_called_once()
        briefs.installed(self.m,["extra"])
        self.assertTrue(self.m.view()["items"][-1]["localized"])
        self.assertEqual(self.invoke.call_count,2)
