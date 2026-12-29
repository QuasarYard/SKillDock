"""Resolve a pasted documentation link to reviewable public GitHub sources."""
from html.parser import HTMLParser
import ipaddress
import re
import socket
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
import sources


def github(url):
    u=urlsplit(url.strip())
    if u.scheme!="https":
        raise ValueError("仅支持 HTTPS 链接。")
    if u.netloc.lower()=="raw.githubusercontent.com":
        segments=u.path.strip("/").split("/")
        if len(segments)<4:
            raise ValueError("原始文件链接缺少分支或文件路径。")
        if segments[2:4]==["refs","heads"]:
            del segments[2:4]
        url="https://github.com/"+"/".join(segments[:2])+"/blob/"+"/".join(segments[2:])
        u=urlsplit(url)
    if u.netloc.lower()!="github.com":
        raise ValueError("请选择 GitHub 技能链接。")
    parts=u.path.strip("/").split("/")
    if len(parts)>=5 and parts[2]=="blob" and parts[-1].lower().startswith("readme") and parts[-1].lower().endswith(".md"):
        parts[2]="tree"
        url="https://github.com/"+"/".join(parts[:-1])
    return sources.parse_url(url)


def check_url(url):
    u=urlsplit(url)
    if (len(url)>1700 or u.scheme!="https" or not u.hostname or u.username is not None or
            u.password is not None or u.port not in (None,443) or "\\" in u.netloc):
        raise ValueError("请输入不含账号信息的公开 HTTPS 说明页。")
    addresses=socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("不读取本机或内网说明页。")


class PublicRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        check_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found={}

    def add(self,url):
        if not url.startswith(("https://github.com/","https://raw.githubusercontent.com/")):
            return
        try:
            remote=github(url)
        except ValueError:
            return
        self.found[remote.url]=dict(url=remote.url,path=remote.slug+("/"+remote.path if remote.path else ""))

    def handle_starttag(self,tag,attrs):
        if tag=="a":
            self.add(dict(attrs).get("href") or "")


def documentation(url):
    check_url(url)
    request=Request(url,headers={"User-Agent":"SkillDock","Accept":"text/html,text/markdown,text/plain"})
    with build_opener(PublicRedirect()).open(request,timeout=12) as response:
        kind=response.headers.get_content_type()
        if kind not in ("text/html","text/plain","text/markdown","text/x-markdown"):
            raise ValueError("该链接未返回网页或 Markdown 说明。")
        raw=response.read(2*1024*1024+1)
    if len(raw)>2*1024*1024:
        raise ValueError("说明页超过 2 MiB，请直接粘贴 GitHub 地址。")
    text=raw.decode("utf-8",errors="replace")
    parser=Links()
    if kind=="text/html":
        parser.feed(text)
    else:
        for link in re.findall(r'https://(?:github\.com|raw\.githubusercontent\.com)/[^\s<>"\]\)]+',text):
            parser.add(link.rstrip(".,;"))
    if not parser.found:
        raise ValueError("说明页中未发现可用的 GitHub 技能链接，请直接粘贴上游地址。")
    return list(parser.found.values())[:100]


def resolve(url):
    u=urlsplit(url.strip())
    if u.netloc.lower() in ("github.com","raw.githubusercontent.com"):
        return github(url),None
    return None,documentation(url)
