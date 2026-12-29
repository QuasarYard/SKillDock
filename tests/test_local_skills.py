import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from manager import Manager,read_tree,write_tree
from tests.test_manager import fixture
from tests.test_migration import raw
from tests.test_briefs import response
import local_skills as local
import git_source
import transfer

URL="https://github.com/owner/extra"
FIRST="a"*40
LAST="b"*40


class ExistingSkills(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base=Path(t.name)
        self.m=Manager(self.base/"codex")
        self.path=self.m.skills/"extra"
        write_tree(self.path,raw())
        self.remote=self.enterContext(patch("local_skills.remote_files",return_value=(FIRST,raw(),"git")))

    def bind(self):
        return local.scan(self.m,"extra",URL)

    def item(self):
        return next(i for i in self.m.view()["items"] if i["key"]=="extra")

    def test_scope_dedup_and_disabled(self):
        write_tree(self.m.skills/".system/protected",raw("protected"))
        write_tree(self.m.home/"plugins/cache/p",raw("plugin"))
        write_tree(self.base/".agents/skills/note",raw("note"))
        (self.m.home/"config.toml").write_text("[[skills.config]]\npath = "+json.dumps(str(self.path/"SKILL.md"))+"\nenabled = false")
        self.m.install_missing()
        rows,issues=local.rows(self.m,self.m.load())
        self.assertEqual(["extra","note"],[i["key"] for i in rows])
        self.assertFalse(issues)
        self.assertTrue(self.item()["disabled"])
        self.assertTrue(self.item()["manual"])
        self.assertFalse(self.item()["tracked"])
        self.remote.assert_not_called()

    def test_only_metadata_no_body_no_local_file_edit(self):
        before=read_tree(self.path)
        with patch("briefs.invoke",side_effect=response) as ai:
            local.summarize(self.m,["extra"],threading.Event())
        self.assertEqual(ai.call_args.args[0],{"s0":{"name":"extra","description":"GitHub sample skill"}})
        self.assertTrue(self.item()["localized"])
        self.assertEqual(before,read_tree(self.path))
        self.assertEqual(self.item()["status"],"local")

    def test_binding_checks_every_file_and_does_not_adopt_modified_content(self):
        (self.path/"secret").write_text("private")
        with self.assertRaises(ValueError):
            self.bind()
        self.assertFalse(self.item()["tracked"])
        self.assertEqual(self.bind_if_invalid(),False)
        self.assertTrue((self.path/"secret").exists())

    def bind_if_invalid(self):
        with self.assertRaises(ValueError):
            local.scan(self.m,"extra","file:///not-github")
        return self.item()["tracked"]

    def test_lock_without_upstream_confirmation_is_a_hint(self):
        (self.m.home/".skill-lock.json").write_text(json.dumps({"skills":{"extra":{"source":"owner/extra","sourceType":"github"}}}))
        self.remote.return_value=(LAST,raw(body="New content"),"git")
        result=local.scan(self.m)
        self.assertEqual(result["tracked"],0)
        self.assertEqual(self.item()["status"],"candidate")
        self.assertEqual(self.item()["candidate"],URL)
        self.remote.return_value=(FIRST,raw(),"git")
        self.assertEqual(local.scan(self.m)["tracked"],1)
        self.assertEqual(self.item()["status"],"current")

    def test_local_folder_update_and_backup(self):
        self.bind()
        self.remote.return_value=(LAST,raw(body="Updated"),"git")
        self.m.check(fixture())
        row=self.item()
        self.assertEqual(row["status"],"update")
        self.assertIn("+Updated",self.m.diff("extra")[0]["diff"])
        self.assertEqual(self.m.apply({"extra":row["latest"]["ref"]})["done"],["extra"])
        self.assertEqual(read_tree(Path(self.m.load()["history"][0]["backup"])),raw())
        self.assertEqual(self.item()["status"],"current")
        self.assertIn(b"Updated",(self.path/"SKILL.md").read_bytes())

    def test_local_modification_blocks_update_and_portable_export_excludes_changes(self):
        self.bind()
        self.remote.return_value=(LAST,raw(body="Updated"),"git")
        self.m.check(fixture())
        update=self.item()
        (self.path/"private").write_bytes(b"private")
        self.assertEqual(self.item()["status"],"modified")
        self.assertIn("extra",self.m.apply({"extra":update["latest"]["ref"]})["failed"])
        self.assertTrue((self.path/"private").is_file())
        write_tree(self.m.skills/"untracked",raw("untracked"))
        package=self.base/"test.skills"
        self.assertEqual(transfer.export_file(self.m,package)["count"],1)
        target=Manager(self.base/"other")
        self.assertEqual(transfer.restore(target,package)["done"],["extra"])
        self.assertFalse((target.skills/"extra/private").exists())
        self.assertEqual(target.view()["items"][-1]["url"],URL)

    @unittest.skipUnless(git_source.executable(),"requires git")
    def test_real_fast_forward_preserves_git_and_rejects_dirty_tree(self):
        # Simulate a public repository with two commits, all operations local to the fixture.
        source=self.base/"source"
        source.mkdir()
        def git(folder,*args):
            return subprocess.check_output([git_source.executable(),"-C",str(folder),"-c","user.name=Test",
                        "-c","user.email=fixture@example.invalid","-c","core.autocrlf=false",
                        "-c","commit.gpgsign=false",*args]).decode().strip()
        git(source,"init","-q","--template=","-b","main")
        write_tree(source,raw())
        git(source,"add","--all")
        git(source,"commit","-qm","first")
        old=git(source,"rev-parse","HEAD")
        checkout=self.m.skills/"checkout"
        git(self.base,"clone","--quiet","--template=",str(source),str(checkout))
        git(checkout,"remote","set-url","origin",URL+".git")
        (source/"SKILL.md").write_bytes(raw(body="second")["SKILL.md"])
        git(source,"commit","-qam","second")
        new=git(source,"rev-parse","HEAD")
        item=next(x for x in local.discover(self.m)[0].values() if x.path==checkout)
        remote=local.checkout(item)
        self.assertEqual(remote.slug,"owner/extra")
        real=git_source.run
        def offline(binary,folder,*args,**kw):
            return real(binary,folder,*(str(source) if a==URL+".git" else a for a in args),**kw)
        with patch("git_source.run",side_effect=offline):
            local.git_update(item,remote,old,new)
            self.assertEqual(git(checkout,"rev-parse","HEAD"),new)
            self.assertTrue((checkout/".git").is_dir())
            (checkout/"untracked").write_text("private")
            with self.assertRaises(ValueError):
                local.git_update(item,remote,new,new)
