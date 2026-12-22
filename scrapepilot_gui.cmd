@echo off
setlocal
"%~dp0.venv\Scripts\scrapepilot-gui.exe" %*
exit /b %ERRORLEVEL%
