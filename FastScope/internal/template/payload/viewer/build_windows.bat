@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt "pyinstaller>=6.14,<7" || goto :fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name FastScope launch_fastscope.py || goto :fail
echo Done. Keep the ENTIRE folder dist\FastScope together.
exit /b 0
:fail
echo Build failed. Check the messages above.
exit /b 1
