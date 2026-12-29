from pathlib import Path
import sys
import traceback
import ctypes
try:
    if "--watch" in sys.argv:
        from watcher import run
        run()
        raise SystemExit(0)
    if set(sys.argv[1:]).intersection({"--install","--pull","--check","--disable-watch"}):
        from maintenance import run_command
        raise SystemExit(run_command(sys.argv[1:]))
    from desktop import main
    raise SystemExit(main())
except Exception:
    log = Path(__file__).resolve().parents[1] / "startup-error.log"
    log.write_text(traceback.format_exc(), encoding="utf-8")
    ctypes.windll.user32.MessageBoxW(None, f"启动失败，错误详情见 {log}", "SkillDock", 16)
    raise
