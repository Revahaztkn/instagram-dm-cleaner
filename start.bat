@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title Instagram DM Cleaner
if not exist ".venv\Scripts\python.exe" goto :missing
if not exist "frontend\dist\index.html" goto :missing
cd backend
"..\.venv\Scripts\python.exe" -m app.main --open
if errorlevel 1 (
  echo.
  echo  Uygulama beklenmedik şekilde kapandı. Yukarıdaki iletiye bakın; gerekirse install.bat'ı yeniden çalıştırın.
  echo  The app closed unexpectedly. See the message above; run install.bat again if needed.
  if not defined IDC_NO_PAUSE pause
  exit /b 1
)
exit /b 0

:missing
echo.
echo  Kurulum eksik. Önce install.bat dosyasını çalıştırın.
echo  Setup is incomplete. Run install.bat first.
if not defined IDC_NO_PAUSE pause
exit /b 1
