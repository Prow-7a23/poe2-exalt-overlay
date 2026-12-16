@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ==================================================
echo   PoE2 Exalt Overlay - Kurulum ve Baslatma
echo ==================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Sanal ortam olusturuluyor (.venv)...
    where py >nul 2>&1
    if %errorlevel%==0 (
        py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 (
        echo [HATA] Python 3.11+ bulunamadi. Lutfen python.org uzerinden Python kurun.
        pause
        exit /b 1
    )
)

echo [2/3] Gerekli kutuphaneler yukleniyor (PySide6, httpx)...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\pip.exe" install -r requirements.txt
if errorlevel 1 (
    echo [HATA] Paket kurulumu basarisiz oldu.
    pause
    exit /b 1
)

echo [3/3] PoE2 Exalt Overlay baslatiliyor...
echo.
echo   Kullanim Notu:
echo   - Path of Exile 2'yi "Windowed Fullscreen" modunda acin.
echo   - Oyun icinde esya uzerinde Ctrl+D tusuna basin.
echo   - Sistem tepsisinden (Tray) Kontrol Paneline ulasabilirsiniz.
echo.

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m poe2_exalt_overlay
) else (
    ".venv\Scripts\python.exe" -m poe2_exalt_overlay
)
endlocal
