"""Lightweight scheduled check. Never installs or updates a skill."""
import time
from datetime import datetime
import traceback
from windows import RUNNING, STOP, enabled, win32event, win32api
from manager import Manager, atomic_file, now

def run():
    mutex = win32event.CreateMutex(None, True, RUNNING)
    if win32api.GetLastError() == 183:
        raise SystemExit(0)
    stop = win32event.CreateEvent(None, True, False, STOP)
    win32event.ResetEvent(stop)
    m = Manager()
    last_failure = 0
    first = True
    while enabled():
        try:
            repo_status = m.load()["repos"]
            last = min((datetime.fromisoformat(r["attempt"]).timestamp() for r in repo_status.values()), default=0)
            if (first or time.time() - last >= 21600 or time.time() < last) and time.time() - last_failure > 600:
                view = m.check()
                count = sum(i["status"] == "update" for i in view["items"])
                errors = sum(bool(i["error"]) for i in view["items"])
                atomic_file(m.data / "watch.log", f"{now()} updates={count} errors={errors}\n".encode())
                first = False
        except Exception:
            last_failure = time.time()
            atomic_file(m.data / "watch-error.log", traceback.format_exc().encode())
        if win32event.WaitForSingleObject(stop, 60000) != win32event.WAIT_TIMEOUT:
            if not enabled():
                break
            win32event.ResetEvent(stop)
