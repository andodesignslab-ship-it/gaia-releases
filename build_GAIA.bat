@echo off
REM ==========================================================================
REM  Build GAIA.exe - standalone Windows distribution
REM
REM  Run from the repository root:   build_GAIA.bat
REM  Output:  dist\GAIA\GAIA.exe   (zip the whole dist\GAIA\ folder to share)
REM ==========================================================================
setlocal
set VENV_PYTHON=.venv\Scripts\python.exe

if not exist "%VENV_PYTHON%" (
    echo Creating virtual environment in .venv ...
    python -m venv .venv || goto :fail
    "%VENV_PYTHON%" -m pip install -r requirements.txt pyinstaller || goto :fail
)

"%VENV_PYTHON%" -m PyInstaller --version >nul 2>&1 || "%VENV_PYTHON%" -m pip install pyinstaller || goto :fail

echo Building GAIA ...
"%VENV_PYTHON%" -m PyInstaller --noconfirm --clean GAIA.spec || goto :fail

echo.
echo BUILD COMPLETE:  dist\GAIA\GAIA.exe
pause
exit /b 0

:fail
echo.
echo BUILD FAILED - see the output above.
pause
exit /b 1
