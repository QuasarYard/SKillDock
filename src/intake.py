"""Link batches are previewed before any installation. Each choice holds its exact pinned files."""
from uuid import uuid4
import briefs
import doclinks
import sources
import upstream

LIMIT=20


def preview(m,urls,cancel,notify):
    if not isinstance(urls,list) or not 1<=len(urls)<=LIMIT:
        raise ValueError(f"每次请输入 1 至 {LIMIT} 个 GitHub 链接。")
    m.batch={}
    rows,choices,errors=[],{},[]
    pins,docs={},{}
    seen=set()
    total=0
    with m.writing():
        state=m.load()
        tracked={skill.remote:skill.key for skill in sources.catalog(state).values() if skill.group==5}
        for url in dict.fromkeys(urls):
            try:
                remote,links=doclinks.resolve(url)
                if links:
                    for option in links:
                        choices[option["url"]]=option
                    continue
                info,entry=sources.describe(m,remote,pins)
                if not entry:
                    for option in info["choices"]:
                        choices[option["url"]]=option
                    continue
                skill,files,sha,source=entry
                if skill.remote in seen:
                    continue
                seen.add(skill.remote)
                size=sum(len(v) for v in files.values())
                if total+size>2*upstream.MAX_BYTES:
                    raise ValueError("所选文件过大，请分批安装。")
                total+=size
                token=uuid4().hex
                info.update(token=token, conflict=m.occupied(skill.key,state),tracked=tracked.get(skill.remote,""))
                doc=briefs.document(files)
                info["brief"]=briefs.cached(m,briefs.identifier(doc))
                if not info["brief"]:
                    docs[token]=doc
                rows.append(info)
                m.batch[token]=entry
            except Exception as exc:
                errors.append(dict(url=str(url)[:200],message=str(exc)[:300] or "读取失败"))
    for row in rows:
        choices.pop(row["url"],None)
    warning=""
    if choices:
        # Wait for an explicit folder selection before spending any model quota.
        m.batch={}
    elif docs and state.get("autoBrief",True) and briefs.executable():
        notify(len(docs))
        records,warning=briefs.generate(m,docs,cancel)
        for row in rows:
            if row["token"] in records:
                row["brief"]=records[row["token"]]
    return dict(rows=rows,choices=list(choices.values()),errors=errors,warning=warning)


def add(m,picks):
    if not isinstance(picks,list) or not 1<=len(picks)<=LIMIT:
        raise ValueError("请选择要安装的技能。")
    if any(p.get("token") not in m.batch for p in picks):
        raise ValueError("预览已过期，请重新读取链接。")
    keys=[sources.valid_key(p["key"]) for p in picks]
    if len(keys)!=len(set(keys)) or len(set(p["token"] for p in picks))!=len(keys):
        raise ValueError("所选技能的调用名或来源重复。")
    done,failed=[],{}
    for p in picks:
        key=p["key"]
        entry=m.batch[p["token"]]
        try:
            m.add(key,entry[2],entry)
            done.append(key)
            del m.batch[p["token"]]
        except Exception as exc:
            failed[key]=str(exc)
    return dict(key=done[0] if done else "",done=done,failed=failed)
