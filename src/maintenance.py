"""Windowless maintenance actions for the source launcher."""
import json
import time
import traceback
import windows
import transfer
import shared
from catalog import BY_KEY
from manager import Manager, now, atomic_file


def run_command(args):
    if "--disable-watch" in args:
        windows.toggle(False)
        for _ in range(100):
            if not windows.active():
                return 0
            time.sleep(.1)
        return 1
    m = Manager()
    result = {"at": now(), "path": str(m.skills), "failed": {}}
    try:
        if "--install" in args:
            if "--skills-dir" in args:
                result["location"]=m.change_location(args[args.index("--skills-dir")+1])
                result["path"]=str(m.skills)
            if "--migrate" in args:
                result["migration"]=transfer.restore(m,args[args.index("--migrate")+1])
            result.update(action="install", **shared.install(m,[*BY_KEY,*shared.catalog(m)]))
            result["failed"].update(result.get("migration",{}).get("failed",{}))
            if "--enable-watch" in args:
                windows.toggle(True)
        elif "--pull" in args:
            result.update(action="pull", **m.pull())
        else:
            view = m.check()
            result.update(action="check", updates=[i["key"] for i in view["items"] if i["status"]=="update"])
            result["failed"] = {i["key"]:i["error"] for i in view["items"] if i["error"]}
    except Exception:
        result["failed"]["SkillDock"] = traceback.format_exc()
    atomic_file(m.data / "last-run.json", json.dumps(result, indent=2, ensure_ascii=False).encode())
    return 1 if result["failed"] else 0
