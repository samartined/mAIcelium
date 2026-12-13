"""Layer kit: the engine and skeleton that `mai kit` copies into a new skills repo.

Why this file exists: the kit is copied into repos owned by other people. It must hold
nothing that belongs to whoever wrote it, and a freshly generated repo must pass its own
test suites before anyone relies on it.
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from _lib.layer_kit import generator, leaks
from _marks import requires_symlink

KIT = os.path.dirname(generator.__file__)
# Shapes that tie a file to one machine or person, whoever runs the tests. The reserved
# example domains (RFC 2606) are fine for test fixtures.
MACHINE_SPECIFIC = re.compile(r"/home/[^/\s]+|/Users/[^/\s]+|[A-Za-z]:\\Users\\|[\w.+-]+@(?!example\.)[\w-]+\.[\w.]+")


def copied_files():
    """What the kit copies into other people's repos: the engine and the skeleton."""
    for part in ("engine", "skeleton"):
        for folder, subfolders, names in os.walk(os.path.join(KIT, part)):
            subfolders[:] = [name for name in subfolders if name != "__pycache__"]
            for name in names:
                if not name.endswith(".pyc"):
                    yield os.path.join(folder, name)


def test_the_kit_holds_no_home_path_or_email():
    found = []
    for path in copied_files():
        with open(path, encoding="utf-8") as handle:
            for number, line in enumerate(handle, 1):
                if MACHINE_SPECIFIC.search(line):
                    found.append("%s:%d: %s" % (os.path.relpath(path, KIT), number, line.strip()))
    assert found == []


def test_the_kit_carries_no_trace_of_whoever_runs_the_tests():
    """The words come from this machine (git identity, home, remote owner), never from a list."""
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    words = leaks.denylist([repo], keep=["mAIcelium", "maicelium", os.path.basename(repo)])
    findings = []
    for part in ("engine", "skeleton"):
        findings += leaks.scan(os.path.join(KIT, part), words)
    assert leaks.describe(findings) == ""


def test_a_new_repo_has_the_layer_layout_and_its_owner_identity(tmp_path):
    destination = tmp_path / "acme-skills"
    generator.create(str(destination), name="acme-skills", owner="Ada Lovelace")
    for folder in ("skills/_common", "skills/_domains", "rules/_domains"):
        assert (destination / folder).is_dir()
    manifest = json.loads((destination / "claude/.claude-plugin/plugin.json").read_text())
    assert (manifest["name"], manifest["author"]["name"]) == ("acme-skills", "Ada Lovelace")
    registry = json.loads((destination / "claude/hooks/registry.json").read_text())
    assert list(registry) == ["session-start"]
    assert (destination / ".git").is_dir()


def test_a_new_repo_has_no_commit(tmp_path):
    destination = tmp_path / "acme-skills"
    generator.create(str(destination), name="acme-skills", owner="Ada")
    completed = subprocess.run(["git", "-C", str(destination), "rev-parse", "--verify", "-q", "HEAD"],
                               capture_output=True)
    assert completed.returncode != 0


def test_an_existing_destination_is_never_overwritten(tmp_path):
    destination = tmp_path / "taken"
    destination.mkdir()
    (destination / "mine.txt").write_text("keep")
    with pytest.raises(generator.LayerError):
        generator.create(str(destination), name="acme-skills", owner="Ada")
    assert sorted(os.listdir(destination)) == ["mine.txt"]


def test_a_plugin_name_must_be_a_folder_safe_slug(tmp_path):
    with pytest.raises(generator.LayerError):
        generator.create(str(tmp_path / "x"), name="Acme Skills!", owner="Ada")


# The engine links skills with symlinks, which Windows allows only with Developer Mode on.
@requires_symlink
@pytest.mark.parametrize("suite", [
    "test_global_links.py", "test_dispatcher.py", "test_session_start.py",
    "test_maintenance.py", "test_doctor.py", "test_repo_invariants.py", "test_identity.py",
    "test_filelock.py",
])
def test_a_new_repo_passes_its_own_engine_suites(tmp_path, suite):
    destination = tmp_path / "acme-skills"
    generator.create(str(destination), name="acme-skills", owner="Ada")
    completed = subprocess.run(
        [sys.executable, str(destination / "claude" / "tests" / suite)],
        capture_output=True, text=True, timeout=300,
        env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                 GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid"),
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr



GIT_IDENTITY = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                    GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")


def test_the_hook_launcher_keeps_lf_endings_in_a_clone_that_converts_them(tmp_path):
    """Git for Windows converts text files to CRLF on checkout by default (#89); sh
    cannot run a script with CRLF line endings."""
    destination = tmp_path / "acme-skills"
    generator.create(str(destination), name="acme-skills", owner="Ada")
    env = dict(os.environ, **GIT_IDENTITY)
    for args in (["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-q", "-m", "init"]):
        subprocess.run(["git", "-C", str(destination), *args], check=True, env=env, capture_output=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=true", str(destination), str(clone)],
                   check=True, env=env, capture_output=True)
    assert b"\r" not in (clone / "claude" / "hooks" / "py.sh").read_bytes()


def test_the_generated_hook_command_skips_a_python3_that_does_not_start(tmp_path):
    """The command a new repo's hooks.json gives Claude Code, run the way Claude Code runs
    it (bash, Git Bash on Windows), with the Windows Store stub first on PATH (#89)."""
    from test_py_launcher import STORE_STUB, WORKING, _stub_dir
    from test_hooks import _hook_bash

    destination = tmp_path / "acme-skills"
    generator.create(str(destination), name="acme-skills", owner="Ada")
    wiring = json.loads((destination / "claude" / "hooks" / "hooks.json").read_text())
    command = wiring["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    stubs = _stub_dir(tmp_path, python3=STORE_STUB, python=WORKING)
    home = tmp_path / "home"
    home.mkdir()
    # The stubs come first; sh's own folder follows so the command can start sh.
    sh_dir = os.path.dirname(shutil.which("sh", path=os.path.dirname(_hook_bash()) + os.pathsep + os.environ["PATH"]))
    env = dict(os.environ, PATH=str(stubs) + os.pathsep + sh_dir, HOME=str(home), USERPROFILE=str(home),
               CLAUDE_PLUGIN_ROOT=str(destination / "claude"),
               SKILLS_REPO_NESTED="1")
    completed = subprocess.run([_hook_bash(), "-c", command], input='{"hook_event_name": "SessionStart"}',
                               capture_output=True, text=True, timeout=60, env=env, cwd=str(tmp_path))
    assert completed.returncode == 0, completed.stderr
    assert "Microsoft Store" not in completed.stderr


def test_engine_text_mode_subprocess_calls_name_their_encoding():
    """Windows decodes text-mode output with the locale's code page (cp1252), which fails on
    UTF-8 such as the "❯" `claude plugin validate` prints; the reader thread dies and
    stdout stays None (#89, seen on a real Windows machine)."""
    found = []
    for folder, subfolders, names in os.walk(os.path.join(KIT, "engine")):
        subfolders[:] = [name for name in subfolders if name != "__pycache__"]
        for name in names:
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            for call in re.finditer(r"subprocess\.(?:run|Popen|check_output)\((?:[^()]|\([^()]*\))*\)", text):
                if "text=True" in call.group(0) and "encoding=" not in call.group(0):
                    line = text.count("\n", 0, call.start()) + 1
                    found.append("%s:%d" % (os.path.relpath(path, KIT), line))
    assert found == []
