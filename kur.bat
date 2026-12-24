@echo off
rem Kapici kurulumu (Windows). Python 3.11 veya ustu gerekir: python.org
cd /d "%~dp0"
py -3 -m venv .venv 2>nul || python -m venv .venv || goto hata
.venv\Scripts\python -m pip install . || goto hata
if not exist kapici.toml copy ornek\kapici.toml kapici.toml
echo.
echo Kurulum tamam. kapici.toml dosyasina kamera adresini yazin, sonra baslat.bat
if not defined CI pause
exit /b 0
:hata
echo.
echo Kurulum basarisiz. Python 3.11+ kurulu mu?
if not defined CI pause
exit /b 1
