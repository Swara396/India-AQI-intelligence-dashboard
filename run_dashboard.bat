@echo off
cd /d "%~dp0"
echo Starting India AQI Intelligence Dashboard...
python server.py
if errorlevel 1 (
  echo.
  echo Dashboard stopped. Check that Python 3.9+ is installed and available as 'python'.
  pause
)
