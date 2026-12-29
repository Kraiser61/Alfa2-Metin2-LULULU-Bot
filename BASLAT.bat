@echo off
setlocal
set "ROOT=%~dp0"
set "YOLO_CONFIG_DIR=%ROOT%.config\ultralytics"
set "TORCH_HOME=%ROOT%.config\torch"
cd /d "%ROOT%"
start "" "%ROOT%.venv\Scripts\pythonw.exe" "%ROOT%main.py"
exit /b 0
