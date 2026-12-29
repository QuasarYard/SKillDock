"""A source-controlled catalog, independent from each machine's Codex installation."""
import hashlib
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from uuid import uuid4

import briefs
from catalog import BY_KEY
import local_skills
import location
from manager import atomic_file, digest, read_tree, write_tree
import sources
import upstream


def catalog(m):
    f=m.library/"catalog.json"
    if local_skills.linked(m.library) or local_skills.linked(f):
        raise ValueError("全局清单不能是链接。")
    if not f.exists():
        return {}
    data=json.loads(f.read_bytes())
    if data.get("format")!=1 or not isinstance(data.get("skills"),dict):
        raise ValueError("清单版本或格式不正确")
    entries=data["skills"]
    for key,r in entries.items():
        sources.valid_key(key)
        if key in BY_KEY or not isinstance(r,dict) or set(r)-{"url","files","zh"}:
            raise ValueError("全局清单中有无效或重复的项目")
        if ("url" in r)==("files" in r):
            raise ValueError("每个全局技能只允许一个来源")
        if "url" in r:
            if sources.parse_url(r["url"]).url!=r["url"]:
                raise ValueError("请使用规范的 GitHub 来源，不带查询参数或片段。")
        elif not re.fullmatch("[a-f0-9]{64}",r["files"]):
            raise ValueError("无效的文件版本")
        if "zh" in r and not briefs.valid(r["zh"]):
            raise ValueError("中文说明无效")
    return entries


def save(m,entries):
    raw=json.dumps({"format":1,"skills":entries},ensure_ascii=False,indent=2,sort_keys=True)+"\n"
    atomic_file(m.library/"catalog.json",raw.encode("utf-8"))


def decorate(m,items):
    """Joining the two lists never installs a skill or writes a tracked file."""
    index={i["key"]:i for i in items}
    for i in items:
        i["builtin"]=i["key"] in BY_KEY
        i["shared"]=i["builtin"]
    try:
        entries=catalog(m)
    except (ValueError,OSError,AttributeError,TypeError,RecursionError) as e:
        return f"全局清单读取失败，已保留本机数据。{e}"
    for key,entry in entries.items():
        url=entry.get("url","")
        brief=entry.get("zh",{})
        if key not in index:
            remote=sources.parse_url(url) if url else None
            i=dict(key=key,group=5,icon="box",category="全局添加",builtin=False,source="library",
                   repo=remote.repo if remote else "",slug=remote.slug if remote else "",
                   branch=remote.branch if remote else "",path=remote.path if remote else "",
                   title=brief.get("title") or "安装后可生成中文简述",summary=brief.get("summary") or "此技能可以从全局库安装到本机。",
                   example="请使用这个技能完成当前任务。",tip="安装前请确认来源可信。",url=url,
                   exists=False,available=False,installed={},latest={},libraryOnly=True,manual=None,
                   count=0,status="uninstalled",error="",deps=[])
            i.update(brief)
            items.append(i)
        else:
            i=index[key]
            if url and i.get("url")!=url:
                i["libraryConflict"]=True
            elif not url and i["exists"]:
                try:
                    i["libraryConflict"]=digest(portable_files(location_on_disk(m,i),key))!=entry["files"]
                except (OSError,ValueError):
                    i["libraryConflict"]=True
            if brief and not i.get("localized") and not i.get("libraryConflict"):
                i.update(brief,localized=True)
        i.update(shared=True,libraryUrl=url,hasFiles=not bool(url))
        if i.get("localized") and not i.get("libraryConflict") and i.get("exists"):
            i["canShareBrief"]=brief!={k:i[k] for k in briefs.FIELDS}
    return ""


def unique(keys):
    if not isinstance(keys,list) or not keys or not all(isinstance(k,str) for k in keys):
        raise ValueError("请先勾选技能。")
    return list(dict.fromkeys(sources.valid_key(k) for k in keys))


def add_link(m,picks):
    """Register verified URL previews without committing the downloaded files or installing them."""
    if not isinstance(picks,list) or not 1<=len(picks)<=20:
        raise ValueError("请选择需要加入全局库的技能。")
    with m.writing():
        entries=catalog(m)
        known={i["key"] for i in m.view()["items"]}
        added=[]
        for p in picks:
            key=sources.valid_key(p["key"])
            candidate=m.batch.get(p["token"])
            if not candidate:
                raise ValueError("预览已过期，请重新读取链接。")
            skill,files,_,_=candidate
            url=skill.remote.url
            if key in known or key in entries or any(r.get("url")==url for r in entries.values()):
                raise ValueError(f"{key} 已存在。已安装的技能可在「本机已装」中加入全局库。")
            info={"url":url}
            brief=briefs.cached(m,briefs.identifier(briefs.document(files)))
            if brief:
                info["zh"]=brief
            entries[key]=info
            added.append(key)
        save(m,entries)
        m.batch={}
    return dict(done=added,failed={})


def folder(m,key):
    base=m.library/"files"
    path=base/sources.valid_key(key)
    if any(local_skills.linked(p) for p in (m.library,base,path)) or path.resolve().parent!=base.resolve():
        raise ValueError("全局库的技能目录不能是链接。")
    return path


def portable_files(path,key):
    files=local_skills.content(path)
    if not files or sources.fields(files)["name"]!=key:
        raise ValueError("技能目录与调用名不符，无法加入全局库。")
    clean={}
    for name,value in files.items():
        parts=[s.lower() for s in name.split("/")]
        if "__pycache__" in parts or name.endswith((".pyc",".pyo")):
            continue
        upstream.validate_path(name)
        if (any(s.startswith((".env",".venv")) or s in (".ssh",".codex",".agents","venv","node_modules","auth.json","credentials.json","id_rsa","id_ed25519",
                ".gitignore",".gitattributes",".gitmodules",".idea",".vscode",".pytest_cache",".mypy_cache",".ruff_cache","thumbs.db","desktop.ini") for s in parts)
                or parts[-1].endswith((".pfx",".pem",".key",".exe",".lnk",".dll",".zip",".skills",".log",".local",".bundle",".msi",".pyd"))
                or re.search(rb"BEGIN (?:RSA |OPENSSH )?PRIVATE KEY|github_pat_[a-zA-Z0-9_]{24}|ghp_[A-Za-z0-9]{26}",value)):
            raise ValueError(f"含有不宜共享的文件，请先检查 {name}")
        clean[name]=value
    return clean


def publish_files(m,key,files):
    path=folder(m,key)
    if os.path.lexists(path):
        raise ValueError(f"全局库的 {key} 文件夹已存在，未覆盖。")
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent,prefix=".pending-") as stage:
        temp=Path(stage)/key
        write_tree(temp,files)
        if read_tree(temp)!=files:
            raise ValueError("全局文件暂存校验失败")
        temp.rename(path)


def location_on_disk(m,row):
    key=row["key"]
    path=Path(row["path"]) if row.get("local") else m.skills/key
    return path


def preview(m,op,keys):
    """Review the precise directories and files before a destructive or sharing operation."""
    m.plan=None
    if op not in ("promote","removeLocal","unshare","shareBrief"):
        raise ValueError("未知操作")
    view={r["key"]:r for r in m.view()["items"]}
    entries=catalog(m)
    records=[]
    for key in unique(keys):
        row=view.get(key)
        if not row:
            raise ValueError("技能列表已变化，请刷新。")
        detail={"key":key,"name":row.get("displayName",key)}
        try:
            path=location_on_disk(m,row)
            if op=="promote":
                if row["shared"] or not row["exists"]:
                    raise ValueError("已在全局库中，或尚未安装。")
                if row.get("tracked") or row.get("custom"):
                    detail["url"]=sources.parse_url(row["url"]).url
                else:
                    files=portable_files(path,key)
                    detail.update(files=sorted(files),ref=digest(files),path=str(path),size=sum(map(len,files.values())))
                detail["localized"]=bool(row.get("localized"))
            elif op=="shareBrief":
                if key not in entries or not row.get("canShareBrief"):
                    raise ValueError("没有可保存的中文说明。")
                detail["entry"]=entries[key]
                detail["zh"]={field:row[field] for field in briefs.FIELDS}
            elif op=="unshare":
                if key not in entries:
                    raise ValueError("内置技能不能从默认库移除。")
                detail["entry"]=entries[key]
            else:
                if not row["exists"]:
                    raise ValueError("该技能未安装。")
                detail.update(removal_target(m,path,key))
                dependents=[i["key"] for i in view.values() if i["exists"] and key in i["deps"] and i["key"] not in keys]
                if dependents:
                    raise ValueError("以下技能仍依赖此项，请先一并选择它们。"+"、".join(dependents))
        except (ValueError,OSError) as e:
            detail["error"]=str(e)
        records.append(detail)
    token=uuid4().hex
    m.plan=(token,op,records)
    return dict(token=token,action=op,records=records)


def removal_target(m,path,key):
    """Only direct, real child folders of known personal skill roots are deletable."""
    from manager import codex_home
    home=Path.home() if m.home==codex_home().resolve() else m.home.parent
    roots={m.home/"skills",m.skills,home/".agents/skills"}
    if (not path.is_absolute() or path.name.startswith(".") or path.parent not in roots or
            local_skills.linked(path.parent) or local_skills.linked(path) or
            path.resolve(strict=True).parent!=path.parent.resolve(strict=True) or not path.is_dir()):
        raise ValueError("仅允许删除用户技能根目录的直接子文件夹，不能通过目录链接删除。")
    md=path/"SKILL.md"
    if not md.is_file() or local_skills.linked(md):
        raise ValueError("缺少有效的 SKILL.md。")
    tree=read_tree(path,skip_git=True)
    if not tree:
        raise ValueError("技能已不存在。")
    git=path/".git"
    if os.path.lexists(git) and (not git.is_dir() or local_skills.linked(git)):
        raise ValueError("不能删除链接的 Git 工作区。")
    stat=path.stat()
    return dict(path=str(path),ref=digest(tree),count=len(tree),git=git.is_dir(),inode=str(stat.st_ino))


def remove_local(m,state,row,detail):
    key=row["key"]
    path=location_on_disk(m,row)
    current=removal_target(m,path,key)
    if any(detail[k]!=v for k,v in current.items()):
        raise ValueError("文件或路径已发生变化，请重新确认。")
    default=m.home/"skills"/path.name
    detach=path.parent==m.skills and default!=path and location.ours(default,path)
    if detach:
        default.rmdir()
    try:
        def retry(fn,name,exc):
            p=Path(name)
            if not isinstance(exc,PermissionError) or local_skills.linked(p) or not p.resolve().is_relative_to(path):
                raise exc
            p.chmod(0o700)
            fn(name)
        shutil.rmtree(path,onexc=retry)
    except OSError:
        if detach and path.is_dir():
            location.point(default,path)
        raise
    if row.get("local"):
        identity=hashlib.sha256(str(path).casefold().encode()).hexdigest()
        for group in ("adopted","localHints"):
            state.get(group,{}).pop(identity,None)
    else:
        for group in ("installed","custom","latest","errors"):
            state.get(group,{}).pop(key,None)
    m.save(state)


def confirm(m,options,cancel,notify):
    if not m.plan or m.plan[0]!=options.get("token"):
        raise ValueError("确认信息已过期，请重新选择。")
    token,op,records=m.plan
    m.plan=None
    allow=set(options.get("files",[]))
    result=dict(action=op,done=[],failed={},skipped=[])
    selected=[]
    for detail in records:
        key=detail["key"]
        if "error" in detail or (op=="promote" and detail.get("files") and key not in allow):
            result["skipped"].append(key)
        else:
            selected.append(detail)
    if not selected:
        raise ValueError("没有已确认的可操作技能。")
    if op=="removeLocal" and options.get("delete") is not True:
        raise ValueError("未确认删除本机文件。")
    descriptions={}
    if op=="promote" and options.get("generate") is True:
        items={i["key"]:i for i in m.view()["items"]}
        docs={}
        for d in selected:
            item=items.get(d["key"])
            if item and not item.get("localized"):
                docs[d["key"]]={"name":d["name"],"description":item.get("original",item["summary"])}
        if docs:
            notify(len(docs))
            descriptions,result["warning"]=briefs.generate(m,docs,cancel)
    with m.writing():
        state=m.load()
        entries=catalog(m)
        items={i["key"]:i for i in m.view()["items"]}
        if op=="removeLocal":
            # Delete dependents first. A failed or blocked removal keeps its dependencies.
            selected.sort(key=lambda d: items.get(d["key"],{}).get("group")==4)
        for detail in selected:
            key=detail["key"]
            try:
                row=items[key]
                if op=="removeLocal":
                    if not row["exists"]:
                        raise ValueError("本机技能已改变。")
                    if any(i["exists"] and key in i["deps"] and i["key"] not in result["done"] for i in items.values()):
                        raise ValueError("仍有已安装的技能依赖此项，已保留。")
                    remove_local(m,state,row,detail)
                elif op=="shareBrief":
                    if entries.get(key)!=detail["entry"] or not row.get("canShareBrief") or any(
                            row[field]!=value for field,value in detail["zh"].items()):
                        raise ValueError("中文说明或全局库有变动，请重新核对。")
                    entries[key]=dict(entries[key],zh=detail["zh"])
                    save(m,entries)
                elif op=="unshare":
                    if key not in entries or entries[key]!=detail["entry"]:
                        raise ValueError("全局库已改变，请刷新。")
                    existing=entries[key]
                    if "files" in existing:
                        path=folder(m,key)
                        if not path.is_dir() or digest(read_tree(path))!=existing["files"]:
                            raise ValueError("全局文件有改动，已保留。")
                        if row.get("local") and Path(row["path"]).resolve()==path.resolve():
                            raise ValueError("本机正在引用该目录，请先取消链接。")
                        shutil.rmtree(path)
                    del entries[key]
                    save(m,entries)
                else:
                    if row["shared"] or not row["exists"] or key in entries:
                        raise ValueError("技能已改变，请重新选择。")
                    entry={}
                    zh=descriptions.get(key)
                    if row.get("localized"):
                        zh={field:row[field] for field in briefs.FIELDS}
                    if briefs.valid(zh):
                        entry["zh"]=zh
                    if "url" in detail:
                        remote=sources.parse_url(row["url"])
                        if remote.url!=detail["url"] or any(e.get("url")==remote.url for e in entries.values()):
                            raise ValueError("来源重复或已变动。")
                        entry["url"]=remote.url
                    else:
                        path=location_on_disk(m,row)
                        files=portable_files(path,key)
                        if str(path)!=detail["path"] or digest(files)!=detail["ref"]:
                            raise ValueError("本机文件发生变化，请重新确认。")
                        publish_files(m,key,files)
                        entry["files"]=detail["ref"]
                    entries[key]=entry
                    save(m,entries)
                result["done"].append(key)
            except Exception as e:
                result["failed"][key]=str(e)
    return result


def install(m,keys):
    keys=unique(keys)
    entries=catalog(m)
    if not set(keys)<=entries.keys()|BY_KEY.keys():
        raise ValueError("全局清单已变化，请刷新。")
    default=set()
    def with_dependencies(key):
        if key not in default:
            default.add(key)
            for dep in BY_KEY[key].deps:
                with_dependencies(dep)
    for key in keys:
        if key in BY_KEY:
            with_dependencies(key)
    for key,skill in sources.catalog(m.load()).items():
        if key in keys and key in entries and entries[key].get("url")==skill.public()["url"]:
            default.add(key)
    result=m.install_missing(default) if default else dict(done=[],failed={},skipped=[])
    pins={}
    for key in keys:
        if key in default:
            continue
        entry=entries[key]
        try:
            with m.writing():
                state=m.load()
                m._ensure_root()
                if m.occupied(key,state) or key in local_skills.discover(m,state)[0]:
                    result["skipped"].append(key)
                    continue
                if "url" in entry:
                    remote=sources.parse_url(entry["url"])
                    info,batch=sources.describe(m,remote,pins)
                    if not batch or batch[0].remote!=remote:
                        raise ValueError("链接指向的技能已变化，请重新核实。")
                    if any(s.group==5 and s.remote==remote for s in sources.catalog(state).values()):
                        raise ValueError("本机已用其他名称安装这个来源。")
                    skill,raw,sha,transport=batch
                    skill=replace(skill,key=key)
                    files=upstream.adapt(skill,raw)
                    ref=briefs.identifier(briefs.document(files))
                    m._insert(state,skill,files,sha,transport)
                else:
                    files=read_tree(folder(m,key))
                    if not files or digest(files)!=entry["files"] or sources.fields(files)["name"]!=key:
                        raise ValueError("全局技能文件缺失或已改变。")
                    doc={"name":key,"description":sources.fields(files)["description"].strip()}
                    ref=briefs.identifier(doc)
                    with tempfile.TemporaryDirectory(dir=m.skills,prefix=".pending-") as tmp:
                        stage=Path(tmp)/key
                        write_tree(stage,files)
                        if read_tree(stage)!=files:
                            raise ValueError("文件暂存校验失败。")
                        target=m.skills/key
                        stage.rename(target)
                        try:
                            if m.skills!=m.home/"skills":
                                location.point(m.home/"skills"/key,target)
                        except Exception:
                            target.rename(stage)
                            raise
                if entry.get("zh") and not briefs.cached(m,ref):
                    briefs.save(m,ref,entry["zh"])
                result["done"].append(key)
        except Exception as e:
            result["failed"][key]=str(e)
    return result
