"""Relative paths given to `mai add`, `add-layer` and `add-mcp` (#72).

`mai` runs every verb with the workspace root as the process directory and
exports the caller's directory as MAICELIUM_CALLER_CWD. A relative path on the
command line must be read from the caller's directory, not from the root; run
directly (no `mai`, variable unset) the scripts keep reading it from the
process directory.
"""
import os
import subprocess
import sys

import pytest

from _marks import requires_symlink

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO_ROOT, "maicelium_cli.py")
BIN = os.path.join(REPO_ROOT, "bin")


def _workspace(tmp_path):
    ws = tmp_path / "ws"
    for sub in ("bin", "mesh", "projects"):
        (ws / sub).mkdir(parents=True)
    (ws / "bin" / "_bootstrap.py").write_text("# stub\n", encoding="utf-8")
    with open(os.path.join(REPO_ROOT, "mesh", "conventions.json"), encoding="utf-8") as src:
        (ws / "mesh" / "conventions.json").write_text(src.read(), encoding="utf-8")
    return ws


def _env(tmp_path, ws=None):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = os.environ.copy()
    env.pop("MAICELIUM_CALLER_CWD", None)
    env.pop("MAICELIUM_ROOT", None)
    if ws is not None:
        env["MAICELIUM_ROOT"] = str(ws)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _mai(tmp_path, ws, cwd, *args):
    return subprocess.run(
        [sys.executable, CLI, "--root", str(ws), *args],
        cwd=str(cwd), env=_env(tmp_path), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60,
    )


def _folder(base, name, kind):
    """A folder that is a valid project, layer or MCP source."""
    path = base / name
    if kind == "layer":
        (path / "skills" / "s").mkdir(parents=True)
        (path / "skills" / "s" / "SKILL.md").write_text("# s\n", encoding="utf-8")
    elif kind == "mcp":
        path.mkdir(parents=True)
        (path / "srv.json").write_text('{"name": "srv", "config": {}}\n', encoding="utf-8")
    else:
        path.mkdir(parents=True)
    return path


def _workspace_md(ws):
    return (ws / "WORKSPACE.md").read_text(encoding="utf-8")


def _assert_mounted(ws, kind, name, expected):
    real = os.path.realpath(str(expected))
    content = _workspace_md(ws)
    assert f"path: {real}" in content, content
    if kind == "project":
        assert os.path.realpath(str(ws / "projects" / name)) == real
    elif kind == "layer":
        assert os.path.realpath(str(ws / "mesh" / "layers" / name)) == real
    else:
        assert os.path.realpath(str(ws / "mesh" / "mcp")) == real


_VERBS = {
    "project": lambda rel, name: ["add", name, rel],
    "layer": lambda rel, name: ["add-layer", rel, name],
    "mcp": lambda rel, name: ["add-mcp", rel],
}


@requires_symlink
@pytest.mark.parametrize("kind", ["project", "layer", "mcp"])
def test_mai_reads_relative_path_from_callers_directory(tmp_path, kind):
    ws = _workspace(tmp_path)
    caller = tmp_path / "caller"
    target = _folder(caller, f"rel-{kind}", kind)

    result = _mai(tmp_path, ws, caller, *_VERBS[kind](f"rel-{kind}", f"rel{kind}"))

    assert result.returncode == 0, result.stdout + result.stderr
    _assert_mounted(ws, kind, f"rel{kind}", target)


@requires_symlink
@pytest.mark.parametrize("kind", ["project", "layer", "mcp"])
def test_mai_prefers_callers_folder_over_same_name_under_root(tmp_path, kind):
    """The issue's worst case: the root's folder used to be mounted silently."""
    ws = _workspace(tmp_path)
    caller = tmp_path / "caller"
    target = _folder(caller, "shared", kind)
    _folder(ws, "shared", kind)

    result = _mai(tmp_path, ws, caller, *_VERBS[kind]("shared", f"x{kind}"))

    assert result.returncode == 0, result.stdout + result.stderr
    _assert_mounted(ws, kind, f"x{kind}", target)


@requires_symlink
@pytest.mark.parametrize("order", ["name-first", "path-first"])
def test_mai_add_resolves_either_order_from_callers_directory(tmp_path, order):
    ws = _workspace(tmp_path)
    caller = tmp_path / "caller"
    target = _folder(caller, "rel-proj", "project")
    args = ["relp", "rel-proj"] if order == "name-first" else ["rel-proj", "relp"]

    result = _mai(tmp_path, ws, caller, "add", *args)

    assert result.returncode == 0, result.stdout + result.stderr
    _assert_mounted(ws, "project", "relp", target)


@requires_symlink
def test_mai_add_expands_home(tmp_path):
    ws = _workspace(tmp_path)
    caller = tmp_path / "caller"
    caller.mkdir()
    (tmp_path / "home").mkdir()
    target = _folder(tmp_path / "home", "tilde-proj", "project")

    result = _mai(tmp_path, ws, caller, "add", "tildep", os.path.join("~", "tilde-proj"))

    assert result.returncode == 0, result.stdout + result.stderr
    _assert_mounted(ws, "project", "tildep", target)


@requires_symlink
def test_direct_script_still_reads_relative_path_from_process_directory(tmp_path):
    """Without `mai` (variable unset) the process directory is the base, as before."""
    ws = _workspace(tmp_path)
    target = _folder(ws, "in-root", "project")
    elsewhere = tmp_path / "elsewhere"
    _folder(elsewhere, "in-root", "project")

    result = subprocess.run(
        [sys.executable, os.path.join(BIN, "add_project.py"), "inroot", "in-root"],
        cwd=str(ws), env=_env(tmp_path, ws), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    _assert_mounted(ws, "project", "inroot", target)


# ── unit: the shared helper ──────────────────────────────────────────────────


def test_caller_path_uses_caller_cwd_when_set(tmp_path, monkeypatch):
    from _lib.platform import caller_path

    monkeypatch.setenv("MAICELIUM_CALLER_CWD", str(tmp_path / "caller"))
    assert caller_path("sub") == os.path.join(str(tmp_path / "caller"), "sub")
    absolute = str(tmp_path / "abs")
    assert caller_path(absolute) == absolute


def test_caller_path_falls_back_to_process_directory(tmp_path, monkeypatch):
    from _lib.platform import caller_path

    monkeypatch.delenv("MAICELIUM_CALLER_CWD", raising=False)
    monkeypatch.chdir(tmp_path)
    assert caller_path("sub") == os.path.join(os.path.abspath(os.getcwd()), "sub")


def test_caller_path_expands_home(tmp_path, monkeypatch):
    from _lib.platform import caller_path

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("MAICELIUM_CALLER_CWD", str(tmp_path / "caller"))
    assert caller_path(os.path.join("~", "x")) == os.path.join(str(tmp_path / "home"), "x")
