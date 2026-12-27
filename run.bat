@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Satranc Asistani

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython

if not exist ".venv\Scripts\python.exe" (
    echo Sanal ortam olusturuluyor...
    %PY% -m venv .venv
    if errorlevel 1 goto fail
)

if not exist ".venv\.kurulu" (
    echo Gerekli paketler kuruluyor. Ilk calistirmada birkac dakika surebilir...
    ".venv\Scripts\python.exe" -m pip install --no-cache-dir --upgrade pip
    ".venv\Scripts\python.exe" -m pip install --no-cache-dir -r requirements.txt
    if errorlevel 1 goto fail
    echo ok> ".venv\.kurulu"
)
set "QT_QPA_PLATFORM_PLUGIN_PATH=%~dp0.venv\Lib\site-packages\PyQt5\Qt5\plugins\platforms"
".venv\Scripts\python.exe" chess_overlay_bot.py
if errorlevel 1 pause
goto end

:nopython
echo Python bulunamadi. https://www.python.org/downloads/ adresinden Python 3.10 veya uzerini kurun.
echo Kurulumda "Add python.exe to PATH" kutusunu isaretlemeyi unutmayin.
pause
goto end

:fail
echo Kurulum basarisiz oldu. Yukaridaki hata mesajini kontrol edin.
pause

:end
endlocal
