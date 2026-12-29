"""Cross-profile tests never install into the current user's skill library."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile
import json
import io
import subprocess

from manager import Manager, read_tree
import sources, upstream, git_source, transfer
from tests.test_manager import fixture


def raw(name="extra",body="Step A"):
    return {"SKILL.md":f"---\nname: {name}\ndescription: GitHub sample skill\ndisable-model-invocation: true\n---\n{body}\n".encode(),
            "assets/中文.txt":b"asset"}


URL="https://github.com/example/tools/tree/master/library/extra"


def preview(m):
    with patch("git_source.fetch",return_value="a"*40),patch("git_source.discover",return_value=["library/extra"]),\
         patch("git_source.read",return_value={"pick":raw()}):
        return m.preview(URL)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.m=Manager(self.root/"codex")
        self.alt=self.root/"跨盘 新目录"

    def add(self):
        p=preview(self.m)
        self.m.add(p["key"],p["sha"])

    def test_url_parsing(self):
        self.assertEqual(sources.parse_url(URL),sources.parse_url(URL.replace('tree','blob')+"/SKILL.md?plain=1#anchor"))
        self.assertEqual(sources.parse_url("https://github.com/example/tools.git").branch,"HEAD")
        for url in ("https://github.com.evil/a/b","http://github.com/a/b","file:///x","https://user@github.com/a/b",
                    "https://github.com/a/b/tree/-flag/path",URL+"/%2e%2e/x",URL+"/NUL",URL+"/a%5cb"):
            with self.assertRaises(ValueError):
                sources.parse_url(url)

    def test_alias_collision_and_manual(self):
        p=preview(self.m)
        self.assertTrue(p["manual"])
        with self.assertRaises(ValueError):
            self.m.add("bro",p["sha"])
        with self.assertRaises(ValueError):
            self.m.add("../escape",p["sha"])
        self.m.add("custom-alias",p["sha"])
        row=Manager(self.m.home).view()["items"][-1]
        self.assertEqual(row["key"],"custom-alias")
        self.assertIn(b"name: custom-alias",read_tree(self.m.skills/"custom-alias")["SKILL.md"])
        self.assertTrue(row["manual"])
        self.assertEqual(row["url"],URL)

    def test_multiple_candidates_no_writes(self):
        with patch("git_source.fetch",return_value="a"*40),patch("git_source.discover",return_value=["one","two"]):
            p=self.m.preview("https://github.com/example/tools")
            self.assertEqual(len(p["choices"]),2)
            self.assertFalse(self.m.skills.exists())

    @unittest.skipUnless(git_source.executable(),"requires Git")
    def test_git_root_skill_and_nested_skill(self):
        repo=self.root/"root-skill"
        repo.mkdir()
        def git(*args):
            return subprocess.check_output([git_source.executable(),"-C",str(repo),*args]).decode().strip()
        git("init","--quiet","--template=")
        (repo/"SKILL.md").write_bytes(raw()["SKILL.md"])
        (repo/"child").mkdir()
        (repo/"child"/"SKILL.md").write_bytes(raw("nested")["SKILL.md"])
        git("-c","core.autocrlf=false","add","-f","--","SKILL.md","child/SKILL.md")
        tree=git("write-tree")
        remote=sources.parse_url("https://github.com/example/root-skill")
        self.assertEqual(git_source.discover(remote,repo,tree),[""])
        self.assertEqual(git_source.read(remote,repo,tree,paths={"":"top"})["top"]["SKILL.md"],raw()["SKILL.md"])
        picks={"":"top","child":"nested"}
        git_files=git_source.read(remote,repo,tree,paths=picks)
        self.assertEqual(git_files["nested"]["SKILL.md"],raw("nested")["SKILL.md"])
        self.assertIn("child/SKILL.md",git_files["top"])
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,"w") as z:
            for filename,data in git_files["top"].items():
                z.writestr(f"root-skill-{tree}/{filename}",data)
        self.assertEqual(upstream.extract(stream.getvalue(),remote,tree,paths=picks),git_files)

    def test_custom_git_update_and_restore_path(self):
        self.m.change_location(self.alt)
        self.add()
        link=self.m.home/"skills/extra"
        self.assertTrue(link.is_junction())
        self.assertEqual(link.resolve(),self.alt/"extra")
        state=self.m.load()
        key=self.m.view()["items"][-1]["repo"]
        seed=fixture()
        seed[key]=("b"*40,{"extra":raw(body="Step B")})
        rows=self.m.check(seed)["items"]
        self.assertEqual(rows[-1]["status"],"update")
        self.assertIn("+Step B",self.m.diff("extra")[0]["diff"])
        self.assertEqual(self.m.apply({"extra":rows[-1]["latest"]["ref"]})["done"],["extra"])
        self.assertIn(b"Step B",(link/"SKILL.md").read_bytes())
        backup=Path(self.m.load()["history"][0]["backup"])
        self.assertIn(b"Step A",(backup/"SKILL.md").read_bytes())
        self.m.change_location(self.m.home/"skills")
        self.assertFalse(link.is_junction())
        self.assertIn(b"Step B",(link/"SKILL.md").read_bytes())
        self.assertEqual(Manager(self.m.home).skills,self.m.home/"skills")

    def test_existing_custom_and_foreign_content_preserved(self):
        self.add()
        m=self.m
        another=m.skills/"unmanaged"
        another.mkdir()
        (another/"keep").write_bytes(b"ignore")
        (self.alt/"extra").mkdir(parents=True)
        (self.alt/"extra"/"foo").write_bytes(b"user")
        with self.assertRaises(ValueError):
            m.change_location(self.alt)
        self.assertTrue((m.skills/"extra"/"SKILL.md").exists())
        self.assertEqual((self.alt/"extra"/"foo").read_bytes(),b"user")
        m.change_location(self.root/"new")
        self.assertTrue((m.home/"skills"/"extra").is_junction())
        self.assertEqual((another/"keep").read_bytes(),b"ignore")

    def test_junction_failure_restores_previous(self):
        self.add()
        before=read_tree(self.m.skills)
        with patch("location.point",side_effect=OSError("failure")):
            with self.assertRaises(OSError):
                self.m.change_location(self.alt)
        self.assertEqual(read_tree(self.m.skills),before)
        self.assertEqual(Manager(self.m.home).skills,self.m.home/"skills")

    def test_migration_offline_full_restore_keeps_origin_and_policy(self):
        self.m.install_missing()
        self.add()
        self.m.set_git_only(True)
        (self.m.skills/"extra"/"private.txt").write_text("Do not transfer")
        dest=self.root/"SkillDock.skills"
        self.assertEqual(transfer.export_file(self.m,dest)["count"],21)
        m2=Manager(self.root/"other")
        m2.change_location(self.alt)
        with patch("git_source.fetch",side_effect=AssertionError()),patch("upstream.download",side_effect=AssertionError()):
            self.assertEqual(len(transfer.restore(m2,dest)["done"]),21)
            self.assertEqual(len(transfer.restore(m2,dest)["skipped"]),21)
        view=m2.view()
        self.assertTrue(view["gitOnly"])
        self.assertEqual(view["items"][-1]["url"],URL)
        self.assertFalse((m2.skills/"extra"/"private.txt").exists())
        self.assertTrue((m2.home/"skills/extra").is_junction())
        self.assertEqual(len(m2.load()["installed"]),21)
        with zipfile.ZipFile(dest) as z:
            self.assertNotIn(str(self.root),z.read("manifest.json").decode())

    def test_invalid_transfer_no_partial_install(self):
        self.add()
        dest=self.root/"invalid.skills"
        with zipfile.ZipFile(dest,'w') as z:
            z.writestr('manifest.json',json.dumps({"format":"SkillDock/1","items":[{"key":"../evil","sha":"a"*40}]}))
        m2=Manager(self.root/"other")
        with self.assertRaises(ValueError):
            transfer.restore(m2,dest)
        self.assertFalse(m2.skills.exists())

    def test_custom_zip_last_resort(self):
        sha="a"*40
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,"w") as z:
            for k,v in raw().items():
                z.writestr("tools-"+sha+"/library/extra/"+k,v)
        with patch("git_source.executable",return_value=None),patch("upstream.head",return_value=sha),\
             patch("upstream.archive",return_value=stream.getvalue()):
            p=self.m.preview(URL)
            self.assertEqual(p["source"],"https")
            self.m.add("extra",p["sha"])
            self.m.set_git_only(True)
            with self.assertRaises(git_source.GitUnavailable):
                self.m.preview(URL)
