@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ==================================================
echo   PoE2 Exalt Overlay - Windows EXE Derleyici
echo ==================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Sanal ortam olusturuluyor (.venv)...
    where py >nul 2>&1
    if %errorlevel%==0 (
        py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 (
        echo [HATA] Python 3.11+ bulunamadi.
        pause
        exit /b 1
    )
)

echo [2/4] Bagimliliklar ve PyInstaller kuruluyor...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\pip.exe" install -r requirements.txt "pyinstaller>=6.10"
if errorlevel 1 (
    echo [HATA] PyInstaller kurulumu basarisiz oldu.
    pause
    exit /b 1
)

echo [3/4] PoE2-Exalt-Overlay.exe olusturuluyor...
".venv\Scripts\pyinstaller.exe" ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name "PoE2-Exalt-Overlay" ^
    --add-data "poe2_exalt_overlay/data;poe2_exalt_overlay/data" ^
    --collect-submodules poe2_exalt_overlay ^
    launch.py

if errorlevel 1 (
    echo [HATA] EXE derleme islemi basarisiz oldu.
    pause
    exit /b 1
)

echo.
echo [4/4] Tamamlandi! Dosya hazir:
echo       %cd%\dist\PoE2-Exalt-Overlay.exe
echo.
pause
endlocal
