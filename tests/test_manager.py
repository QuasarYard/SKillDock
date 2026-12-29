"""All writes here are under the test's disposable Codex home."""
import io
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from catalog import BY_KEY, CATALOG, REPOS
from manager import Manager, read_tree
import upstream
import git_source


def fixture(n=1):
    repos = {slug: (str(n)*40, {}) for slug in REPOS}
    for s in CATALOG:
        explicit = s.group != 4 and s.key != "tdd" or s.key == "setup-matt-pocock-skills"
        header = f"---\nname: {s.upstream}\ndescription: A test\ndisable-model-invocation: {str(explicit).lower()}\n---\n"
        repos[s.repo][1][s.key] = {"SKILL.md": (header + "Keep this line.\n").encode(),
                                   "references/note.md": b"original\n"}
    return repos


def install(m):
    rows = m.check(fixture())["items"]
    assert all(i["status"] == "missing" for i in rows)
    results = m.apply({i["key"]: i["latest"]["ref"] for i in rows})
    assert len(results["done"]) == 20, results


def pending():
    seed = fixture(2)
    seed["matt"][1]["grill-me"]["references/note.md"] = b"updated\n"
    seed["cursor"][1]["tdd-bugfix"]["SKILL.md"] += "先运行回归测试，再修改实现。\n".encode()
    seed["matt"][1]["grilling"]["guide.md"] = b"new file\n"
    return seed


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.m = Manager(Path(self.temp.name))
        install(self.m)

    def item(self, key):
        return next(i for i in self.m.view()["items"] if i["key"] == key)

    def test_fresh_offline_install_repeat_and_custom_home(self):
        path = self.m.home/"新机器 Codex"
        with patch("manager.os.environ",{**os.environ,"CODEX_HOME":str(path)}), patch("upstream.head",side_effect=AssertionError()), patch("git_source.fetch",side_effect=AssertionError()):
            m = Manager()
            self.assertEqual(m.skills, path/"skills")
            self.assertTrue(all(i["available"] for i in m.view()["items"]))
            self.assertFalse(m.skills.exists())
            self.assertEqual(20,len(m.install_missing()["done"]))
            before = read_tree(m.skills)
            self.assertEqual(20,len(m.install_missing()["skipped"]))
            self.assertEqual(before,read_tree(m.skills))
            self.assertTrue(all(i["status"]=="bundled" for i in m.view()["items"]))
            self.assertEqual(14,sum(i["manual"] for i in m.view()["items"] if i["group"]!=4))

    def test_preexisting_custom_directory_is_never_replaced(self):
        m=Manager(self.m.home/"other")
        folder=m.skills/"tdd"
        folder.mkdir(parents=True)
        (folder/"SKILL.md").write_bytes(b"unmanaged")
        result=m.install_missing()
        self.assertEqual(19,len(result["done"]))
        self.assertEqual(["tdd"],result["protected"])
        self.assertEqual(b"unmanaged",(folder/"SKILL.md").read_bytes())

    def test_explicit_pull_rechecks_and_protects_local_edits(self):
        extra = self.m.skills/"grill-me"/"notes.txt"
        extra.write_bytes(b"preserve")
        with patch.object(self.m,"check",side_effect=lambda:Manager.check(self.m,pending())):
            result=self.m.pull()
        self.assertEqual(set(result["done"]),{"grilling","tdd-bugfix"})
        self.assertEqual(result["protected"],["grill-me"])
        self.assertEqual(extra.read_bytes(),b"preserve")
        self.assertEqual(self.item("grill-me")["status"],"modified")

    def test_policy_names_and_no_unrelated_churn(self):
        m = self.m
        before = read_tree(m.skills)
        rows = m.check(fixture(3))["items"]
        self.assertEqual(14, sum(i["manual"] for i in rows if i["group"] != 4))
        self.assertTrue(all(i["status"] == "current" for i in rows))
        self.assertIn(b"name: tdd-bugfix\n", before["tdd-bugfix/SKILL.md"])
        self.assertIn(b"name: tdd\n", before["tdd/SKILL.md"])
        self.assertEqual(before, read_tree(m.skills))

    def test_directory_diff_and_update(self):
        before = read_tree(self.m.skills / "grill-me")
        data = self.m.check(pending())
        updates = {r["key"]:r["latest"]["ref"] for r in data["items"] if r["status"] == "update"}
        self.assertEqual(set(updates), {"tdd-bugfix", "grill-me", "grilling"})
        self.assertIn("+updated", self.m.diff("grill-me")[0]["diff"])
        self.assertEqual(before, read_tree(self.m.skills / "grill-me"))
        self.assertFalse(self.m.apply(updates)["failed"])
        history = self.m.load()["history"][:3]
        self.assertEqual(before, read_tree(Path(next(h["backup"] for h in history if h["key"]=="grill-me"))))
        self.assertTrue(all(i["status"]=="current" for i in self.m.view()["items"]))

    def test_protect_user_edits_and_stale_preview(self):
        self.m.check(pending())
        preview = self.item("grill-me")["latest"]["ref"]
        (self.m.skills / "grill-me" / "my notes").write_text("keep")
        before = read_tree(self.m.skills / "grill-me")
        self.assertEqual("modified", self.item("grill-me")["status"])
        self.assertIn("grill-me", self.m.apply({"grill-me":preview})["failed"])
        self.assertEqual(before, read_tree(self.m.skills / "grill-me"))
        self.assertIn("grilling", self.m.apply({"grilling":"0"*64})["failed"])
        self.assertFalse((self.m.skills / "grilling" / "guide.md").exists())

    def test_rollback_when_state_write_fails(self):
        self.m.check(pending())
        before = read_tree(self.m.skills)
        ref = self.item("grill-me")["latest"]["ref"]
        with patch.object(self.m,"save",side_effect=OSError("read only")):
            self.assertIn("grill-me", self.m.apply({"grill-me":ref})["failed"])
        self.assertEqual(before, read_tree(self.m.skills))
        self.assertEqual("update", self.item("grill-me")["status"])

    def test_missing_restore_and_untracked_directories(self):
        key = "bro"
        (self.m.skills / key).rename(self.m.home / "moved")
        row = self.item(key)
        self.assertEqual("missing",row["status"])
        self.assertEqual([key],self.m.apply({key:row["latest"]["ref"]})["done"])
        state = self.m.load()
        del state["installed"][key]
        self.m.save(state)
        self.assertEqual("modified",self.item(key)["status"])
        with self.assertRaises(ValueError):
            self.m.apply({"../fake":"x"})

    def test_network_error_is_not_current(self):
        def partial(repo):
            if repo == "cursor":
                raise TimeoutError("unavailable")
            return "1"*40
        with patch("git_source.executable",return_value=None),patch.object(upstream,"head",side_effect=partial),patch.object(upstream,"download") as download:
            self.m.check()
            download.assert_not_called()
        self.assertEqual("error",self.item("bro")["status"])
        self.assertEqual("current",self.item("tdd")["status"])
        self.assertEqual("current",next(i for i in self.m.check(fixture())["items"] if i["key"]=="bro")["status"])

    def test_git_first_and_no_zip_on_success(self):
        seed = pending()
        with patch.object(git_source,"fetch",return_value="2"*40), \
             patch.object(git_source,"read",side_effect=lambda r,*args:seed[r][1]) as read, \
             patch.object(upstream,"head") as head, patch.object(upstream,"download") as download:
            self.m.check()
            self.m.check()
            self.assertEqual(read.call_count, 2)
            head.assert_not_called()
            download.assert_not_called()
            self.assertTrue(all(r["transport"]=="git" for r in self.m.view()["repos"].values()))

    def test_only_git_disables_download_and_preference_survives(self):
        self.m.set_git_only(True)
        before=read_tree(self.m.skills)
        with patch.object(git_source,"fetch",side_effect=git_source.GitUnavailable("offline")), \
             patch.object(upstream,"head") as head, patch.object(upstream,"download") as download:
            result=Manager(self.m.home).pull()
            self.assertEqual(len(result["failed"]),20)
            self.assertFalse(result["done"])
            head.assert_not_called()
            download.assert_not_called()
        self.assertEqual(before,read_tree(self.m.skills))

    def test_http_fallback_only_on_unavailable_git(self):
        with patch.object(git_source,"fetch",side_effect=git_source.GitUnavailable("offline")), \
             patch.object(upstream,"head",return_value="2"*40), \
             patch.object(upstream,"download",side_effect=lambda r,_:pending()[r][1]) as download:
            self.assertEqual(len(self.m.pull()["done"]),3)
            self.assertEqual(download.call_count,2)
        with patch.object(git_source,"fetch",side_effect=ValueError("unsafe")), \
             patch.object(upstream,"head") as head:
            self.m.check()
            head.assert_not_called()

    def test_moved_skill_does_not_uninstall(self):
        seed=pending()
        seed["cursor"][1]["bro"]={}
        self.m.check(seed)
        self.assertEqual("error",self.item("bro")["status"])
        self.assertTrue((self.m.skills/"bro"/"SKILL.md").is_file())

    def test_lock_and_snapshot_integrity(self):
        with self.m.writing():
            with self.assertRaises(RuntimeError):
                self.m.check(fixture())
        self.m.check(pending())
        i=self.item("grilling")
        ref=i["latest"]["ref"]
        (self.m.data/"snapshots"/(ref+".json")).write_bytes(b"corrupted")
        self.assertTrue(self.m.apply({"grilling":ref})["failed"])
        self.assertFalse((self.m.skills/"grilling"/"guide.md").exists())

    def test_reject_links_traversal_and_windows_unsafe_paths(self):
        for bad in ["../evil", "sub/../../evil", "D:/escape", "\\root", "aux.txt", "foo:bar","sub/.", "x/../x"]:
            with self.assertRaises(ValueError):
                upstream.validate_path(bad)
        buf=io.BytesIO()
        sha="a"*40
        with zipfile.ZipFile(buf,"w") as z:
            link=zipfile.ZipInfo(f"plugins-{sha}/pstack/skills/bro/ignore")
            link.external_attr=(stat.S_IFLNK | 0o777)<<16
            z.writestr(link,"../other")
        with self.assertRaises(ValueError):
            upstream.extract(buf.getvalue(),"cursor",sha)


if __name__=="__main__":
    unittest.main()
