"""Tests for the Python launcher shims bin/py.sh and bin/py.cmd (#85).

Windows ships "App execution aliases": python3.exe / python.exe stubs on PATH
that only point to the Microsoft Store and exit non-zero. A launcher that picks
the first interpreter that *exists* runs the stub, every hook fails and, since
the guards fail closed, every Bash/Write/Edit call is blocked. The launchers
must run the first interpreter that actually starts.

Each test gives the launcher a PATH holding only a directory of stubs, so the
result does not depend on which interpreters the machine has.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

from test_hooks import REPO_ROOT, _hook_bash

PY_SH = os.path.join(REPO_ROOT, "bin", "py.sh")
# The layer kit ships its own copy, so a layer's plugin stays self-contained (#89).
ENGINE_PY_SH = os.path.join(REPO_ROOT, "bin", "_lib", "layer_kit", "engine", "hooks", "py.sh")
PY_CMD = os.path.join(REPO_ROOT, "bin", "py.cmd")

REAL_PYTHON = sys.executable.replace("\\", "/")

STORE_STUB = """#!/bin/sh
echo "Python was not found; run without arguments to install from the Microsoft Store" >&2
exit 1
"""

WORKING = """#!/bin/sh
exec '%s' "$@"
""" % REAL_PYTHON

# The py launcher takes -3 first; refuse anything else so the test proves
# py.sh passed it.
PY_LAUNCHER = """#!/bin/sh
[ "$1" = "-3" ] || { echo "py stub: expected -3, got $1" >&2; exit 2; }
shift
exec '%s' "$@"
""" % REAL_PYTHON


def _stub_dir(tmp_path, **stubs):
    d = tmp_path / "stubs"
    d.mkdir()
    for name, body in stubs.items():
        p = d / name
        p.write_text(body, encoding="utf-8", newline="\n")
        p.chmod(0o755)
    return d


def _ok_script(tmp_path):
    # A script, not `-c "print('ok')"`: Git Bash parses its Windows command line
    # with sh-like quoting and would drop the single quotes.
    script = tmp_path / "ok.py"
    script.write_text("print('ok')\n", encoding="utf-8")
    return str(script).replace("\\", "/")


@pytest.fixture(params=[PY_SH, ENGINE_PY_SH], ids=["workspace", "layer-kit"])
def launcher(request):
    return request.param


def _run_py_sh(launcher, stub_dir, *args):
    env = os.environ.copy()
    env["PATH"] = str(stub_dir)
    return subprocess.run(
        [_hook_bash(), launcher, *args],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=str(stub_dir),
    )


def test_py_sh_skips_a_python3_that_does_not_start(tmp_path, launcher):
    stubs = _stub_dir(tmp_path, python3=STORE_STUB, python=WORKING)
    result = _run_py_sh(launcher, stubs, _ok_script(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_py_sh_falls_back_to_the_py_launcher(tmp_path, launcher):
    stubs = _stub_dir(tmp_path, python3=STORE_STUB, python=STORE_STUB, py=PY_LAUNCHER)
    result = _run_py_sh(launcher, stubs, _ok_script(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_py_sh_fails_127_when_no_interpreter_starts(tmp_path, launcher):
    stubs = _stub_dir(tmp_path, python3=STORE_STUB, python=STORE_STUB, py=STORE_STUB)
    result = _run_py_sh(launcher, stubs, "-c", "print('ok')")
    assert result.returncode == 127
    assert "py.sh:" in result.stderr
    assert result.stdout == ""


def test_py_sh_fails_127_when_path_has_no_python(tmp_path, launcher):
    stubs = _stub_dir(tmp_path)
    result = _run_py_sh(launcher, stubs, "-c", "print('ok')")
    assert result.returncode == 127
    assert "py.sh:" in result.stderr


def test_py_sh_passes_arguments_and_exit_code_through(tmp_path, launcher):
    stubs = _stub_dir(tmp_path, python3=WORKING)
    script = tmp_path / "argv.py"
    script.write_text(
        "import json, sys\nprint(json.dumps(sys.argv[1:]))\nsys.exit(3)\n",
        encoding="utf-8",
    )
    result = _run_py_sh(launcher, stubs, str(script).replace("\\", "/"), "a b", "c")
    assert result.returncode == 3, result.stderr
    assert json.loads(result.stdout) == ["a b", "c"]


def test_the_layer_kit_ships_the_workspace_launcher_unchanged():
    with open(PY_SH, "rb") as workspace, open(ENGINE_PY_SH, "rb") as kit:
        assert kit.read() == workspace.read()


if sys.platform == "win32":
    # Defined only on Windows: bin/py.cmd cannot run elsewhere, and CI fails on
    # any skipped test, so it is not collected rather than skipped.

    def _cmd_stub_dir(tmp_path):
        """python3.exe that exits non-zero on `-c ""`, and a working python.exe."""
        stubs = tmp_path / "stubs"
        stubs.mkdir()
        where = os.path.join(os.environ["SystemRoot"], "System32", "where.exe")
        shutil.copy(where, stubs / "python3.exe")
        venv = tmp_path / "venv"
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(venv)],
            check=True,
            timeout=120,
        )
        return os.pathsep.join([str(stubs), str(venv / "Scripts")])

    def test_py_cmd_skips_a_python3_that_does_not_start(tmp_path):
        script = tmp_path / "exit3.py"
        script.write_text("print('ok')\nraise SystemExit(3)\n", encoding="utf-8")
        env = os.environ.copy()
        env["PATH"] = _cmd_stub_dir(tmp_path)
        result = subprocess.run(
            ["cmd", "/c", PY_CMD, str(script)],
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
            cwd=str(tmp_path),
        )
        assert result.stdout.strip() == "ok", result.stderr
        assert result.returncode == 3

    MAI_CMD = os.path.join(REPO_ROOT, "mai.cmd")
    CLI_PY = os.path.join(REPO_ROOT, "maicelium_cli.py")
    SYSTEM32 = os.path.join(os.environ["SystemRoot"], "System32")

    def _store_stub_python_path(tmp_path):
        """python.exe that exits non-zero on `-c ""`, and a working python3 (#110).

        python3 is a batch file around the interpreter running the tests, so the
        fixture does not depend on the Python version.
        """
        stubs = tmp_path / "stubs"
        stubs.mkdir()
        shutil.copy(os.path.join(SYSTEM32, "where.exe"), stubs / "python.exe")
        (stubs / "python3.bat").write_text(
            '@echo off\r\n"%s" %%*\r\n' % sys.executable, encoding="ascii"
        )
        return os.pathsep.join([str(stubs), SYSTEM32])

    def _batch_python_path(tmp_path):
        """python is a batch file that wraps a real interpreter (pyenv-win style)."""
        shims = tmp_path / "shims"
        shims.mkdir()
        (shims / "python.bat").write_text(
            '@echo off\r\n"%s" %%*\r\n' % sys.executable, encoding="ascii"
        )
        return os.pathsep.join([str(shims), SYSTEM32])

    def _run_cmd(path, *args):
        env = os.environ.copy()
        env["PATH"] = path
        return subprocess.run(
            ["cmd", "/c", *args],
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )

    def _cli_version():
        return subprocess.run(
            [sys.executable, CLI_PY, "--version"],
            capture_output=True, text=True, timeout=60, check=True,
        ).stdout.strip()

    def test_mai_cmd_skips_a_python_that_does_not_start(tmp_path):
        result = _run_cmd(_store_stub_python_path(tmp_path), MAI_CMD, "--version")
        assert result.stdout.strip() == _cli_version(), result.stderr
        assert result.returncode == 0

    def test_mai_cmd_passes_arguments_and_exit_code_through(tmp_path):
        result = _run_cmd(_store_stub_python_path(tmp_path), MAI_CMD, "no such verb")
        assert "unknown command 'no such verb'" in result.stdout + result.stderr
        assert result.returncode == 2

    def test_mai_cmd_runs_a_batch_file_python(tmp_path):
        result = _run_cmd(_batch_python_path(tmp_path), MAI_CMD, "--version")
        assert result.stdout.strip() == _cli_version(), result.stderr
        assert result.returncode == 0

    def test_py_cmd_runs_a_batch_file_python(tmp_path):
        script = tmp_path / "exit3.py"
        script.write_text("print('ok')\nraise SystemExit(3)\n", encoding="utf-8")
        result = _run_cmd(_batch_python_path(tmp_path), PY_CMD, str(script))
        assert result.stdout.strip() == "ok", result.stderr
        assert result.returncode == 3
