@echo off
chcp 65001 >nul
setlocal

rem Сборка EptalLauncher-Next.exe (portable Python в python\ или системный Python)
cd /d "%~dp0"

set "PY=python\python.exe"
if not exist "%PY%" (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Не найден python\python.exe и системный Python.
    pause
    exit /b 1
  )
  set "PY=python"
)

"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --icon "icon.ico" --name "EptalLauncher-Next" "local_server.pyw"
if errorlevel 1 (
  echo Ошибка сборки.
  pause
  exit /b 1
)

copy /y "dist\EptalLauncher-Next.exe" "EptalLauncher-Next.exe" >nul
echo Готово: EptalLauncher-Next.exe обновлён.
pause
