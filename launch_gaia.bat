@echo off
cd /d "%~dp0"
python run_gaia.py
if errorlevel 1 (
    echo.
    echo GAIA failed to start. See error above.
    pause
)
