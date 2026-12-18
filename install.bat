@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title Instagram DM Cleaner - Kurulum / Setup
echo.
echo  Instagram DM Cleaner - Kurulum / Setup
echo.

where node >nul 2>nul
if errorlevel 1 (
  echo  [HATA] Node.js bulunamadı. https://nodejs.org adresinden LTS sürümünü kurup yeniden deneyin.
  echo  [ERROR] Node.js not found. Install the LTS version from https://nodejs.org and try again.
  goto :fail
)

echo  [1/4] Python 3.12
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>nul && goto :packages
  echo  .venv klasörü Python 3.12 ile çalışmıyor. Klasörü silip yeniden deneyin.
  echo  The .venv folder does not work with Python 3.12. Delete it and try again.
  goto :fail
)
py -3.12 -m venv .venv >nul 2>nul && goto :packages
python -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>nul && python -m venv .venv && goto :packages
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv .venv && goto :packages
)
where uv >nul 2>nul && uv venv --seed --python 3.12 .venv && goto :packages
echo  [HATA] Python 3.12 bulunamadı. Kurmak için: winget install Python.Python.3.12
echo  [ERROR] Python 3.12 not found. To install it: winget install Python.Python.3.12
goto :fail

:packages
echo  [2/4] Python paketleri / packages
".venv\Scripts\python.exe" -m pip --version >nul 2>nul || ".venv\Scripts\python.exe" -m ensurepip >nul
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :network

echo  [3/4] Chromium
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto :network

echo  [4/4] Arayüz / Dashboard
pushd frontend
call npm ci --no-audit --no-fund --loglevel=error
if errorlevel 1 ( popd & goto :network )
call npm run build
if errorlevel 1 ( popd & goto :fail )
popd

echo.
echo  Kurulum tamamlandı. start.bat dosyasını çalıştırın.
echo  Setup complete. Run start.bat.
if not defined IDC_NO_PAUSE pause
exit /b 0

:network
echo.
echo  [HATA] İndirme başarısız oldu. İnternet bağlantınızı kontrol edip yeniden deneyin.
echo  [ERROR] A download failed. Check your internet connection and try again.
:fail
echo.
if not defined IDC_NO_PAUSE pause
exit /b 1
