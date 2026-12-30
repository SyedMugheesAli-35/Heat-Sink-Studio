@echo off
rem Starts the graphical interface of the heat-sink solver. Double-click this file.
title Heat Sink Studio
pushd "%~dp0"
if not exist gui.py goto unzip

rem Look for a Python 3.10 or later that has the packages, then for one without them:
rem gui.py asks before it installs anything.
set "PYTHON="
set "CHECK=import sys; from importlib.util import find_spec; sys.exit(sys.version_info < (3, 10) or None in map(find_spec, ['numpy', 'scipy', 'matplotlib', 'yaml', 'openpyxl']))"
call :search
set "CHECK=import sys; sys.exit(sys.version_info < (3, 10))"
call :search
if not defined PYTHON goto nopython

%PYTHON% gui.py
if errorlevel 1 pause
goto end

:unzip
echo Unzip the whole package first. Then start this file in the unpacked folder.
pause
goto end

:nopython
echo Python 3.10 or later was not found on this computer.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH"
echo in the installer. Then start this file again.
echo If you use Anaconda, open the Anaconda Prompt, go to this folder and type: python gui.py
pause

:end
popd
goto :eof

:search
call :try py -3
call :try python
for %%D in ("%USERPROFILE%" "%LOCALAPPDATA%" "%ProgramData%") do for %%N in (anaconda3 miniconda3 miniforge3) do call :conda "%%~D\%%N"
goto :eof

:try
if defined PYTHON goto :eof
%* -c "%CHECK%" >nul 2>nul && set PYTHON=%*
goto :eof

:conda
if defined PYTHON goto :eof
if not exist "%~1\Scripts\activate.bat" goto :eof
call "%~1\Scripts\activate.bat" "%~1"
call :try python
goto :eof
