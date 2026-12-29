"""Discover existing personal skills and verify origins without modifying the working files."""
from configparser import RawConfigParser
from dataclasses import asdict, dataclass
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import tomllib
from uuid import uuid4

import yaml

import briefs
import git_source
import sources
import upstream

# Leads only. A name is never evidence that a folder is safe to update.
LEADS = {
    "dream-loop": ("achimala/dream-loop","main",""),
    "hatch-pet": ("openai/skills","main","skills/.curated/hatch-pet"),
}


def small(path, limit=1048576):
    if path.is_file() and not path.is_symlink() and path.stat().st_size<=limit:
        return path.read_bytes()
    return b""


def linked(path):
    return path.is_symlink() or path.is_junction()


def disabled(home):
    try:
        data=tomllib.loads(small(home/"config.toml").decode("utf-8-sig"))
        return {Path(i["path"]).resolve() for i in data.get("skills",{}).get("config",[])
                if i.get("enabled") is False and i.get("path")}
    except (OSError,ValueError,TypeError,AttributeError):
        return set()


@lru_cache(maxsize=256)
def parse(md,agent):
    files={"SKILL.md":md,"agents/openai.yaml":agent}
    fields=sources.fields(files)
    return fields,upstream.manual(files) or fields.get("disable-model-invocation") is True


@dataclass
class Found:
    key:str
    name:str
    description:str
    path:Path
    manual:bool
    disabled:bool
    direct:bool
    fields:dict

    def doc(self):
        return {"name":self.name,"description":self.description}

    def identity(self):
        return hashlib.sha256(str(self.path).casefold().encode()).hexdigest()


def discover(m,state=None):
    """Read metadata only. Never traverse .system, plugin caches, or directory links."""
    if state is None:
        state=m.load()
    home=m.home
    roots=[home/"skills"]
    if m.skills!=roots[0]:
        roots.append(m.skills)
    user=Path.home()
    from manager import codex_home
    roots.append((user if home==codex_home().resolve() else home.parent)/".agents/skills")
    off=disabled(home)
    result={}
    visited=set()
    seen=set(sources.catalog(state))
    managed={str((m.skills/k).resolve()).casefold() for k in state["installed"]}
    issues=[]
    def visit(folder,depth,direct):
        try:
            if not folder.is_dir() or depth>6:
                return
            actual=folder.resolve()
            uid=str(actual).casefold()
            if uid in visited or uid in managed or actual.is_relative_to(home/"plugins") or actual.is_relative_to(home/"skills/.system"):
                return
            visited.add(uid)
            direct=direct and not linked(folder)
            md=actual/"SKILL.md"
            if depth and md.is_file():
                fields,manual=parse(small(md),small(actual/"agents/openai.yaml",65536))
                name=fields["name"].strip()
                key=name
                if not sources.NAME.fullmatch(name) or len(name)>64 or name in seen:
                    key="local-"+hashlib.sha256(uid.encode()).hexdigest()[:18]
                seen.add(key)
                result[key]=Found(key,name,fields["description"].strip(),actual,manual,
                                  md in off or actual in off,direct and depth==1,fields)
                return
            if depth and not direct:
                return
            for child in sorted(actual.iterdir()):
                if child.name.startswith(".") or child.name in ("node_modules","__pycache__","venv","target"):
                    continue
                if child.is_dir() and (not linked(child) or depth==0):
                    visit(child,depth+1,direct)
        except (OSError,ValueError,TypeError,AttributeError,RecursionError,yaml.YAMLError) as error:
            issues.append(f"{folder.name} · 无法读取技能信息 ({type(error).__name__})")
    for base in roots:
        visit(base,0,True)
    return result,issues


def as_remote(url,branch="HEAD",path=""):
    if not isinstance(url,str):
        return None
    url=re.sub(r"^(?:git@github.com:|ssh://git@github.com/)","https://github.com/",url.strip())
    if re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+",url):
        url="https://github.com/"+url
    try:
        r=sources.parse_url(url)
        if r.path or r.branch!="HEAD":
            return r
        return sources.Remote(r.slug,branch,path.removesuffix("/SKILL.md") if path!="SKILL.md" else "")
    except (ValueError,TypeError,AttributeError):
        return None


def checkout(item):
    dot=item.path/".git"
    if not dot.is_dir() or linked(dot):
        return None
    conf=RawConfigParser(strict=False)
    try:
        conf.read_string(small(dot/"config").decode("utf-8-sig"))
        head=small(dot/"HEAD").decode("ascii").strip()
        if not head.startswith("ref: refs/heads/"):
            return None
        branch=head[len("ref: refs/heads/"):]
        return as_remote(conf.get('remote "origin"',"url",fallback=""),branch)
    except Exception:
        return None


def hints(m,item):
    git=checkout(item)
    if git:
        return git,"Git origin"
    from manager import codex_home
    base=Path.home() if m.home==codex_home().resolve() else m.home.parent
    for file in (base/".agents/.skill-lock.json",m.home/".skill-lock.json",m.home/"skills/.skill-lock.json"):
        try:
            record=json.loads(small(file)).get("skills",{}).get(item.name,{})
            url=record.get("sourceUrl") or record.get("source")
            if record.get("sourceType","github")=="github":
                r=as_remote(url,record.get("branch") or "HEAD",record.get("skillPath") or "")
                if r:
                    return r,"安装记录"
        except (OSError,ValueError,TypeError,AttributeError,RecursionError):
            pass
    for meta in (item.fields,item.fields.get("metadata",{})):
        if isinstance(meta,dict):
            for field in ("repository","source","github","homepage"):
                r=as_remote(meta.get(field))
                if r:
                    return r,"技能元数据"
    if item.name in LEADS:
        return sources.Remote(*LEADS[item.name]),"公开目录线索"
    try:
        urls=set()
        for name in ("SKILL.md","README.md"):
            text=small(item.path/name).decode("utf-8-sig",errors="replace")
            for url in re.findall(r"https://github\.com/[A-Za-z0-9_./%~-]+",text):
                r=as_remote(url.rstrip(".,/"))
                if r and (r.path or r.slug).rsplit("/",1)[-1].lower()==item.name.lower():
                    urls.add(r)
        if len(urls)==1:
            return urls.pop(),"说明文件链接"
    except OSError:
        pass
    return None,""


def content(path):
    from manager import read_tree
    return read_tree(path,skip_git=True)


def same(a,b):
    def normal(data):
        return data if b"\0" in data else data.replace(b"\r\n",b"\n")
    return a is not None and a.keys()==b.keys() and all(normal(v)==normal(b[k]) for k,v in a.items())


def repo_key(remote):
    return "disk-"+remote.repo


def remote_files(m,remote,state,pins):
    """Pull only into a dedicated bare cache. No commands from a discovered checkout are run."""
    key=repo_key(remote)
    cache=m.data/"git"/(key+".git")
    if key not in pins:
        try:
            pins[key]=(git_source.fetch(remote,cache),None)
        except git_source.GitUnavailable:
            if state.get("gitOnly"):
                raise
            sha=upstream.head(remote)
            pins[key]=(sha,upstream.archive(remote,sha))
    sha,archive=pins[key]
    paths={remote.path:"selected"}
    if archive is None:
        files=git_source.read(remote,cache,sha,paths=paths)["selected"]
    else:
        files=upstream.extract(archive,remote,sha,paths=paths)["selected"]
    return sha,files,"git" if archive is None else "https"


def binding(state,item):
    rec=state.get("adopted",{}).get(item.identity())
    return rec if rec and rec.get("name")==item.name else None


def check_one(m,state,item,remote,pins,reason):
    from manager import now
    record=binding(state,item)
    sha,files,transport=remote_files(m,remote,state,pins)
    if sources.fields(files)["name"]!=item.name:
        raise ValueError("上游技能名不匹配")
    version=dict(ref=m.snapshot(files),sha=sha,manual=parse(files["SKILL.md"],files.get("agents/openai.yaml",b""))[1])
    if not record:
        local=content(item.path)
        baseline=version
        if not same(local,files):
            # A real checkout may legitimately lag behind the current branch tip.
            # Verify that its precise commit also exists on the indicated GitHub repository.
            if checkout(item)!=remote:
                raise ValueError("文件与上游不同，未自动接管")
            head=small(item.path/".git/refs/heads"/remote.branch).decode("ascii").strip()
            if not re.fullmatch("[0-9a-f]{40}",head) or head==sha:
                raise ValueError("存在本机改动或无法确认 Git 版本，未自动接管")
            prior=sources.Remote(remote.slug,head,remote.path)
            commit,previous,_=remote_files(m,prior,state,pins)
            if commit!=head or not same(local,previous):
                raise ValueError("本机与原提交不同，已保护本机改动")
            baseline=dict(ref=m.snapshot(previous),sha=commit,manual=item.manual)
        record={"remote":asdict(remote),"name":item.name,"evidence":reason,"base":baseline,
                "checkout":bool(checkout(item)),"checked":now()}
        state.setdefault("adopted",{})[item.identity()]=record
    record.update(latest=version,checked=now(),error="")
    state["repos"][repo_key(remote)]=dict(transport=transport,sha=sha,attempt=now(),checked=now(),error="")


def refresh(m,state,*,scan=False,chosen=None,link=None):
    """Only an explicit scan can introduce an additional remote."""
    from manager import now
    entries,issues=discover(m,state)
    if chosen and chosen not in entries:
        raise ValueError("本机技能已变动，请重新扫描")
    pins={}
    for key,item in entries.items():
        if chosen and key!=chosen:
            continue
        record=binding(state,item)
        if record:
            remote=sources.Remote(**record["remote"])
            reason=record["evidence"]
        elif scan:
            remote,reason=(sources.parse_url(link),"手动绑定") if chosen else hints(m,item)
            if not remote:
                continue
        else:
            continue
        try:
            check_one(m,state,item,remote,pins,reason)
            state.get("localHints",{}).pop(item.identity(),None)
        except Exception as exc:
            if chosen:
                raise ValueError(f"无法绑定。{exc}") from exc
            if record:
                record.update(error=str(exc),attempt=now())
            else:
                state.setdefault("localHints",{})[item.identity()]=dict(url=remote.url,reason=str(exc)[:180])
    return dict(found=len(entries),tracked=sum(bool(binding(state,i)) for i in entries.values()),issues=issues)


def scan(m,chosen=None,link=None):
    with m.writing():
        state=m.load()
        result=refresh(m,state,scan=True,chosen=chosen,link=link)
        m.save(state)
        return result


def summarize(m,keys,cancel,force=False):
    entries,_=discover(m)
    docs={k:entries[k].doc() for k in keys if k in entries}
    if not docs:
        raise ValueError("未找到要生成简述的本机技能。")
    records,warning=briefs.generate(m,docs,cancel,force)
    return dict(count=sum(bool(v) for v in records.values()),warning=warning)


def row(m,state,item):
    record=binding(state,item)
    hint=state.get("localHints",{}).get(item.identity(),{})
    brief=briefs.cached(m,briefs.identifier(item.doc()))
    current,latest={},{}
    repo=slug=branch=url=error=""
    status="candidate" if hint else "local"
    reason=hint.get("reason","")
    count=0
    if record:
        remote=sources.Remote(**record["remote"])
        repo,slug,branch,url=repo_key(remote),remote.slug,remote.branch,remote.url
        current,latest=record["base"],record["latest"]
        reason=record["evidence"]
        error=record.get("error","")
        try:
            files=content(item.path)
            count=len(files or {})
            if not same(files,m.fetch(current["ref"])):
                status="modified"
            elif error:
                status="error"
            elif current["ref"]==latest["ref"] or same(files,m.fetch(latest["ref"])):
                status="current"
            elif not item.direct or item.disabled:
                status="watchOnly"
            elif os.path.lexists(item.path/".git") and (not record.get("checkout") or checkout(item)!=remote):
                status="watchOnly"
            else:
                status="update"
        except (ValueError,OSError) as exc:
            status,error="modified",str(exc)
    data=dict(key=item.key,displayName=item.name,group=6,source="local",icon="folder",
              title=item.description[:92],summary=item.description,original=item.description,
              example="请用这个技能帮我完成当前任务。",tip="可在本机目录中查看完整说明。",
              localized=bool(brief),manual=item.manual,repo=repo,slug=slug,branch=branch,
              url=url,local=True,tracked=bool(record),category="本机技能",candidate=hint.get("url",""),
              disabled=item.disabled,reason=reason,path=str(item.path),deps=[],status=status,
              count=count,error=error,installed=current,latest=latest,exists=True,available=False)
    if brief:
        data.update(brief)
    return data


def rows(m,state):
    entries,issues=discover(m,state)
    return [row(m,state,item) for item in entries.values()],issues


def folder_update(path,old,files):
    from manager import read_tree,write_tree
    # Stage on the same volume. Keep the previous folder until the replacement is verified.
    with tempfile.TemporaryDirectory(prefix=".skilldock-",dir=path.parent) as scratch:
        stage=Path(scratch)/"next"
        previous=Path(scratch)/"previous"
        write_tree(stage,files)
        if read_tree(stage)!=files or read_tree(path)!=old:
            raise ValueError("暂存校验失败或本机文件已变化。")
        path.rename(previous)
        try:
            if read_tree(previous)!=old:
                raise ValueError("检测到同时修改，已停止更新。")
            stage.rename(path)
        except Exception:
            previous.rename(path)
            raise


def git_update(item,remote,base,latest):
    git=git_source.executable()
    if not git or checkout(item)!=remote or remote.path:
        raise ValueError("Git 不可用或本机分支已变化。")
    with tempfile.TemporaryDirectory(prefix="SkillDock-Hooks-") as empty:
        def run(*args):
            return git_source.run(git,item.path,"-c","core.hooksPath="+empty,
                                  "-c","core.fsmonitor=false","-c","submodule.recurse=false",
                                  "--no-optional-locks",*args)
        def clean():
            return (run("rev-parse","--verify","HEAD").strip().decode()==base
                    and not run("status","--porcelain","-uall","--ignore-submodules=none"))
        if not clean():
            raise ValueError("本机 Git 有独立提交或未保存的修改，已保留。")
        run("fetch","--quiet","--no-tags","--no-recurse-submodules","--no-write-fetch-head",
            "https://github.com/"+remote.slug+".git",latest)
        run("merge-base","--is-ancestor",base,latest)
        if not clean() or checkout(item)!=remote:
            raise ValueError("本机仓库在更新期间发生了变化。")
        run("merge","--ff-only","--no-autostash","--no-overwrite-ignore","--no-edit",latest)


def apply(m,state,item,expected):
    from manager import read_tree,write_tree,now
    record=binding(state,item)
    if not record or row(m,state,item)["status"]!="update" or record["latest"]["ref"]!=expected:
        raise ValueError("更新状态已变化或本机有改动，请重新检查。")
    old=content(item.path)
    current=record["base"]
    latest=record["latest"]
    if not same(old,m.fetch(current["ref"])):
        raise ValueError("本机技能已变化，取消更新。")
    new=m.fetch(expected)
    backup=m.data/"backups"/item.key/uuid4().hex
    write_tree(backup,old)
    if read_tree(backup)!=old:
        raise ValueError("备份校验失败，已停止更新。")
    if record.get("checkout"):
        git_update(item,sources.Remote(**record["remote"]),current["sha"],latest["sha"])
    else:
        folder_update(item.path,old,new)
    if not same(content(item.path),new):
        raise ValueError(f"更新后校验未通过，原文件备份在 {backup}")
    record["base"]=latest.copy()
    entry=dict(key=item.key,at=now(),old=current["sha"],new=latest["sha"],backup=str(backup))
    state["history"]=[entry,*state["history"][:199]]
    m.save(state)
