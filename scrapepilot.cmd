@echo off
setlocal
"%~dp0.venv\Scripts\scrapepilot.exe" %*
exit /b %ERRORLEVEL%
