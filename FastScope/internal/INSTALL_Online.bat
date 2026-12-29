@echo off
setlocal DisableDelayedExpansion
title FastScope R2016a - Online
if not exist "%~dp0Build-FastScope.ps1" goto missing
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0Build-FastScope.ps1" -Mode Online %*
set "rc=%ERRORLEVEL%"
goto finished
:missing
echo Missing builder. Extract the entire FastScope Lite ZIP before starting.
set "rc=2"
:finished
if not defined FASTSCOPE_NO_PAUSE pause
exit /b %rc%
