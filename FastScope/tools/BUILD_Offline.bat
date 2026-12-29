@echo off
setlocal DisableDelayedExpansion
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\internal\Build-Offline-H23.ps1" %*
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" if not defined FASTSCOPE_NO_PAUSE pause
exit /b %rc%
