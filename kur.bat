@echo off
rem Kapici kurulumu (Windows). 64 bit Python 3.11 - 3.14 gerekir: python.org
cd /d "%~dp0"
rem En yeni Python'da onnxruntime paketi henuz olmayabilir; desteklenenler once denenir.
set "PY="
for %%V in (3.13 3.12 3.11 3.14) do if not defined PY py -%%V -c "" >nul 2>&1 && set "PY=py -%%V"
if not defined PY set "PY=python"
%PY% -m venv --clear .venv || goto hata
.venv\Scripts\python -m pip install .[seri] || goto hata
if not exist kapici.toml copy ornek\kapici.toml kapici.toml
echo.
echo Kurulum tamam. kapici.toml dosyasina kamera adresini yazin, sonra baslat.bat
if not defined CI pause
exit /b 0
:hata
echo.
echo Kurulum basarisiz. 64 bit Python 3.11, 3.12 ya da 3.13 kurulu mu? python.org
if not defined CI pause
exit /b 1
