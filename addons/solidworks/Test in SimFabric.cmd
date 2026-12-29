@echo off
rem Double-click this while your design is open in SOLIDWORKS.
chcp 65001 >nul
set PYTHONUTF8=1
if exist "%~dp0python\python.exe" (
  "%~dp0python\python.exe" "%~dp0solidworks.py"
) else (
  py -3 "%~dp0solidworks.py" || echo If nothing ran, install Python from python.org and try again.
)
pause
