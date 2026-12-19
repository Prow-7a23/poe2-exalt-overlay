@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ==================================================
echo   PoE2 Exalt Overlay - Windows Kurulum Derleyici
echo ==================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [1/5] Sanal ortam olusturuluyor (.venv)...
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

echo [2/5] Bagimliliklar ve PyInstaller kuruluyor...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\pip.exe" install -r requirements.txt "pyinstaller>=6.10"
if errorlevel 1 (
    echo [HATA] PyInstaller kurulumu basarisiz oldu.
    pause
    exit /b 1
)

echo [3/5] Windows ikon ve surum bilgisi olusturuluyor...
".venv\Scripts\python.exe" scripts\build_windows_resources.py
if errorlevel 1 (
    echo [HATA] Kaynak uretimi basarisiz oldu.
    pause
    exit /b 1
)

echo [4/5] Temiz onedir paket derleniyor (UPX kapali)...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean packaging\PoE2-Exalt-Overlay.spec
if errorlevel 1 (
    echo [HATA] Derleme islemi basarisiz oldu.
    pause
    exit /b 1
)

echo [5/5] Inno Setup kurulum paketi olusturuluyor (varsa)...
where iscc >nul 2>&1
if %errorlevel%==0 (
    iscc packaging\installer.iss
) else if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" (
    "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" packaging\installer.iss
) else (
    echo [BILGI] Inno Setup 6 bulunamadi. Tasinabilir surum hazir:
    echo         %cd%\dist\PoE2-Exalt-Overlay\PoE2-Exalt-Overlay.exe
    pause
    exit /b 0
)

echo.
echo [TAMAMLANDI] Kurulum dosyasi hazir:
echo              %cd%\dist\PoE2-Exalt-Overlay-Setup.exe
echo.
pause
endlocal
