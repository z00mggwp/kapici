@echo off
rem Windows oturumu acilinca Kapici kendiliginden baslasin. Kaldirmak icin: otomatik-baslat.bat kaldir
set "HEDEF=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\kapici-baslat.bat"
if /i "%~1"=="kaldir" (
  if exist "%HEDEF%" del "%HEDEF%"
  echo Otomatik baslatma kaldirildi.
) else (
  > "%HEDEF%" echo @start "Kapici" /min cmd /c ""%~dp0baslat.bat""
  echo Kapici her oturum acilisinda baslayacak.
)
if not defined CI pause
