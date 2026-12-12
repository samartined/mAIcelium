@echo off
REM Cross-platform Python launcher shim (Windows, for running the scripts by
REM hand from cmd; hooks use bin/py.sh through Git Bash).
REM Runs the first interpreter that actually starts: python3, python, then the
REM `py` launcher with -3. Existing is not enough: Windows "App execution
REM aliases" put python3.exe and python.exe stubs on PATH that only point to the
REM Microsoft Store and exit non-zero (#85).
REM `exit /b` without a number keeps the interpreter's exit code; %ERRORLEVEL%
REM inside a ( ) block would be expanded before the interpreter runs.
python3 -c "" >nul 2>&1
if not errorlevel 1 (
  python3 %*
  exit /b
)
python -c "" >nul 2>&1
if not errorlevel 1 (
  python %*
  exit /b
)
py -3 -c "" >nul 2>&1
if not errorlevel 1 (
  py -3 %*
  exit /b
)
echo py.cmd: no working python interpreter in PATH (tried python3, python, py -3) 1>&2
exit /b 127
