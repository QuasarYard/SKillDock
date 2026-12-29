"""Use one directory junction per managed skill. Other Codex content stays untouched."""
import os
from pathlib import Path
import tempfile
from uuid import uuid4


def validate(m, value):
    path=Path(value).expanduser()
    if (not path.is_absolute() or path.parent==path or str(path).startswith("\\\\")
            or path.is_junction() or path.is_symlink()):
        raise ValueError("请选择本机磁盘上的独立文件夹，不能是盘符根目录或链接")
    path=path.resolve()
    default=m.home/"skills"
    if path==default:
        return path
    app=Path(__file__).resolve().parents[1]
    for other in (default,m.data,app):
        if path.is_relative_to(other) or other.is_relative_to(path):
            raise ValueError("技能目录不能与 Codex 默认目录、数据目录或程序目录互相包含")
    return path


def ours(link, target):
    return link.is_junction() and link.resolve()==target.resolve()


def point(link, dest):
    import _winapi
    if os.path.lexists(link):
        if ours(link,dest):
            return False
        raise ValueError(f"Codex 全局目录已有同名文件，已保留 {link.name}")
    _winapi.CreateJunction(str(dest),str(link))
    if not ours(link,dest):
        raise ValueError("无法建立 Codex 目录连接")
    return True


def ensure(m):
    for path in (m.skills,m.home/"skills"):
        if path.is_symlink() or path.is_junction():
            raise ValueError("技能根目录为链接，已停止写入")
        path.mkdir(parents=True,exist_ok=True)


def move(m, value):
    from manager import read_tree,write_tree,atomic_file
    from sources import catalog
    with m.writing():
        state=m.load()
        old=m.skills
        default=m.home/"skills"
        new=validate(m,value)
        if new==old:
            return dict(moved=0,path=str(new))
        if new.is_relative_to(old) or old.is_relative_to(new):
            raise ValueError("新旧技能目录不能互相包含")
        ensure(m)
        new.mkdir(parents=True,exist_ok=True)
        plan=[]
        keys=catalog(state)
        for key in state["installed"]:
            if key not in keys:
                raise ValueError("安装记录中含无效的技能名")
            src,dest,link=old/key,new/key,default/key
            if old!=default and os.path.lexists(link) and not ours(link,src):
                raise ValueError(f"Codex 入口已被其他文件占用，无法迁移 {key}")
            files=read_tree(src)
            if files is None:
                if old!=default and os.path.lexists(link):
                    raise ValueError(f"请先补齐缺失的技能 {key}")
                continue
            if new!=default and os.path.lexists(dest):
                if read_tree(dest)!=files:
                    raise ValueError(f"新目录已有不同内容的 {key}，没有覆盖")
            plan.append((key,src,dest,link,files))
        recovery=m.data/"locations"/uuid4().hex
        changes=[]
        try:
            for key,src,dest,link,files in plan:
                if read_tree(src)!=files:
                    raise ValueError(f"{key} 在迁移期间发生变化")
                # Back up a physical Codex directory, or detach only our junction.
                if src==link:
                    recovery.mkdir(parents=True,exist_ok=True)
                    src.rename(recovery/key)
                    changes.append(("restore",recovery/key,src))
                elif ours(link,src):
                    link.rmdir()
                    changes.append(("point",link,src))
                if not os.path.lexists(dest):
                    with tempfile.TemporaryDirectory(dir=new,prefix=".skilldock-") as scratch:
                        temp=Path(scratch)/key
                        write_tree(temp,files)
                        if read_tree(temp)!=files:
                            raise ValueError(f"{key} 文件校验失败")
                        temp.rename(dest)
                    changes.append(("copy",dest,None))
                if read_tree(dest)!=files:
                    raise ValueError(f"{key} 目标冲突")
                if new!=default and point(link,dest):
                    changes.append(("unlink",link,dest))
            state["storage"]=str(new)
            m.save(state)
            m.skills=new
        except Exception:
            for action,a,b in reversed(changes):
                if action=="unlink" and ours(a,b):
                    a.rmdir()
                elif action=="copy":
                    # Preserve even failed copies outside Codex discovery.
                    if new==default:
                        recovery.mkdir(parents=True,exist_ok=True)
                        a.rename(recovery/a.name)
                elif action=="point":
                    point(a,b)
                elif action=="restore":
                    a.rename(b)
            raise
        atomic_file(m.data/"skill-root.txt",str(new).encode("utf-16-le"))
        return dict(moved=len(plan),path=str(new))
