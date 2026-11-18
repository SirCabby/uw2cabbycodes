@echo off
rem Builds a standalone dist\UW2SaveEditor.exe (no Python needed to run it).
rem Run this on Windows with Python 3.9+ installed.
setlocal
cd /d "%~dp0.."
py -3 -m pip install --user --upgrade pyinstaller PySide6 || goto fail
py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name UW2SaveEditor uw2editor.py || goto fail
echo.
echo Done: dist\UW2SaveEditor.exe  - copy it anywhere, e.g. next to your SAVE1..SAVE4 folders.
pause
exit /b 0
:fail
echo Build failed.
pause
exit /b 1
