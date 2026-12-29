"""An offline migration file contains only tracked snapshots and their GitHub coordinates."""
import base64
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4
import zipfile

import sources
import briefs
import local_skills
import upstream
from manager import BY_KEY, encode, now

LIMIT=256*1024*1024


def export_entries(m,state):
    for key,skill in sources.catalog(state).items():
        entry=state["installed"].get(key)
        if entry:
            files=m.fetch(entry["ref"])
            brief=briefs.cached(m,briefs.identifier(briefs.document(files))) if skill.group==5 else None
            yield key,skill,entry,files,brief
    # Existing local directories are never archived. Only a verified public snapshot is portable.
    for key,item in local_skills.discover(m,state)[0].items():
        record=local_skills.binding(state,item)
        if not record or item.disabled or item.name!=key:
            continue
        original=m.fetch(record["base"]["ref"])
        remote=sources.Remote(**record["remote"])
        skill,files=sources.prepare(remote,original)
        if skill.key!=key:
            continue
        doc={"name":skill.upstream,"description":skill.description.strip()}
        entry={"sha":record["base"]["sha"],"ref":hashlib.sha256(encode(files)).hexdigest()}
        yield key,skill,entry,files,briefs.cached(m,briefs.identifier(doc))


def export_file(m, filename):
    target=Path(filename).resolve()
    if target.suffix.lower()!=".skills":
        raise ValueError("换机包请使用 .skills 扩展名")
    with m.writing():
        state=m.load()
        if target.is_relative_to(m.skills) or target.is_relative_to(m.data):
            raise ValueError("请将换机包保存到技能目录和管理器数据目录之外")
        metadata={"format":"SkillDock/1","created":now(),"gitOnly":bool(state.get("gitOnly")),"items":[]}
        temp=target.with_name(uuid4().hex+".tmp")
        try:
            size=0
            with zipfile.ZipFile(temp,"x",compression=zipfile.ZIP_DEFLATED) as z:
                for key,skill,entry,files,brief in export_entries(m,state):
                    raw=encode(files)
                    size+=len(raw)
                    if size>LIMIT:
                        raise ValueError("换机包超出 256 MiB 上限")
                    info={"key":key,"sha":entry["sha"],"ref":entry["ref"]}
                    if skill.group==5:
                        info["custom"]=skill.record()
                        if brief:
                            info["brief"]=brief
                    metadata["items"].append(info)
                    z.writestr(f"versions/{key}.json",raw)
                if not metadata["items"]:
                    raise ValueError("没有可以导出的已安装版本")
                z.writestr("manifest.json",json.dumps(metadata,ensure_ascii=False,indent=2).encode())
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    return dict(count=len(metadata["items"]),path=str(target))


def read_file(filename):
    file=Path(filename)
    if file.stat().st_size>LIMIT+4*1024**2:
        raise ValueError("换机包过大")
    with zipfile.ZipFile(file) as z:
        infos=z.infolist()
        if (len(infos)>1001 or len({i.filename for i in infos})!=len(infos) or
                sum(i.file_size for i in infos)>LIMIT+4*1024**2 or z.getinfo("manifest.json").file_size>4*1024**2):
            raise ValueError("换机包结构或大小无效")
        manifest=json.loads(z.read("manifest.json"))
        if manifest.get("format")!="SkillDock/1" or not manifest.get("items"):
            raise ValueError("无法识别这个换机包")
        loaded=[]
        seen=set()
        for info in manifest["items"]:
            key=sources.valid_key(info["key"])
            sha=info["sha"]
            if key in seen or not re.fullmatch(r"[0-9a-f]{40}",sha):
                raise ValueError("换机包中含重复项或来源版本无效")
            seen.add(key)
            skill=sources.from_record(key,info["custom"]) if "custom" in info else BY_KEY[key]
            raw=z.read(f"versions/{key}.json")
            if len(raw)>96*1024**2 or hashlib.sha256(raw).hexdigest()!=info["ref"]:
                raise ValueError(f"{key} 文件校验失败")
            values=json.loads(raw)
            if len(values)>3000 or len({p.casefold() for p in values})!=len(values):
                raise ValueError("换机包文件过多或文件名重复")
            for p in values:
                upstream.validate_path(p)
            files={k:base64.b64decode(v,validate=True) for k,v in values.items()}
            if sum(len(f) for f in files.values())>upstream.MAX_BYTES or sources.fields(files)["name"]!=key:
                raise ValueError(f"{key} 的技能内容或名称无效")
            upstream.manual(files)
            brief=info.get("brief")
            loaded.append((skill,files,sha,brief if skill.group==5 and briefs.valid(brief) else None))
    return loaded,manifest.get("gitOnly") is True


def restore(m,filename):
    loaded,strict=read_file(filename)
    result={"done":[],"skipped":[],"failed":{}}
    with m.writing():
        m._ensure_root()
        state=m.load()
        if strict:
            state["gitOnly"]=True
            m.save(state)
        for skill,files,sha,brief in loaded:
            key=skill.key
            state=m.load()
            existing=sources.catalog(state).get(key)
            if (existing and skill.group==5 and existing.remote!=skill.remote) or any(
                    (d/key).exists() or (d/key).is_symlink() or (d/key).is_junction()
                    for d in (m.skills,m.home/"skills")):
                result["skipped"].append(key)
                continue
            try:
                m._insert(state,skill,files,sha,"offline")
                result["done"].append(key)
                if brief:
                    ref=briefs.identifier(briefs.document(files))
                    if not briefs.cached(m,ref):
                        try:
                            briefs.save(m,ref,brief)
                        except OSError:
                            pass
            except Exception as exc:
                result["failed"][key]=str(exc)
    return result
