@echo off
rem Double-click to start datapipe. Your files go in %USERPROFILE%\datapipe\files ; results are written to %USERPROFILE%\datapipe\work
rem The first start installs datapipe into its own folder, %USERPROFILE%\datapipe\program (needs Python and the internet, about a minute).
rem That folder is set up again by itself when Python was updated and the old one no longer runs. Newest version:  Start-datapipe.cmd update
setlocal
set "ROOT=%USERPROFILE%\datapipe"
set "ENV=%ROOT%\program"
set "RUN=%ENV%\Scripts\python.exe"
set "PYTHONUTF8=1"
set "TRY=import sys, datapipe, duckdb, openpyxl"
if not exist "%ROOT%\files" mkdir "%ROOT%\files"
if /i "%~1"=="update" goto :setup
"%RUN%" -c "%TRY%" >nul 2>nul
if not errorlevel 1 goto :start
if exist "%ENV%\pyvenv.cfg" (
  echo Python has changed since the last start: setting datapipe up again. Your files and results are not touched.
  goto :setup
)
rem a copy that was installed by hand is used as it is
for %%P in ("python" "py -3") do (
  %%~P -c "%TRY%" >nul 2>nul && set "RUN=" && set "HAND=%%~P" && goto :byhand
)

:setup
set "PY="
for %%P in ("py -3" "python" "python3") do (
  if not defined PY %%~P -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=%%~P"
)
if not defined PY goto :nopython
set "SRC=https://github.com/Aleks108-heaven/datapipe-prototype/archive/refs/heads/main.zip"
if exist "%~dp0..\pyproject.toml" set "SRC=%~dp0.."
echo Setting up datapipe (once, about a minute)...
if exist "%ENV%" if not exist "%ENV%\pyvenv.cfg" goto :notours
%PY% -m venv --clear "%ENV%"
if errorlevel 1 goto :failed
set "RUN=%ENV%\Scripts\python.exe"
"%RUN%" -m pip install --disable-pip-version-check --quiet --only-binary duckdb "%SRC%"
if errorlevel 1 goto :failed
"%RUN%" -c "%TRY%"
if errorlevel 1 goto :failed
echo Done.
if /i "%~1"=="update" (
  pause
  exit /b 0
)

:start
"%RUN%" -m datapipe --workdir "%ROOT%\work" app --data-dir "%ROOT%\files" %*
goto :ended

:byhand
%HAND% -m datapipe --workdir "%ROOT%\work" app --data-dir "%ROOT%\files" %*

:ended
if errorlevel 1 pause
exit /b %errorlevel%

:nopython
echo Python 3.11 or newer was not found. Install Python 3.15 from https://www.python.org/downloads/ and start this file again.
echo Or use the program that needs no Python: datapipe-windows-setup.exe (see docs\INSTALL.md).
pause
exit /b 1

:notours
echo %ENV% exists and was not made by this launcher. Rename or move it, then start this file again.
pause
exit /b 1

:failed
echo.
echo datapipe could not be set up. The reason is in the lines above: usually no internet, or a Python so new that DuckDB has no build for it yet.
echo In that case install the Python version before it, or use datapipe-windows-setup.exe, which needs no Python (see docs\INSTALL.md).
pause
exit /b 1
