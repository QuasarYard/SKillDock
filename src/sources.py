"""Validated GitHub coordinates and a per-profile catalog of user-added skills."""
from dataclasses import dataclass, asdict, replace
import hashlib
import re
from urllib.parse import urlsplit, unquote, quote
import yaml

from catalog import BY_KEY
from upstream import validate_path, manual, adapt

MAX_CHOICES = 1000
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def valid_key(name):
    if not isinstance(name,str) or len(name)>64 or not NAME.fullmatch(name):
        raise ValueError("技能名需为 1–64 位小写字母、数字或单连字符")
    validate_path(name)
    return name


@dataclass(frozen=True)
class Remote:
    slug: str
    branch: str
    path: str

    def __post_init__(self):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100}", self.slug):
            raise ValueError("GitHub 仓库名无效")
        if self.slug.split('/')[1] in {'.','..'}:
            raise ValueError("GitHub 仓库名无效")
        if (not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,180}", self.branch)
                or '..' in self.branch or self.branch.endswith(('.','.lock'))):
            raise ValueError("请使用有效的 GitHub 分支链接")
        if self.path:
            validate_path(self.path)

    @property
    def repo(self):
        return "gh-" + hashlib.sha256(f"{self.slug.lower()}@{self.branch}".encode()).hexdigest()[:24]

    @property
    def url(self):
        url = f"https://github.com/{self.slug}"
        if self.path or self.branch!='HEAD':
            url+=f"/tree/{self.branch}"
        return url+("/"+quote(self.path) if self.path else "")


def parse_url(value):
    if not isinstance(value,str) or len(value)>1700:
        raise ValueError("请粘贴 GitHub 链接")
    u=urlsplit(value.strip())
    if u.scheme!='https' or u.netloc.lower()!='github.com':
        raise ValueError("仅支持 https://github.com/ 下的公开仓库、技能文件夹或 SKILL.md 链接")
    parts=unquote(u.path.strip('/'),errors="strict").split('/')
    if len(parts)<2:
        raise ValueError("请提供完整的仓库链接")
    slug=parts[0]+'/'+parts[1].removesuffix('.git')
    if len(parts)==2:
        return Remote(slug,'HEAD','')
    if len(parts)<4 or parts[2] not in ('tree','blob'):
        raise ValueError("请粘贴仓库、技能文件夹或 SKILL.md 链接")
    if parts[2]=='blob' and parts[-1]!='SKILL.md':
        raise ValueError("文件链接必须指向 SKILL.md")
    path=parts[4:]
    if path and path[-1]=='SKILL.md':
        path.pop()
    return Remote(slug,parts[3],'/'.join(path))


def fields(files):
    if not files.get("SKILL.md") or len(files["SKILL.md"])>1024*1024:
        raise ValueError("未找到有效的 SKILL.md")
    raw=files["SKILL.md"].decode("utf-8-sig").replace("\r\n","\n")
    match=re.match(r"^---\n(.*?)\n---[ \t]*\n(.*)$",raw,re.S)
    if not match or not match[2].strip() or len(match[1])>16384:
        raise ValueError("SKILL.md 缺少有效的 YAML 信息或正文")
    d=yaml.safe_load(match[1])
    if not isinstance(d,dict) or any(not isinstance(d.get(k),str) or not d[k].strip() for k in ("name","description")):
        raise ValueError("SKILL.md 需要 name 和 description")
    if len(d["name"])>128 or len(d["description"])>1024:
        raise ValueError("技能名或描述过长")
    return d


@dataclass(frozen=True)
class CustomSkill:
    key: str
    remote: Remote
    upstream: str
    description: str
    group=5
    deps=()

    @property
    def path(self):
        return self.remote.path

    @property
    def repo(self):
        return self.remote.repo

    def record(self):
        return asdict(self)

    def public(self):
        desc=self.description
        return dict(key=self.key, group=5, source="github", icon="box",
                    title=desc[:92],summary=desc,example="按这个技能的流程帮我完成当前任务。",
                    tip="更新时会继续跟踪这个 GitHub 目录。需要跨电脑使用时，可在本机已装中加入全局库。",
                    deps=[],repo=self.repo,path=self.path,category="链接安装",url=self.remote.url,
                    custom=True, slug=self.remote.slug, branch=self.remote.branch)


def from_record(key,d):
    valid_key(key)
    if key in BY_KEY or key!=d.get("key"):
        raise ValueError("自定义技能名与现有清单冲突")
    remote=Remote(**d["remote"])
    if not isinstance(d["upstream"],str) or not isinstance(d["description"],str):
        raise ValueError("技能信息无效")
    return CustomSkill(key,remote,d["upstream"],d["description"])


def catalog(state):
    return {**BY_KEY,**{k:from_record(k,d) for k,d in state.get("custom",{}).items()}}


def prepare(remote, files):
    meta=fields(files)
    name=meta["name"]
    key=re.sub(r"[^a-z0-9]+","-",name.lower()).strip('-')[:64].rstrip('-') or 'my-skill'
    try:
        valid_key(key)
    except ValueError:
        key='my-skill'
    skill=CustomSkill(key,remote,name,meta["description"])
    return skill, adapt(skill,files)


def describe(manager, remote, pins=None):
    """Read a pinned revision once and keep the selection in memory until the user installs."""
    import git_source,upstream
    state=manager.load()
    cache=manager.data/"git"/(remote.repo+".git")
    source="git"
    try:
        sha=pins.get(remote.repo) if pins is not None else None
        if not sha:
            sha=git_source.fetch(remote,cache)
            if pins is not None:
                pins[remote.repo]=sha
        candidates=git_source.discover(remote,cache,sha)
        def load(path):
            return git_source.read(remote,cache,sha,paths={path:"pick"})["pick"]
    except git_source.GitUnavailable:
        if state.get("gitOnly"):
            raise
        source="https"
        sha=upstream.head(remote)
        archive=upstream.archive(remote,sha)
        candidates=upstream.discover(archive,remote,sha)
        def load(path):
            return upstream.extract(archive,remote,sha,paths={path:"pick"})["pick"]
    if not candidates:
        raise ValueError("该目录没有 SKILL.md。请检查 GitHub 链接或选择包含技能的子目录。")
    if len(candidates)>MAX_CHOICES:
        raise ValueError("仓库内技能较多，请粘贴更具体的文件夹链接")
    if len(candidates)>1:
        return dict(choices=[dict(path=p,url=replace(remote,path=p).url) for p in candidates],
                    source=source,sha=sha),None
    remote=replace(remote,path=candidates[0])
    files=load(remote.path)
    skill,converted=prepare(remote,files)
    info=dict(key=skill.key,description=skill.description,sha=sha,manual=manual(converted),
              count=len(converted),url=remote.url,source=source,slug=remote.slug,
              scripts=[k for k in converted if k.lower().endswith((".py",".js",".sh",".ps1",".exe",".cmd",".bat",".vbs",".dll"))])
    return info,(skill,files,sha,source)
