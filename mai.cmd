@echo off
rem mai.cmd -- Windows shim for the mai CLI.
rem Delegates entirely to maicelium_cli.py -- NO verb-dispatch logic here.
rem Single-source invariant: all routing logic lives in maicelium_cli.py only.
rem The interpreter is chosen by bin\py.cmd: the first of python3, python and
rem py -3 that actually starts (#110).
"%~dp0bin\py.cmd" "%~dp0maicelium_cli.py" %*
