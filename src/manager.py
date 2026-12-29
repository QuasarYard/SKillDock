"""Local state, guarded per-skill updates and read-only update checks."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
import difflib
import hashlib
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

import upstream
import git_source
import sources
import location
import briefs
import local_skills
from dataclasses import replace
from bundle import packed
from catalog import CATALOG, REPOS, BY_KEY

def codex_home():
    value = os.environ.get("CODEX_HOME", "").strip().strip('"')
    return Path(os.path.expandvars(value)).expanduser().resolve() if value else Path.home() / ".codex"


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def atomic_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        scratch.write_bytes(data)
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


def encode(files):
    return json.dumps({k: base64.b64encode(v).decode() for k, v in files.items()},
                      sort_keys=True, separators=(",", ":")).encode()


def digest(files):
    return hashlib.sha256(encode(files)).hexdigest()


def read_tree(path,*,skip_git=False):
    if path.is_symlink() or path.is_junction():
        raise ValueError("本地目录为链接，已保护")
    if not path.exists():
        return None
    if not path.is_dir():
        raise ValueError("目标路径不是目录")
    files = {}
    size = 0

    def visit(folder):
        nonlocal size
        for item in folder.iterdir():
            if skip_git and folder==path and item.name.lower()==".git":
                continue
            if item.is_symlink() or item.is_junction():
                raise ValueError("本地存在链接，已保护")
            if item.is_dir():
                visit(item)
                continue
            size += item.stat().st_size
            if not item.is_file() or size > upstream.MAX_BYTES:
                raise ValueError("本地存在特殊文件或内容过大，已保护")
            files[item.relative_to(path).as_posix()] = item.read_bytes()
    visit(path)
    return files


def write_tree(dest, files):
    for name, data in files.items():
        upstream.validate_path(name)
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)


def differences(old, new):
    rows = []
    for name in sorted(old.keys() | new.keys()):
        if old.get(name) == new.get(name):
            continue
        status = "新增" if name not in old else "删除" if name not in new else "修改"
        a, b = old.get(name, b""), new.get(name, b"")
        try:
            if max(len(a), len(b)) > 350000 or b"\0" in a + b:
                raise ValueError()
            lines = list(difflib.unified_diff(a.decode().splitlines(True), b.decode().splitlines(True),
                                              fromfile="local", tofile="main", n=3))[2:]
            diff = "".join(lines)[:50000]
            if sum(map(len, lines)) > len(diff):
                diff += "\n… 预览已截断"
        except ValueError:
            diff = f"二进制或大文件 · {len(a)} → {len(b)} 字节"
        rows.append({"name": name, "status": status, "diff": diff})
    return rows


class Manager:
    def __init__(self, home=None, *, library=None):
        self.home = (Path(home) if home is not None else codex_home()).resolve()
        self.skills = self.home / "skills"
        self.data = self.home / "skilldock"
        self.library = (Path(library).absolute() if library is not None else
                        (Path(__file__).resolve().parents[1] / "library" if home is None else self.data / "library"))
        self.plan = None
        self.state_file = self.data / "state.json"
        self.data.mkdir(parents=True, exist_ok=True)
        self.pending=None
        self.batch={}
        self.load()

    @contextmanager
    def writing(self):
        with (self.data / "writer.lock").open("a+b") as f:
            f.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError("已有检查或更新正在进行，请稍后再试") from exc
            yield

    def load(self):
        if not self.state_file.exists():
            return dict(repos={}, installed={}, latest={}, errors={}, history=[])
        state=json.loads(self.state_file.read_bytes())
        if state.get("storage"):
            self.skills=location.validate(self,state["storage"])
        return state

    def save(self, state):
        atomic_file(self.state_file, json.dumps(state, ensure_ascii=False, indent=2).encode())

    def snapshot(self, files):
        ref = digest(files)
        path = self.data / "snapshots" / (ref + ".json")
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != ref:
            atomic_file(path, encode(files))
        return ref

    def fetch(self, ref):
        if len(ref) != 64 or not all(c in "0123456789abcdef" for c in ref):
            raise ValueError("快照标识异常")
        raw = (self.data / "snapshots" / (ref + ".json")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != ref:
            raise ValueError("缓存损坏，请重新检查")
        return {k: base64.b64decode(v, validate=True) for k, v in json.loads(raw).items()}

    def check(self, seed=None):
        """Check tracked repositories independently. No writes under skills/."""
        with self.writing():
            state = self.load()
            skills=sources.catalog(state)
            repos=dict(REPOS)
            for skill in skills.values():
                if skill.group==5:
                    repos[skill.repo]=skill.remote
            def cached(repo,sha):
                prev = state["repos"].get(repo, {})
                if sha != prev.get("sha") or prev.get("adapter") != upstream.ADAPTER:
                    return False
                for s in skills.values():
                    if s.repo == repo:
                        snap=state["latest"].get(s.key,{})
                        if s.key in state["errors"] or snap.get("sha")!=sha or snap.get("offline"):
                            return False
                        try:
                            self.fetch(snap["ref"])
                        except (KeyError,OSError,ValueError):
                            return False
                return True

            def probe(repo):
                source, reason = "git", ""
                try:
                    if seed:
                        return (*seed[repo], "", "fixture", "")
                    cache = self.data / "git" / (repo+".git")
                    remote=repo if repo in REPOS else repos[repo]
                    picks={} if repo in REPOS else {"paths":{s.path:s.key for s in skills.values() if s.repo==repo}}
                    try:
                        sha=git_source.fetch(remote,cache)
                        files=None if cached(repo,sha) else git_source.read(remote,cache,sha,**picks)
                    except git_source.GitUnavailable as exc:
                        if state.get("gitOnly"):
                            raise
                        reason, source=str(exc),"https"
                        sha=upstream.head(remote)
                        files=None if cached(repo,sha) else upstream.download(remote,sha,**picks)
                    return sha, files, "", source, reason
                except Exception as exc:
                    return "", None, str(exc) or type(exc).__name__, source, reason

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = dict(zip(repos, pool.map(probe, repos)))
            for repo, (sha, raw, error, source, reason) in results.items():
                meta = state["repos"].setdefault(repo, {})
                meta.update(attempt=now(), error=error, transport=source, fallback=reason)
                if error:
                    continue
                meta.update(sha=sha, checked=now(), adapter=upstream.ADAPTER)
                if raw is None:
                    continue
                for skill in skills.values():
                    if skill.repo != repo:
                        continue
                    key = skill.key
                    try:
                        files = upstream.adapt(skill, raw[key])
                        record = dict(sha=sha, ref=self.snapshot(files), manual=upstream.manual(files))
                        if skill.group==5:
                            record["description"]=sources.fields(files)["description"]
                        state["latest"][key] = record
                        state["errors"].pop(key, None)
                    except Exception as exc:
                        state["errors"][key] = str(exc) or type(exc).__name__
            if state.get("adopted"):
                local_skills.refresh(self,state)
            self.save(state)
        return self.view()

    def inspect(self, state, skill):
        key = skill.key
        installed, latest = state["installed"].get(key, {}), state["latest"].get(key, {})
        repo = state["repos"].get(skill.repo, {})
        error = state["errors"].get(key) or repo.get("error", "")
        local = None
        mode = installed.get("manual", latest.get("manual", True))
        available = False
        try:
            local = read_tree(self.skills / key)
            available = local is None
            link=self.home/"skills"/key
            if self.skills!=link.parent:
                if os.path.lexists(link) and not location.ours(link,self.skills/key):
                    available=False
                    raise ValueError("Codex 默认目录中已有同名技能，已保护")
                if local is not None and not location.ours(link,self.skills/key):
                    raise ValueError("Codex 目录连接缺失，请检查原路径")
            if available and not latest and skill.group!=5:
                mode = upstream.manual(packed()[key][1])
            if local is not None:
                mode = upstream.manual(local)
            if local is not None and installed.get("ref") != digest(local):
                status = "modified"
            elif available and (not latest or error or latest.get("offline")):
                status = "uninstalled"
            elif error:
                status = "error"
            elif latest.get("offline"):
                status = "bundled"
            elif not latest:
                status = "unknown"
            elif local is None:
                status = "missing"
            elif latest["ref"] != installed["ref"]:
                status = "update"
            else:
                status = "current"
        except Exception as exc:
            error = str(exc) or "无法读取本地目录"
            status = "modified"
        public=skill.public()
        if skill.group==5:
            description=installed.get("description") or skill.description
            public.update(title=description[:92],summary=description,original=description,localized=False)
            if installed:
                try:
                    ref=installed.get("briefRef") or briefs.identifier(briefs.document(self.fetch(installed["ref"])))
                    brief=briefs.cached(self,ref)
                    if brief:
                        public.update(**brief,localized=True)
                except (OSError,ValueError,KeyError):
                    pass
        return dict(**public, status=status, installed=installed, latest=latest, manual=mode,
                    exists=local is not None, available=available, error=error, count=len(local or {}))

    def view(self):
        import shared
        state = self.load()
        local,issues=local_skills.rows(self,state)
        items=[self.inspect(state, s) for s in sources.catalog(state).values()]+local
        problem=shared.decorate(self,items)
        return dict(items=items,libraryError=problem,
                    localIssues=issues,repos=state["repos"],
                    path=str(self.skills), defaultPath=str(self.home/"skills"), customHome=self.skills != Path.home()/".codex"/"skills",
                    gitOnly=state.get("gitOnly",False), git=git_source.executable() or "",
                    autoBrief=state.get("autoBrief",True),codex=briefs.executable(),
                    history=state["history"][:50])

    def set_git_only(self, value):
        with self.writing():
            state=self.load()
            state["gitOnly"]=bool(value)
            self.save(state)

    def set_auto_brief(self,value):
        with self.writing():
            state=self.load()
            state["autoBrief"]=bool(value)
            self.save(state)

    def install_missing(self, only=None):
        """Only fill empty slots. Reuse verified online snapshots, with a full offline fallback."""
        from_pack = packed()
        results = {"done": [], "failed": {}, "skipped": [], "protected": []}
        with self.writing():
            state = self.load()
            self._ensure_root()
            for skill in sorted(sources.catalog(state).values(), key=lambda s: s.group != 4):
                key = skill.key
                if only is not None and key not in only:
                    continue
                try:
                    item = self.inspect(state, skill)
                    if not item["available"]:
                        results["protected" if item["status"] == "modified" else "skipped"].append(key)
                        continue
                    files = None
                    if item["status"] == "missing" or (skill.group==5 and item["latest"]):
                        try:
                            files = self.fetch(item["latest"]["ref"])
                        except (OSError,ValueError):
                            pass
                    if files is None:
                        if skill.group==5:
                            raise ValueError("缺少可用快照，请先检查更新或重新导入换机包")
                        sha, files = from_pack[key]
                        item["latest"] = dict(sha=sha, ref=self.snapshot(files),
                                              manual=upstream.manual(files), offline=True)
                        if not state["latest"].get(key) or not item["error"]:
                            state["latest"][key] = item["latest"]
                    self._replace(state, item, files)
                    results["done"].append(key)
                except Exception as exc:
                    results["failed"][key] = str(exc)
        return results

    def pull(self):
        """Explicit user action: fetch and update only tracked, unmodified installations."""
        rows = self.check()["items"]
        expected = {i["key"]:i["latest"]["ref"] for i in rows if i["status"] == "update"}
        result = self.apply(expected) if expected else {"done": [], "failed": {}}
        result["protected"] = [i["key"] for i in rows if i["status"] == "modified"]
        for i in rows:
            if i["error"]:
                result["failed"][i["key"]] = i["error"]
        return result

    def _ensure_root(self):
        location.ensure(self)

    def change_location(self, path):
        return location.move(self,path)

    def skill(self,key):
        skills=sources.catalog(self.load())
        if key not in skills:
            raise ValueError("未知技能")
        return skills[key]

    def preview(self,url):
        self.pending=None
        with self.writing():
            info,self.pending=sources.describe(self,sources.parse_url(url))
            if self.pending:
                info["conflict"]=self.occupied(info["key"],self.load())
            return info

    def occupied(self,key,state):
        return key in sources.catalog(state) or any(os.path.lexists(d/key) for d in (self.skills,self.home/"skills"))

    def add(self,key,sha,candidate=None):
        key=sources.valid_key(key)
        with self.writing():
            pending=candidate or self.pending
            if pending is None or pending[2]!=sha:
                raise ValueError("预览已失效，请重新读取链接")
            info,raw,sha,source=pending
            skill=replace(info,key=key)
            state=self.load()
            self._ensure_root()
            if self.occupied(key,state):
                raise ValueError(f"{key} 已存在，请换一个本地调用名")
            for other in sources.catalog(state).values():
                if other.group==5 and other.remote==skill.remote:
                    raise ValueError(f"该目录已由 {other.key} 管理")
            files=upstream.adapt(skill,raw)
            self._insert(state,skill,files,sha,source)
            self.pending=None
            return dict(key=key,done=[key],failed={})

    def _insert(self,state,skill,files,sha,source):
        key=skill.key
        record=dict(sha=sha,ref=self.snapshot(files),manual=upstream.manual(files),offline=source=="offline")
        if skill.group==5:
            record["description"]=sources.fields(files)["description"]
            state.setdefault("custom",{})[key]=skill.record()
        state["latest"][key]=record
        if source!="offline":
            state["repos"].setdefault(skill.repo,{}).update(sha=sha,transport=source,attempt=now(),checked=now(),error="",adapter=upstream.ADAPTER)
        item=dict(key=key,installed={},latest=record,exists=False)
        self._replace(state,item,files)

    def diff(self, key):
        state=self.load()
        if key not in sources.catalog(state):
            item=local_skills.discover(self,state)[0].get(key)
            record=item and local_skills.binding(state,item)
            if not record:
                raise ValueError("未绑定上游来源")
            return differences(local_skills.content(item.path),self.fetch(record["latest"]["ref"]))
        latest = self.load()["latest"].get(key)
        if not latest:
            raise ValueError("尚无可用的上游快照")
        return differences(read_tree(self.skills / key) or {}, self.fetch(latest["ref"]))

    def apply(self, expected):
        """Only the versions the user previewed are eligible. Recheck disk before replacing."""
        with self.writing():
            state = self.load()
            local=local_skills.discover(self,state)[0]
            if not expected or not expected.keys() <= (sources.catalog(state).keys() | local.keys()):
                raise ValueError("无效的更新清单")
            self._ensure_root()
            results = {"done": [], "failed": {}}
            for key, ref in expected.items():
                try:
                    if key in local:
                        local_skills.apply(self,state,local[key],ref)
                        results["done"].append(key)
                        continue
                    item = self.inspect(state, sources.catalog(state)[key])
                    if item["status"] not in ("update", "missing") or item["latest"]["ref"] != ref:
                        raise ValueError("状态已变化或存在本地修改，请重新检查")
                    self._replace(state, item, self.fetch(ref))
                    results["done"].append(key)
                except Exception as exc:
                    results["failed"][key] = str(exc)
            return results

    def _replace(self, state, item, files):
        key = item["key"]
        dest = self.skills / key
        backup = self.data / "backups" / key / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8])
        prior = item["installed"]
        link=self.home/"skills"/key
        external=link.parent!=self.skills
        if external and os.path.lexists(link) and not location.ours(link,dest):
            raise ValueError("Codex 入口已被其他文件占用")
        with tempfile.TemporaryDirectory(dir=self.skills if external else self.data, prefix=".prepare-") as temp:
            stage = Path(temp) / key
            write_tree(stage, files)
            if digest(read_tree(stage)) != item["latest"]["ref"]:
                raise ValueError("暂存目录校验失败")
            moved = placed = linked = False
            original=Path(temp)/".previous" if external else backup
            history = state["history"]
            try:
                if item["exists"]:
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    dest.rename(original)
                    moved = True
                    before=read_tree(original)
                    if digest(before) != prior["ref"]:
                        raise ValueError("检测到并发修改，取消替换")
                    if external:
                        write_tree(backup,before)
                        if read_tree(backup)!=before:
                            raise ValueError("备份校验失败")
                elif os.path.lexists(dest):
                    raise ValueError("目标已存在")
                stage.rename(dest)
                placed = True
                if external:
                    linked=location.point(link,dest)
                state["installed"][key] = item["latest"].copy()
                if key in state.get("custom",{}):
                    state["installed"][key]["briefRef"]=briefs.identifier(briefs.document(files))
                entry = dict(key=key, at=now(), old=prior.get("sha"), new=item["latest"]["sha"],
                             backup=str(backup) if moved else "")
                state["history"] = [entry, *history[:199]]
                self.save(state)
            except Exception:
                state["history"] = history
                if prior:
                    state["installed"][key] = prior
                else:
                    state["installed"].pop(key, None)
                if linked and location.ours(link,dest):
                    link.rmdir()
                if placed:
                    dest.rename(stage)
                if moved:
                    original.rename(dest)
                raise


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "status", "install-missing", "pull"])
    args = parser.parse_args()
    manager = Manager()
    result = {}
    if args.action in ("install-missing","pull"):
        result = manager.install_missing() if args.action=="install-missing" else manager.pull()
        print(result)
    view = manager.check() if args.action == "check" else manager.view()
    for i in view["items"]:
        print(i["key"], i["status"], "manual" if i["manual"] else "auto", i["error"])
    raise SystemExit(int(bool(result.get("failed")) or any(i["error"] for i in view["items"])))
