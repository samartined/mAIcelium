@echo off
REM Cross-platform Python launcher shim (Windows, for running the scripts by
REM hand from cmd; hooks use bin/py.sh through Git Bash).
REM Runs the first interpreter that actually starts: python3, python, then the
REM `py` launcher with -3. Existing is not enough: Windows "App execution
REM aliases" put python3.exe and python.exe stubs on PATH that only point to the
REM Microsoft Store and exit non-zero (#85).
REM The interpreter runs on a top-level line, so the %ERRORLEVEL% on the next
REM line is read after it exits; inside a ( ) block cmd would expand it first.
REM Each probe goes through `call`: when a candidate is a batch file (pyenv-win
REM shims), starting it without `call` never returns here, so nothing would run
REM (#110). The final line has no `call`, which would re-parse %* (carets).
setlocal
set "PYCMD="
call python3 -c "" >nul 2>&1 && set "PYCMD=python3"
if not defined PYCMD call python -c "" >nul 2>&1 && set "PYCMD=python"
if not defined PYCMD call py -3 -c "" >nul 2>&1 && set "PYCMD=py -3"
if not defined PYCMD (
  echo py.cmd: no working python interpreter in PATH, tried python3, python, py -3 1>&2
  exit /b 127
)
%PYCMD% %*
exit /b %ERRORLEVEL%
