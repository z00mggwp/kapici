@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\kapici.exe (echo Once kur.bat calistirin. & pause & exit /b 1)
:dongu
.venv\Scripts\kapici calistir
if %errorlevel%==0 exit /b 0
echo.
echo Kapici durdu (neden: kapici.log). 10 saniye sonra yeniden baslatilacak.
echo Kapatmak icin bu pencereyi kapatin.
timeout /t 10 /nobreak >nul
goto dongu
