@echo off
setlocal
if exist ".venv-source\Scripts\python.exe" (
  ".venv-source\Scripts\python.exe" -X utf8 %*
  exit /b
)
py -3.13 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  py -3.13 -X utf8 %*
  exit /b
)
python.exe -c "import sys;sys.exit(sys.version_info[:2] != (3,13))" >nul 2>&1
if not errorlevel 1 (
  python.exe -X utf8 %*
  exit /b
)
echo Please install Python 3.13 x64 with the Python launcher and Tcl/Tk.
exit /b 1
