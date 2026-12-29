"""Read-only, pinned GitHub downloads and deterministic Codex adaptations."""
import io
import re
import stat
import urllib.request
import zipfile
from ntpath import isreserved
import yaml
from catalog import CATALOG, REPOS, SETUP

ADAPTER = 1
MAX_BYTES = 64 * 1024 * 1024


def head(repo):
    slug,branch=(REPOS[repo],"main") if isinstance(repo,str) else (repo.slug,repo.branch)
    req = urllib.request.Request(f"https://api.github.com/repos/{slug}/commits/{branch}",
                                 headers={"Accept": "application/vnd.github.sha", "User-Agent": "SkillDock"})
    with urllib.request.urlopen(req, timeout=18) as res:
        value = res.read(128).decode().strip()
    if not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("无法识别上游提交号")
    return value


def validate_path(name):
    if not name or len(name) > 220:
        raise ValueError("文件路径无效")
    for part in name.split("/"):
        if (part in ("", ".", "..") or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
                or part.endswith((" ", ".")) or isreserved(part)
                or part.lower() in {".git", ".hg", ".svn"}):
            raise ValueError(f"不安全的文件路径 {name}")


def discover(buf, remote, sha):
    prefix=f"{remote.slug.split('/')[1]}-{sha}/"
    found=[]
    with zipfile.ZipFile(io.BytesIO(buf)) as z:
        for entry in z.namelist():
            if entry.lower().startswith(prefix.lower()) and entry.endswith("/SKILL.md"):
                path=entry[len(prefix):].rpartition("/")[0]
                if path==remote.path:
                    return [path]
                if not remote.path or path.startswith(remote.path+"/"):
                    found.append(path)
    return sorted(found)


def extract(buf, repo, sha, *, paths=None):
    """Select only allowlisted paths. Never extract a repository wholesale."""
    dirname = (REPOS[repo] if isinstance(repo,str) else repo.slug).split("/")[1]
    paths = paths or {s.path:s.key for s in CATALOG if s.repo==repo}
    root = f"{dirname}-{sha}".lower()
    paths = {(p+"/" if p else ""):key for p,key in paths.items()}
    files = {key: {} for key in paths.values()}
    seen = set()
    count = 0
    with zipfile.ZipFile(io.BytesIO(buf)) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            base,sep,path=entry.filename.partition("/")
            if not sep or base.lower()!=root:
                continue
            targets=[(key,path[len(p):]) for p,key in paths.items() if path.startswith(p)]
            if not targets:
                continue
            for _,name in targets:
                validate_path(name)
            count += entry.file_size
            if (count > MAX_BYTES or len(seen) >= 3000 or
                    stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                    or entry.filename.casefold() in seen):
                raise ValueError("上游压缩包包含不支持的文件、重复路径或内容过大")
            seen.add(entry.filename.casefold())
            data=archive.read(entry)
            for key,name in targets:
                files[key][name] = data
    return files


def archive(repo, sha):
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("无效的提交号")
    slug=REPOS[repo] if isinstance(repo,str) else repo.slug
    url = f"https://codeload.github.com/{slug}/zip/{sha}"
    with urllib.request.urlopen(url, timeout=35) as res:
        buf = res.read(MAX_BYTES + 1)
    if len(buf) > MAX_BYTES:
        raise ValueError("上游仓库压缩包超过 64 MiB")
    return buf


def download(repo, sha, *, paths=None):
    return extract(archive(repo,sha), repo, sha, paths=paths)


def metadata(files):
    data = yaml.safe_load(files.get("agents/openai.yaml", b"{}")) or {}
    if not isinstance(data, dict):
        raise ValueError("openai.yaml 格式异常")
    return data


def manual(files):
    return metadata(files).get("policy", {}).get("allow_implicit_invocation") is False


def adapt(skill, files):
    files = files.copy()
    if "SKILL.md" not in files:
        raise ValueError("上游目录已移动或缺少 SKILL.md，已保留本地版本")
    raw = files["SKILL.md"].decode("utf-8-sig").replace("\r\n", "\n")
    match = re.match(r"^---\n(.*?)\n---[ \t]*\n(.*)$", raw, re.S)
    if not match or not match[2].strip():
        raise ValueError("SKILL.md 格式异常")
    fields, body = yaml.safe_load(match[1]), match[2]
    if (not isinstance(fields, dict) or fields.get("name") != skill.upstream
            or not isinstance(fields.get("description"), str) or not fields["description"].strip()):
        raise ValueError("上游技能改名或描述异常，需检查")
    info = metadata(files)
    explicit = fields.pop("disable-model-invocation", False)
    fields.pop("argument-hint", None)
    fields["name"] = skill.key
    if skill.group != 5:
        fields["description"] = fields["description"].replace(f"/{skill.upstream}", f"${skill.key}")
    if explicit:
        info.setdefault("policy", {})["allow_implicit_invocation"] = False
    if skill.repo == "cursor":
        ui = info.setdefault("interface", {})
        ui.setdefault("display_name", "TDD Bugfix" if skill.key == "tdd-bugfix" else skill.key.replace("-", " ").title())
        ui.setdefault("short_description", skill.title)
    if skill.group != 5 and skill.key == "create-verification-skill":
        body = body.replace(".cursor/skills/verify-", ".agents/skills/verify-")
    if skill.group != 5 and skill.key == "no-prose":
        body = body.replace("\x60.cursor/skills/**\x60", "\x60.cursor/skills/**\x60, \x60.agents/skills/**\x60")
    if skill.group != 5 and skill.key == "grill-me":
        body = body.replace('Call the Skill tool with "grilling".',
                            "Read ../grilling/SKILL.md and follow its interview process now.")
    if skill.deps:
        refs = ", ".join(f"[{dep}](../{dep}/SKILL.md)" for dep in skill.deps)
        body = body.replace("/" + SETUP, "$" + SETUP)
        body = f"\nCodex: When this workflow calls another skill, read its local SKILL.md and follow it. Related skills: {refs}.\n" + body
    def dump(value):
        return yaml.safe_dump(value, allow_unicode=True, sort_keys=False, width=4096)
    files["SKILL.md"] = ("---\n" + dump(fields) + "---\n" + body).encode()
    if info:
        files["agents/openai.yaml"] = dump(info).encode()
    if not isinstance(info.get("policy", {}).get("allow_implicit_invocation", True), bool):
        raise ValueError("调用策略格式异常")
    return files
