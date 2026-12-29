"""Cross-machine catalog and destructive operations, always in disposable profiles."""
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch, Mock

from manager import Manager, read_tree, write_tree
import doclinks
import intake
import local_skills
import shared
from tests.test_migration import raw, URL
from tests.test_briefs import response


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        self.lib=root/"library"
        self.m=Manager(root/"desk"/"codex",library=self.lib)
        self.other=Manager(root/"second"/"codex",library=self.lib)
        self.folder=self.m.skills/"extra"
        self.notify=Mock()

    def execute(self,plan,**options):
        return shared.confirm(self.m,dict(token=plan["token"],**options),None,self.notify)

    def git_stub(self):
        self.enterContext(patch("git_source.fetch",return_value="c"*40))
        self.enterContext(patch("git_source.discover",return_value=["library/extra"]))
        self.enterContext(patch("git_source.read",return_value={"pick":raw()}))

    def test_share_a_link_without_installing(self):
        self.git_stub()
        with patch("briefs.executable",return_value="codex.exe"),patch("briefs.invoke",side_effect=response):
            result=intake.preview(self.m,[URL],None,self.notify)
        row=result["rows"][0]
        shared.add_link(self.m,[dict(key="extra",token=row["token"])])
        self.assertFalse(self.folder.exists())
        self.assertEqual({"url":URL,"zh":row["brief"]},shared.catalog(self.m)["extra"])
        self.assertEqual(["catalog.json"],[p.name for p in self.lib.iterdir()])
        item=self.other.view()["items"][-1]
        self.assertTrue(item["libraryOnly"] and item["shared"] and not item["exists"])
        self.assertEqual(["extra"],shared.install(self.other,["extra"])["done"])
        self.assertEqual(["extra"],shared.install(self.other,["extra"])["skipped"])
        self.assertTrue(self.other.view()["items"][-1]["localized"])
        self.assertEqual(URL,self.other.view()["items"][-1]["url"])
        self.assertTrue(self.other.load()["custom"].get("extra"))

    def test_split_public_and_unverified_local_skills(self):
        write_tree(self.folder,raw())
        write_tree(self.m.skills/"notes",raw("notes"))
        with patch("local_skills.remote_files",return_value=("c"*40,raw(),"git")):
            local_skills.scan(self.m,"extra",URL)
        plan=shared.preview(self.m,"promote",["extra","notes"])
        self.assertEqual(URL,plan["records"][0]["url"])
        self.assertIn("files",plan["records"][1])
        with patch("briefs.invoke",side_effect=response) as codex:
            result=self.execute(plan,generate=True)
        self.assertEqual(["notes"],result["skipped"])
        self.assertEqual(["extra"],result["done"])
        self.assertEqual([{"name":"extra","description":"GitHub sample skill"}],list(codex.call_args.args[0].values()))
        self.assertEqual({"url","zh"},set(shared.catalog(self.m)["extra"]))
        self.assertFalse((self.lib/"files").exists())
        self.assertEqual(raw(),read_tree(self.folder))
        with self.assertRaises(ValueError):
            self.execute(plan,files=["notes"])

    def test_unverified_requires_consent_and_integrity(self):
        write_tree(self.folder,raw())
        plan=shared.preview(self.m,"promote",["extra"])
        with self.assertRaises(ValueError):
            self.execute(plan)
        self.assertFalse(self.lib.exists())
        plan=shared.preview(self.m,"promote",["extra"])
        self.assertEqual(["extra"],self.execute(plan,files=["extra"])["done"])
        self.assertEqual(raw(),read_tree(self.lib/"files/extra"))
        self.assertEqual(["extra"],shared.install(self.other,["extra"])["done"])
        self.assertEqual(raw(),read_tree(self.other.skills/"extra"))
        self.assertEqual(["extra"],self.execute(shared.preview(self.m,"removeLocal",["extra"]),delete=True)["done"])
        self.assertFalse(self.folder.exists())
        self.assertIn("extra",shared.catalog(self.m))
        copy=self.lib/"files/extra/SKILL.md"
        copy.write_bytes(b"changed")
        self.assertIn("extra",shared.install(self.m,["extra"])["failed"])
        self.assertFalse(self.folder.exists())
        copy.write_bytes(raw()["SKILL.md"])
        self.assertEqual(["extra"],shared.install(self.m,["extra"])["done"])
        result=self.execute(shared.preview(self.m,"unshare",["extra"]))
        self.assertEqual(["extra"],result["done"])
        self.assertEqual(raw(),read_tree(self.folder))
        self.assertFalse(copy.exists())
        self.assertEqual({},shared.catalog(self.other))

    def test_delete_requires_confirmation_and_unchanged_files(self):
        write_tree(self.folder,raw())
        with self.assertRaises(ValueError):
            self.execute(shared.preview(self.m,"removeLocal",["extra"]))
        plan=shared.preview(self.m,"removeLocal",["extra"])
        (self.folder/"assets/中文.txt").write_bytes(b"more")
        self.assertIn("extra",self.execute(plan,delete=True)["failed"])
        self.assertTrue(self.folder.exists())
        outside=self.lib/"extra"
        write_tree(outside,raw())
        with self.assertRaises(ValueError):
            shared.removal_target(self.m,outside,"extra")
        (self.folder/".env").write_text("PRIVATE",encoding="utf-8")
        self.assertIn("error",shared.preview(self.m,"promote",["extra"])["records"][0])

    def test_portable_files_survive_git_and_briefs_are_explicit(self):
        original=raw()
        original["SKILL.md"]=original["SKILL.md"].replace(b"\n",b"\r\n")
        write_tree(self.folder,original)
        self.execute(shared.preview(self.m,"promote",["extra"]),files=["extra"])
        with patch("briefs.invoke",side_effect=response):
            local_skills.summarize(self.m,["extra"],None,True)
        self.assertNotIn("zh",shared.catalog(self.m)["extra"])
        plan=shared.preview(self.m,"shareBrief",["extra"])
        self.assertEqual(["extra"],self.execute(plan)["done"])
        self.assertIn("zh",shared.catalog(self.m)["extra"])
        repo=self.lib.parent
        for name in (".gitattributes",".gitignore"):
            (repo/name).write_bytes((Path(__file__).resolve().parents[1]/name).read_bytes())
        def git(*args):
            subprocess.run(["git","-c","core.autocrlf=true",*args],check=True,cwd=repo,capture_output=True)
        git("init","--quiet","--template=")
        git("add","--","library",".gitattributes",".gitignore")
        git("checkout-index","--all","--prefix=restored/")
        self.other.library=repo/"restored/library"
        self.assertEqual(["extra"],shared.install(self.other,["extra"])["done"])
        self.assertEqual(original,read_tree(self.other.skills/"extra"))
        self.assertTrue(self.other.view()["items"][-1]["localized"])

    def test_builtin_dependencies_and_deletion(self):
        self.assertEqual({"grill-me","grilling"},set(shared.install(self.m,["grill-me"])["done"]))
        self.assertIn("error",shared.preview(self.m,"unshare",["grill-me"])["records"][0])
        self.assertIn("error",shared.preview(self.m,"removeLocal",["grilling"])["records"][0])
        plan=shared.preview(self.m,"removeLocal",["grill-me","grilling"])
        self.assertEqual(2,len(self.execute(plan,delete=True)["done"]))
        self.assertFalse((self.m.skills/"grilling").exists())
        self.assertEqual(20,sum(i["shared"] for i in self.m.view()["items"]))
        self.assertFalse(self.lib.exists())

    def test_docs_normalization_and_source_choice(self):
        self.assertEqual(URL,doclinks.github("https://raw.githubusercontent.com/example/tools/refs/heads/master/library/extra/SKILL.md").url)
        self.assertEqual(URL,doclinks.github(URL.replace("/tree/","/blob/")+"/README.md").url)
        self.assertEqual(URL,doclinks.github(URL+"?x=1#readme").url)
        with self.assertRaises(ValueError):
            doclinks.check_url("https://127.0.0.1/notes")
        with patch("doclinks.check_url"),patch("doclinks.build_opener") as opener,patch("git_source.fetch") as fetch:
            page=opener.return_value.open.return_value.__enter__.return_value
            page.headers.get_content_type.return_value="text/html"
            page.read.return_value=f'<a href="{URL}">skill</a><a href="https://example.invalid">skip</a>'.encode()
            result=intake.preview(self.m,["https://example.invalid/notes"],None,self.notify)
            self.assertEqual([URL],[item["url"] for item in result["choices"]])
            self.assertFalse(self.lib.exists())
            fetch.assert_not_called()
