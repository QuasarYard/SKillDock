"""Edit the Git commit identity for this working tree only, without network access."""
import ctypes
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def git(*args, optional=False):
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
        env.pop(key, None)
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True,
                            encoding="utf-8", errors="replace", env=env,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if result.returncode and not (optional and result.returncode == 1):
        raise RuntimeError("无法读写本仓库配置。请检查目录权限和 Git 安装。")
    return result.stdout.strip()


def identity():
    if not (ROOT/".git").exists() or Path(git("rev-parse","--show-toplevel")).resolve()!=ROOT:
        raise RuntimeError("请先在 SkillDock 目录运行 git init -b main，或使用 Git 克隆的项目。")
    return tuple(git("config","--local","--get","user."+k,optional=True) for k in ("name","email"))


def save(name,email):
    name,email=name.strip(),email.strip()
    if not name or re.search(r"[<>\x00-\x1f\x7f]",name):
        raise ValueError("请填写你的个人提交署名。")
    if not re.fullmatch(r"[^<>\s@\x00-\x1f]+@[^<>\s@\x00-\x1f]+\.[^<>\s@\x00-\x1f]+",email):
        raise ValueError("请输入完整的个人邮箱或 GitHub 隐私邮箱。")
    prev=identity()
    try:
        git("config","--local","user.useConfigOnly","true")
        for key,value in (("email",email),("name",name)):
            git("config","--local","--replace-all","user."+key,value)
        if identity()!=(name,email):
            raise RuntimeError("配置校验失败，请重试。")
    except Exception:
        for key,value in zip(("name","email"),prev):
            git("config","--local","--replace-all","user."+key,value)
        raise


def main():
    import tkinter as tk
    from tkinter import messagebox
    if sys.platform=="win32":
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    w=tk.Tk()
    w.withdraw()
    w.title("SkillDock  ·  个人 Git 署名")
    w.resizable(False,False)
    w.configure(bg="white")
    try:
        values=identity()
    except (OSError,RuntimeError) as exc:
        messagebox.showerror("SkillDock",str(exc),parent=w)
        w.destroy()
        return
    if (ROOT/"web/app.ico").exists():
        w.iconbitmap(str(ROOT/"web/app.ico"))
    font="Microsoft YaHei UI"
    panel=tk.Frame(w,bg="white",padx=30,pady=20)
    panel.pack(fill="x")
    def line(text,color="#172844",size=10,bold=False,space=0):
        label=tk.Label(panel,text=text,fg=color,bg="white",font=(font,size,"bold" if bold else "normal"),anchor="w")
        label.pack(fill="x",pady=(space,0))
        return label
    line("SkillDock    /    本地 Git 仓库","#215aca",10,True)
    line("设置个人提交署名",size=16,bold=True,space=8)
    line("仅对此项目生效。保留全局设置，不会登录或上传到 GitHub。","#5b6c88",10,space=4)
    inputs=[]
    for label,value in zip(("用户名或提交署名","个人邮箱"),values):
        line(label,bold=True,space=15)
        border=tk.Frame(panel,bg="#cbd7ec",padx=1,pady=1)
        border.pack(fill="x",pady=(6,0))
        entry=tk.Entry(border,font=(font,11),width=45,bd=0,highlightthickness=0,fg="#142848",
                       bg="#f8faff",insertbackground="#245fdb",exportselection=False)
        entry.pack(fill="x",ipadx=9,ipady=7)
        entry.insert(0,value)
        inputs.append(entry)
    line("邮箱会写入提交历史。希望保密时可用 GitHub 的 noreply 邮箱。","#586984",9,space=8)
    status=line("","#a83827",9,space=8)
    buttons=tk.Frame(panel,bg="white")
    buttons.pack(fill="x",pady=(4,0))
    def submit(event=None):
        try:
            save(*(e.get() for e in inputs))
        except (ValueError,OSError,RuntimeError) as error:
            status.config(text=str(error))
            return
        status.config(text="已保存到本项目，正在关闭窗口。",fg="#14754b")
        primary.config(state="disabled")
        w.after(1100,w.destroy)
    primary=tk.Button(buttons,text="保存到此仓库",command=submit,bg="#2962d9",fg="white",
                      activebackground="#214cb0",activeforeground="white",relief="flat",cursor="hand2",
                      font=(font,10,"bold"),padx=16,pady=6)
    primary.pack(side="right")
    tk.Button(buttons,text="取消",command=w.destroy,bg="#edf2fa",fg="#324564",font=(font,10),
              relief="flat",padx=15,pady=6,cursor="hand2").pack(side="right",padx=10)
    inputs[0].bind("<Return>",lambda e:inputs[1].focus_set())
    inputs[1].bind("<Return>",submit)
    w.bind("<Escape>",lambda event:w.destroy())
    w.update_idletasks()
    w.geometry("+%d+%d"%((w.winfo_screenwidth()-w.winfo_reqwidth())//2,(w.winfo_screenheight()-w.winfo_reqheight())//2))
    w.deiconify()
    w.attributes("-topmost",True)
    w.lift()
    w.after(100,inputs[0].focus_force)
    w.after(1600,lambda:w.attributes("-topmost",False))
    w.mainloop()


if __name__=="__main__":
    main()
