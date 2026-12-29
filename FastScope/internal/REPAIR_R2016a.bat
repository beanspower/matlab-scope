@echo off
setlocal
title FastScope R2016a - repair failed C compilation
pushd "%~dp0" || exit /b 1
set "py=%LOCALAPPDATA%\FastScope\v0.1.1-r2016a\viewer\runtime\python.exe"
if not exist "%py%" goto :missing
"%py%" -B "repair_r2016a.py"
set "rc=%ERRORLEVEL%"
goto :end
:missing
echo Installed FastScope R2016a runtime not found. For a new installation run INSTALL_Online.bat.
set "rc=2"
:end
popd
pause
exit /b %rc%
