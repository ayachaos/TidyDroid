@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting ADB Storage Cleaner Web Console...
python cli.py serve --port 8765
pause
