@echo off
chcp 65001 >nul
title MARTIS - Kurulum Kontrolu
cd /d "%~dp0"

REM --- Python bul ---
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [HATA] Python bulunamadi. https://www.python.org adresinden kur
    echo        ve kurulumda "Add Python to PATH" kutusunu isaretle.
    pause
    exit /b 1
)

REM --- Ilk calistirmada sanal ortam ve paketler ---
if not exist ".venv\Scripts\python.exe" (
    echo [*] Ilk kurulum yapiliyor, birkac dakika surebilir...
    %PY% -m venv .venv
    if errorlevel 1 ( echo [HATA] Sanal ortam olusturulamadi. & pause & exit /b 1 )
    ".venv\Scripts\python.exe" -m pip install -q --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 ( echo [HATA] Paketler yuklenemedi. & rmdir /s /q .venv & pause & exit /b 1 )
)

REM --- Her seyi kontrol et, API anahtarini gerekirse burada iste ---
".venv\Scripts\python.exe" kurulum.py
if errorlevel 1 (
    echo.
    echo Sorunu giderip baslat.bat'i tekrar calistir.
    pause
    exit /b 1
)

REM --- Basariliysa asistan penceresini ac (terminal kapanir) ---
set "ASISTAN_KONTROL_EDILDI=1"
start "" ".venv\Scripts\pythonw.exe" asistan.py
exit /b 0
