@echo off
setlocal
title FastScope - MATLAB R2016a x64
pushd "%~dp0" || exit /b 1
if not exist "payload\viewer\runtime\python.exe" goto :missing
if not exist "installer.py" goto :missing
"payload\viewer\runtime\python.exe" -B "installer.py"
set "rc=%ERRORLEVEL%"
goto :done
:missing
echo Missing files. Fully extract the entire ZIP, then run this installer again.
set "rc=2"
:done
popd
pause
exit /b %rc%
