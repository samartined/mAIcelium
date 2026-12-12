#!/bin/sh
# Cross-platform Python launcher shim.
# Runs the first interpreter that actually starts, so .claude/settings.json
# does not have to embed conditional logic. It is the hook launcher on every
# platform: Claude Code runs command hooks through Git Bash on Windows.
#
# Existing is not enough: Windows "App execution aliases" put python3.exe and
# python.exe stubs on PATH that only point to the Microsoft Store and exit
# non-zero, while a python.org install provides python.exe and py.exe but no
# python3.exe (#85). Each candidate is probed with `-c ''` before exec.
works() {
  command -v "$1" >/dev/null 2>&1 && "$@" -c '' >/dev/null 2>&1
}
if works python3; then
  exec python3 "$@"
elif works python; then
  exec python "$@"
elif works py -3; then
  exec py -3 "$@"
fi
echo "py.sh: no working python interpreter in PATH (tried python3, python, py -3)" >&2
exit 127
