@echo off
setlocal
pushd "%~dp0" || exit /b 1
"payload\viewer\runtime\python.exe" "payload\viewer\launch_fastscope.py" %*
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" pause
exit /b %RC%
