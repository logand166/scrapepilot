@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    echo The Python launcher "py" was not found.
    echo Install Python 3.12 from https://www.python.org/downloads/ and run setup.cmd again.
    exit /b 1
)

py -3.12 --version >nul 2>nul
if errorlevel 1 (
    echo Python 3.12 was not found.
    echo Install Python 3.12 from https://www.python.org/downloads/ and run setup.cmd again.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating the virtual environment in .venv ...
    py -3.12 -m venv .venv
    if errorlevel 1 (
        echo Could not create the virtual environment.
        exit /b 1
    )
)

echo Installing ScrapePilot and its dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 (
    echo.
    echo Installation failed. Read the messages above for details.
    exit /b 1
)

echo.
echo ScrapePilot is ready.
echo   scrapepilot_gui.cmd              (opens the desktop app)
echo   scrapepilot.cmd --help           (command line tool)
echo   scrapepilot.cmd new https://books.toscrape.com/
echo.
echo ScrapePilot uses Microsoft Edge when it is installed.
echo If Edge is missing, run: .venv\Scripts\python.exe -m playwright install chromium
endlocal
