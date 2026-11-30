@echo off
setlocal
cd /d "%~dp0"
rem python.org installs "py" and "python"; "python3" is often only the Microsoft Store alias.
set "PYTHON="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set "PYTHON=py -3"
if not defined PYTHON python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set "PYTHON=python"
if not defined PYTHON python3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set "PYTHON=python3"
if not defined PYTHON (
  echo Python 3.11 or newer is required. Install it from python.org, then reopen this launcher.
  pause
  exit /b 1
)
%PYTHON% -B tools\start.py %*
if errorlevel 1 pause
