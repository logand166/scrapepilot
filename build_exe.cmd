@echo off
setlocal
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo ScrapePilot is not set up yet. Run setup.cmd first.
    exit /b 1
)

echo [1/3] Checking PyInstaller and Pillow...
"%PY%" -c "import PyInstaller, PIL" 2>nul
if errorlevel 1 (
    "%PY%" -m pip install "pyinstaller>=6,<7" pillow
    if errorlevel 1 exit /b 1
)

echo [2/3] Rendering application icon...
"%PY%" packaging\make_icon.py
if errorlevel 1 exit /b 1

echo [3/3] Building dist\ScrapePilot.exe...
"%PY%" -m PyInstaller --noconfirm --clean --distpath dist --workpath build\pyinstaller packaging\ScrapePilot.spec
if errorlevel 1 exit /b 1

echo.
echo Built dist\ScrapePilot.exe
endlocal
