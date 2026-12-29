@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
call tools\python.cmd tools\git_identity.py
set "result=%errorlevel%"
popd
if not "%result%"=="0" if "%~1"=="" pause
exit /b %result%
