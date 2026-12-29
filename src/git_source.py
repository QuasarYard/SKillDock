"""Git transport. Read blobs directly from isolated bare caches. No worktree or push."""
from pathlib import Path
from io import BytesIO
import os
import re
import shutil
import subprocess

from catalog import CATALOG, REPOS
from upstream import MAX_BYTES, validate_path


class GitUnavailable(RuntimeError):
    pass


def executable():
    found = shutil.which("git")
    if found:
        return found
    if os.name == "nt":
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\GitForWindows") as key:
                    path = Path(winreg.QueryValueEx(key, "InstallPath")[0]) / "cmd" / "git.exe"
                    if path.is_file():
                        return str(path)
            except OSError:
                pass
    return None


def run(git, cache, *args, payload=None):
    env = {k:v for k,v in os.environ.items() if k.upper() not in
           {"GIT_DIR","GIT_WORK_TREE","GIT_INDEX_FILE","GIT_COMMON_DIR","GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES","GIT_TEMPLATE_DIR","GIT_NAMESPACE","GIT_EXEC_PATH"}}
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_NO_REPLACE_OBJECTS="1")
    proc = subprocess.run([git, "-C", str(cache), "-c", "core.hooksPath=disabled-hooks", "-c", "gc.auto=0",
                           "-c", "maintenance.auto=false", "-c", "credential.helper=",
                           "-c", "http.extraHeader=", *args], input=payload, timeout=45,
                          capture_output=True, env=env, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if proc.returncode:
        raise GitUnavailable(f"git {args[0]} 失败，退出码 {proc.returncode}")
    return proc.stdout


REF = "refs/remotes/origin/main"


def fetch(repo, cache):
    git = executable()
    if not git:
        raise GitUnavailable("未检测到 Git")
    if cache.is_symlink() or cache.is_junction() or cache.parent.is_symlink() or cache.parent.is_junction():
        raise ValueError("Git 缓存目录为链接，已停止操作")
    cache.mkdir(parents=True, exist_ok=True)
    try:
        if not (cache/"HEAD").exists():
            run(git, cache, "init", "--bare", "--template=", "--quiet")
        elif run(git, cache, "rev-parse", "--is-bare-repository").strip()!=b"true":
            raise ValueError("缓存路径不是专用 Git 裸仓库")
        slug,branch=(REPOS[repo],"main") if isinstance(repo,str) else (repo.slug,repo.branch)
        url = f"https://github.com/{slug}.git"
        src = "HEAD" if branch=="HEAD" else ("refs/heads/"+branch)
        if re.fullmatch("[0-9a-f]{40}",branch):
            src=branch
        run(git, cache, "fetch", "--quiet", "--no-tags", "--no-recurse-submodules",
            "--depth=1", url, f"+{src}:{REF}")
        sha = run(git, cache, "rev-parse", "--verify", REF+"^{commit}").strip().decode("ascii")
    except (OSError,subprocess.SubprocessError) as exc:
        raise GitUnavailable("Git 无法启动或连接上游超时") from exc
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Git 提交号异常")
    return sha


def discover(remote,cache,sha):
    files=run(executable(),cache,"ls-tree","-z","-r","--name-only",sha,"--",
              *([":(literal)"+remote.path] if remote.path else []))
    found=[]
    for entry in files.split(b"\0"):
        if entry==b"SKILL.md" or entry.endswith(b"/SKILL.md"):
            path=entry.decode().rpartition("/")[0]
            if path==remote.path:
                return [path]
            if not remote.path or path.startswith(remote.path+"/"):
                found.append(path)
    return sorted(found)


def read(repo, cache, sha, *, with_license=False, paths=None):
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("无效的 Git 版本")
    git=executable()
    if not git:
        raise GitUnavailable("Git 不可用")
    paths=paths or {s.path:s.key for s in CATALOG if s.repo==repo}
    result={key:{} for key in paths.values()}
    selectors=[] if "" in paths else [":(literal)"+p for p in paths]
    entries=run(git,cache,"ls-tree","-r","-z","-l",sha,"--",*selectors)
    blobs, seen, size = [],set(),0
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        info, path = entry.split(b"\t",1)
        mode, kind, oid, length = info.split()
        if mode not in (b"100644",b"100755") or kind!=b"blob":
            raise ValueError("技能目录含符号链接或子模块，已暂停更新")
        path = path.decode("utf-8")
        prefixes=[p for p in paths if not p or path.startswith(p+"/")]
        if not prefixes:
            raise ValueError("Git 文件路径超出受管目录")
        targets=[(paths[p],path[len(p)+1:] if p else path) for p in prefixes]
        for _,rel in targets:
            validate_path(rel)
        size+=int(length)
        if size>MAX_BYTES or len(seen)>=3000 or path.casefold() in seen:
            raise ValueError("Git 技能文件过大或路径重复")
        seen.add(path.casefold())
        blobs.append((targets,oid,int(length)))
    if blobs:
        stream=BytesIO(run(git,cache,"cat-file","--batch",payload=b"".join(b[1]+b"\n" for b in blobs)))
        for targets,oid,count in blobs:
            if stream.readline().split()!=[oid,b"blob",str(count).encode()]:
                raise ValueError("Git 返回的文件记录不完整")
            data=stream.read(count)
            if len(data)!=count or stream.read(1)!=b"\n":
                raise ValueError("Git 返回的文件内容不完整")
            for key,rel in targets:
                result[key][rel]=data
    if with_license:
        lic="pstack/LICENSE" if repo=="cursor" else "LICENSE"
        return result, run(git, cache,"show",f"{sha}:{lic}").decode()
    return result
