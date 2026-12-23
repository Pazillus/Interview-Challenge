@echo off
rem Filling Line Scheduler: sets up the environment on first start and runs the tool.
rem Double-click opens a dialog for the input Excel file; dropping an Excel file onto this file works too.
setlocal
cd /d "%~dp0"
title Filling Line Scheduler

set "VENV_PY=.venv\Scripts\python.exe"
echo Filling Line Scheduler starting ...

if not exist "%VENV_PY%" call :create_venv || goto end
echo Checking the Python environment ...
"%VENV_PY%" -c "import openpyxl" 2>nul || call :install_packages || goto end

echo Loading the program (OR-Tools may take a few seconds) ...
"%VENV_PY%" src\main.py %*
goto end

:create_venv
set "PYTHON="
where py >nul 2>nul && set "PYTHON=py -3"
if not defined PYTHON (where python >nul 2>nul && set "PYTHON=python")
if not defined PYTHON (
    echo Python was not found.
    echo Please install Python 3.10 or newer: https://www.python.org/downloads/
    exit /b 1
)
echo First start: creating the virtual environment .venv ...
%PYTHON% -m venv .venv
if not exist "%VENV_PY%" (
    echo The virtual environment could not be created.
    exit /b 1
)
exit /b 0

:install_packages
echo Installing openpyxl ...
"%VENV_PY%" -m pip install --disable-pip-version-check openpyxl
if errorlevel 1 (
    echo openpyxl could not be installed. The tool cannot run without openpyxl.
    exit /b 1
)
echo Installing ortools for the CP-SAT solver ...
"%VENV_PY%" -m pip install --disable-pip-version-check ortools
if errorlevel 1 echo Note: ortools could not be installed. Greedy and Greedy AI Improved still run.
exit /b 0

:end
echo.
pause
