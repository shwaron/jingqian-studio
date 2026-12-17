@echo off
cd /d "%~dp0"
start "" /b pythonw.exe -X utf8 app.py --open
