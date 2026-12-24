@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\kapici.exe (echo Once kur.bat calistirin. & pause & exit /b 1)
.venv\Scripts\kapici kontrol
if not defined CI pause
