"""Tests for bin/init.py — Python port of bin/init.sh.

Each test builds a minimal workspace under tmp_path and exercises a single
behavior of the initializer: directory tree, .gitkeep files, idempotence,
settings-preservation, workspace file generation.

Coverage note (TR-5 honesty):
init's symlink-dependent happy path is unprovable on Windows-without-Dev-Mode
(init aborts early, returning exit 2 without privilege). Coverage on that
platform consists of:
  (a) the abort branch — see tests/test_init_privilege.py;
  (b) the symlink-free sub-path — see test_init_directory_tree_without_symlink_privilege
      below (calls helpers directly, avoids init.main so no privilege check fires).
"""
import json
import os
import sys

import pytest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BIN_DIR = os.path.join(_REPO_ROOT, "bin")
if _BIN_DIR not in sys.path:
    sys.path.insert(0, _BIN_DIR)

import init  # noqa: E402

from _marks import requires_symlink


# ── Autouse fixture: isolate HOME/XDG so init never writes to the real HOME ──


@pytest.fixture(autouse=True)
def _isolate_home(tmp_path, monkeypatch):
    """Redirect HOME and XDG_CONFIG_HOME into a throwaway dir for every test.

    This prevents _create_smug_symlink from writing to the developer's real
    ~/.config/smug/ directory (TR-3 isolation). MAICELIUM_CONFIG_HOME is the
    authoritative override used by init._smug_config_home().
    """
    fake = tmp_path / "_home"
    fake.mkdir()
    monkeypatch.setenv("HOME", str(fake))           # POSIX expanduser
    monkeypatch.setenv("USERPROFILE", str(fake))    # Windows expanduser
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake / ".config"))
    monkeypatch.setenv("MAICELIUM_CONFIG_HOME", str(fake / ".config"))


# ── Test 1: directory tree ──────────────────────────────────────────────────


@requires_symlink
def test_init_creates_directory_tree(tmp_path):
    """After init, every expected directory must exist under root."""
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    expected = [
        "mesh/skills/_common/code-review",
        "mesh/skills/_common/debug",
        "mesh/skills/_common/documentation",
        "mesh/skills/_common/git-workflow",
        "mesh/skills/_common/planning",
        "mesh/skills/_common/refactoring",
        "mesh/skills/_common/security-review",
        "mesh/skills/_common/testing",
        "mesh/skills/_common/workspace-guide",
        "mesh/skills/_clients",
        "mesh/skills/_domains/frontend-react",
        "mesh/skills/_domains/backend-python",
        "mesh/skills/_domains/devops",
        "mesh/skills/_domains/obsidian",
        "mesh/skills/_domains/cursor",
        "mesh/layers",
        "mesh/rules",
        "mesh/prompts",
        "mesh/commands",
        ".cursor/rules",
        ".cursor/skills-cursor",
        ".claude/commands",
        ".claude/skills",
        ".agents",
        ".agents/rules",
        ".agents/skills",
        ".agents/workflows",
        "projects",
        "repos",
        "bin",
    ]
    for rel in expected:
        full = tmp_path / rel
        assert full.is_dir(), f"missing directory: {rel}"


# ── Test 2: .gitkeep files ──────────────────────────────────────────────────


@requires_symlink
def test_init_creates_gitkeep_files(tmp_path):
    """projects/, mesh/skills/_clients/, and mesh/layers/ get .gitkeep files."""
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    assert (tmp_path / "projects" / ".gitkeep").is_file()
    assert (tmp_path / "mesh" / "skills" / "_clients" / ".gitkeep").is_file()
    assert (tmp_path / "mesh" / "layers" / ".gitkeep").is_file()


# ── Test 3: idempotence ─────────────────────────────────────────────────────


@requires_symlink
def test_init_idempotent(tmp_path):
    """Calling init twice in a row must succeed and not change state on the second run."""
    rc1 = init.main(root=str(tmp_path))
    assert rc1 == 0

    rc2 = init.main(root=str(tmp_path))
    assert rc2 == 0

    # Spot-check key artifacts still exist after the second run.
    assert (tmp_path / "WORKSPACE.md").is_file()
    assert (tmp_path / "mAIcelium.code-workspace").is_file()
    assert (tmp_path / ".claude" / "settings.json").is_file()
    assert (tmp_path / "projects" / ".gitkeep").is_file()


# ── Test 4: preserve manual edits to .claude/settings.json ──────────────────


@requires_symlink
def test_init_preserves_existing_settings(tmp_path):
    """Pre-created .claude/settings.json must not be overwritten by init."""
    # Pre-create settings.json with custom content
    settings_dir = tmp_path / ".claude"
    settings_dir.mkdir(parents=True)
    settings_file = settings_dir / "settings.json"
    custom = {"permissions": {"allow": ["Custom(thing:*)"]}, "model": "opus"}
    settings_file.write_text(json.dumps(custom))

    rc = init.main(root=str(tmp_path))
    assert rc == 0

    on_disk = json.loads(settings_file.read_text())
    assert on_disk == custom, "init must not overwrite an existing settings.json"


# ── Test 5: workspace file is generated ─────────────────────────────────────


@requires_symlink
def test_init_creates_workspace_file(tmp_path):
    """mAIcelium.code-workspace must exist after init and contain a folders list."""
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    ws_file = tmp_path / "mAIcelium.code-workspace"
    assert ws_file.is_file()

    data = json.loads(ws_file.read_text())
    assert "folders" in data
    # At minimum, the root folder entry must be present.
    assert any(
        f.get("name") == "mAIcelium" and f.get("path") == "."
        for f in data["folders"]
    )


# ── Test 6: WORKSPACE.md preserved when present ─────────────────────────────


@requires_symlink
def test_init_preserves_existing_workspace_md(tmp_path):
    """Pre-existing WORKSPACE.md must not be overwritten."""
    wf = tmp_path / "WORKSPACE.md"
    custom_content = "# My custom workspace\n\nprojects:\n  - name: foo\n    path: /bar\n"
    wf.write_text(custom_content)

    rc = init.main(root=str(tmp_path))
    assert rc == 0
    assert wf.read_text() == custom_content


# ── Test 7: claude project context is generated ─────────────────────────────


@requires_symlink
def test_init_creates_claude_context(tmp_path):
    """init must produce .claude/projects-context.md."""
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    ctx = tmp_path / ".claude" / "projects-context.md"
    assert ctx.is_file()
    content = ctx.read_text()
    assert "AUTO-GENERATED" in content
    assert "# mAIcelium Agent Context" in content


# ── Test 8: settings.json contains Python hooks ─────────────────────────────


@requires_symlink
def test_init_writes_python_hooks_in_settings(tmp_path):
    """After init, .claude/settings.json must include all three Python hook commands."""
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    settings_file = tmp_path / ".claude" / "settings.json"
    content = settings_file.read_text()
    # Hooks are referenced through ${CLAUDE_PROJECT_DIR} so they work from any
    # working directory (#43), falling back to the cwd when a runner does not
    # set the variable (Cursor runs imported Claude Code hooks from the
    # project root).
    pd = '"${CLAUDE_PROJECT_DIR:-.}"'
    hooks = json.loads(content)["hooks"]
    commands = " ".join(
        h["command"] for entries in hooks.values() for e in entries for h in e["hooks"]
    )
    assert f"{pd}/bin/py.sh {pd}/bin/sync_symlinks.py" in commands
    assert f"{pd}/bin/py.sh {pd}/bin/hooks/guard_bash.py" in commands
    assert f"{pd}/bin/py.sh {pd}/bin/hooks/guard_write.py" in commands

    # The write guard must see every file-writing tool, NotebookEdit included
    # (it sends notebook_path instead of file_path).
    data = json.loads(content)
    matchers = [h["matcher"] for h in data["hooks"]["PreToolUse"]]
    write_matcher = next(m for m in matchers if "Write" in m)
    assert set(write_matcher.split("|")) == {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def test_init_guard_hooks_block_when_they_fail():
    """A guard that cannot start or times out must block, not let the call through.

    Without onFailure, Claude Code treats a PreToolUse hook that fails to
    start, exits non-zero or hits its timeout as non-blocking. A timed-out
    guard_bash was observed letting a command through.
    """
    data = json.loads(init._SETTINGS_JSON)
    guard_hooks = [h for entry in data["hooks"]["PreToolUse"] for h in entry["hooks"]]
    assert {h["command"].rsplit("/", 1)[-1] for h in guard_hooks} == {
        "guard_bash.py",
        "guard_write.py",
    }
    for hook in guard_hooks:
        assert hook.get("onFailure") == "block", hook["command"]

    # The context sync is not a guard: a failed sync must not stop the session.
    for entry in data["hooks"]["SessionStart"]:
        for hook in entry["hooks"]:
            assert "onFailure" not in hook


def test_repo_settings_match_init_template():
    """The checked-in .claude/settings.json and init's template must not drift."""
    repo_settings = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "settings.json"
    )
    with open(repo_settings, encoding="utf-8") as f:
        assert json.load(f) == json.loads(init._SETTINGS_JSON)


# ── Test 9: settings.json contains Python permissions ───────────────────────


@requires_symlink
def test_init_includes_python_permissions(tmp_path):
    """After init, .claude/settings.json must include Python-specific permissions."""
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    settings_file = tmp_path / ".claude" / "settings.json"
    data = json.loads(settings_file.read_text())
    allowed = data["permissions"]["allow"]
    assert "Bash(python3:bin/*)" in allowed
    assert "Bash(bin/py.sh:*)" in allowed
    # ln and rm must not be prompt-free: they are the building blocks of every
    # symlink-based way around the write guard (#43).
    assert "Bash(ln:*)" not in allowed
    assert "Bash(rm:*)" not in allowed


# ── Test 10: init runs sync at the end ──────────────────────────────────────


@requires_symlink
def test_init_runs_sync_at_end(tmp_path):
    """After init, mAIcelium.code-workspace must exist (produced by sync_symlinks)."""
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    ws_file = tmp_path / "mAIcelium.code-workspace"
    assert ws_file.is_file(), "sync_symlinks must have run and produced the workspace file"


@requires_symlink
def test_init_sync_stays_in_the_given_root(tmp_path, monkeypatch):
    """The final sync must run on the root init was given, not on the
    checkout the code lives in (that sync rewrote the real workspace's
    generated files, and its .claude/settings.local.json, on every test run)."""
    import sync_symlinks

    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr(sync_symlinks, "resolve_root", lambda: str(elsewhere))
    target = tmp_path / "ws"
    target.mkdir()

    rc = init.main(root=str(target))
    assert rc == 0
    assert os.listdir(str(elsewhere)) == []


# ── Test 11: SessionStart hook emits a short message, not a file dump ─────────


@requires_symlink
def test_init_hook_emits_short_message_not_file_dump(tmp_path):
    """The SessionStart command syncs quietly and prints one short line per branch.

    Workspace and domain rules load natively from .claude/rules/maicelium/ (#79),
    so the success line only says where they are, for a session that started
    without project memory, and the failure line points at their sources.
    """
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    settings_file = tmp_path / ".claude" / "settings.json"
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    cmd = data["hooks"]["SessionStart"][0]["hooks"][0]["command"]

    assert "sync_symlinks.py" in cmd, "SessionStart command must invoke sync_symlinks.py"
    assert "sync_symlinks.py > /dev/null && echo " in cmd, (
        "sync output must be silenced so the hook prints only the short line"
    )
    head, sep, failure = cmd.partition(" || echo ")
    assert sep, "the failure branch must stay in the shell command"
    success = head.split(" && echo ", 1)[1]

    assert ".claude/rules/maicelium/" in success
    assert ".claude/projects-context.md" in success
    assert "mesh/rules/*.mdc" in failure
    assert "mesh/rules/_domains/" in failure

    # Must NOT dump any file via cat (KI-001 truncation)
    assert "cat " not in cmd, (
        "SessionStart command must not cat the context file (causes truncation)"
    )


# ── Test 12: SessionStart hook command is CP1252-safe (ASCII-only) ────────────


@requires_symlink
def test_init_hook_message_is_cp1252_safe(tmp_path):
    """The SessionStart command string must be ASCII-safe (no mojibake risk)."""
    rc = init.main(root=str(tmp_path))
    assert rc == 0

    settings_file = tmp_path / ".claude" / "settings.json"
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    cmd = data["hooks"]["SessionStart"][0]["hooks"][0]["command"]

    assert cmd.isascii(), (
        f"SessionStart command contains non-ASCII characters which risk CP1252 "
        f"mojibake on Windows. Offending chars: "
        f"{[c for c in cmd if not c.isascii()]}"
    )


# ── Test 13: TR-3 — nothing written outside root ────────────────────────────


@requires_symlink
def test_init_creates_nothing_outside_root(tmp_path_factory, monkeypatch):
    """init must not write anything under HOME when MAICELIUM_CONFIG_HOME redirects smug.

    Uses two DISJOINT temp dirs: one for the workspace root, one for the
    fake HOME. This ensures "outside root" is genuinely distinct from root.
    The autouse fixture already sets HOME/XDG/MAICELIUM_CONFIG_HOME; this test
    OVERRIDES those vars to point at a separate disjoint home, and redirects
    MAICELIUM_CONFIG_HOME back into root so the smug link stays inside root.
    """
    root = tmp_path_factory.mktemp("workspace")
    disjoint_home = tmp_path_factory.mktemp("home")

    # Override the autouse fixture's env: disjoint_home is the "real" HOME,
    # MAICELIUM_CONFIG_HOME points inside root so smug link lands there.
    monkeypatch.setenv("HOME", str(disjoint_home))
    monkeypatch.setenv("USERPROFILE", str(disjoint_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(disjoint_home / ".config"))
    monkeypatch.setenv("MAICELIUM_CONFIG_HOME", str(root / ".config"))

    # Snapshot every path under disjoint_home BEFORE init.
    def _snapshot(base):
        result = set()
        for dirpath, dirnames, filenames in os.walk(str(base)):
            for name in filenames + dirnames:
                result.add(os.path.join(dirpath, name))
        return result

    before = _snapshot(disjoint_home)

    rc = init.main(root=str(root))
    assert rc == 0

    after = _snapshot(disjoint_home)

    # Nothing new should have appeared under disjoint_home.
    new_paths = after - before
    assert new_paths == set(), (
        f"init wrote {len(new_paths)} path(s) outside root into HOME:\n"
        + "\n".join(sorted(new_paths))
    )

    # The smug symlink, if created, must live inside root — not under disjoint_home.
    smug_link = root / ".config" / "smug" / "mAIcelium.yml"
    if smug_link.exists() or smug_link.is_symlink():
        assert str(smug_link).startswith(str(root)), (
            f"smug symlink landed outside root: {smug_link}"
        )
    # Verify it did NOT land inside disjoint_home.
    bad_link = disjoint_home / ".config" / "smug" / "mAIcelium.yml"
    assert not (bad_link.exists() or bad_link.is_symlink()), (
        f"smug symlink incorrectly written to disjoint HOME: {bad_link}"
    )


# ── Test 14: TR-5 — symlink-free directory tree (no privilege required) ─────


def test_init_directory_tree_without_symlink_privilege(tmp_path, monkeypatch):
    """Verify the symlink-free helpers produce the expected tree and .gitkeep files.

    This test calls _create_directory_tree and the seed writers DIRECTLY,
    bypassing init.main (which would abort on Windows without Developer Mode).
    MAICELIUM_FORCE_NO_SYMLINK=1 documents the intent but is not strictly
    needed here because the helpers don't check privilege themselves.
    Nothing should be written outside tmp_path/root.
    """
    monkeypatch.setenv("MAICELIUM_FORCE_NO_SYMLINK", "1")
    root = tmp_path / "workspace"
    root.mkdir()

    # Call the symlink-free helpers directly.
    init._create_directory_tree(str(root))
    init._create_settings_json(str(root))
    init._create_workspace_md(str(root))

    # The canonical directory tree must be in place.
    expected_dirs = [
        "mesh/skills/_common/code-review",
        "mesh/skills/_common/testing",
        "mesh/skills/_domains/frontend-react",
        "mesh/layers",
        "mesh/rules",
        "mesh/prompts",
        "mesh/commands",
        ".cursor/rules",
        ".cursor/skills-cursor",
        ".claude/commands",
        ".claude/skills",
        ".agents",
        "projects",
        "repos",
        "bin",
    ]
    for rel in expected_dirs:
        assert (root / rel).is_dir(), f"missing directory after symlink-free init: {rel}"

    # .gitkeep sentinels must exist.
    assert (root / "projects" / ".gitkeep").is_file()
    assert (root / "mesh" / "layers" / ".gitkeep").is_file()
    assert (root / "mesh" / "skills" / "_clients" / ".gitkeep").is_file()

    # settings.json must have been dropped.
    settings = root / ".claude" / "settings.json"
    assert settings.is_file(), ".claude/settings.json must exist after symlink-free init"
    data = json.loads(settings.read_text())
    assert "permissions" in data

    # Nothing was written outside root.
    root_str = str(root)
    home_str = str(tmp_path / "_home")  # from autouse fixture
    if os.path.isdir(home_str):
        for dirpath, _, filenames in os.walk(home_str):
            for fname in filenames:
                full = os.path.join(dirpath, fname)
                assert full.startswith(root_str) or not full.startswith(home_str), (
                    f"unexpected write outside root: {full}"
                )


# ── .claude/skills/ scaffolding ─────────────────────────────────────────────


@requires_symlink
def test_init_creates_relative_claude_skill_links(tmp_path):
    """init must populate .claude/skills/ from the _common and _domains buckets
    with RELATIVE links, matching what _create_cursor_symlinks does."""
    root = tmp_path
    init._create_directory_tree(str(root))

    populated = root / "mesh" / "skills" / "_common" / "code-review"
    (populated / "SKILL.md").write_text(
        "---\nname: code-review\ndescription: d\n---\nbody\n", encoding="utf-8"
    )

    init._create_claude_symlinks(str(root))

    claude_skills = root / ".claude" / "skills"
    link = claude_skills / "code-review"
    assert link.is_symlink()
    assert not os.path.isabs(os.readlink(str(link)))
    assert (link / "SKILL.md").is_file(), "link must resolve into mesh/"

    # Parity with the Cursor helper: same buckets, same names.
    init._create_cursor_symlinks(str(root))
    cursor_names = sorted(os.listdir(str(root / ".cursor" / "skills-cursor")))
    claude_names = sorted(os.listdir(str(claude_skills)))
    assert claude_names == cursor_names, (
        "init must reflect the same skill set into .claude/skills/ and "
        f".cursor/skills-cursor/ ({claude_names} vs {cursor_names})"
    )


@requires_symlink
def test_init_claude_skills_never_writes_to_home(tmp_path, monkeypatch):
    """init must not touch ~/.claude/skills/ — the reflection is workspace-local."""
    fake_home = tmp_path / "home"
    (fake_home / ".claude").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))

    root = tmp_path / "ws"
    root.mkdir()
    init._create_directory_tree(str(root))
    populated = root / "mesh" / "skills" / "_common" / "planning"
    (populated / "SKILL.md").write_text(
        "---\nname: planning\ndescription: d\n---\nbody\n", encoding="utf-8"
    )
    init._create_claude_symlinks(str(root))

    assert (root / ".claude" / "skills" / "planning").is_symlink()
    assert not (fake_home / ".claude" / "skills").exists()


# ── Command-line arguments (the __main__ entry only) ────────────────────────


def _run_init_script(root, *args):
    """Run bin/init.py as a subprocess against an empty root; HOME is isolated."""
    import subprocess

    env = os.environ.copy()
    env["MAICELIUM_ROOT"] = str(root)
    return subprocess.run(
        [sys.executable, os.path.join(_BIN_DIR, "init.py"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=30,
    )


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_init_help_prints_usage_and_touches_nothing(tmp_path, flag):
    """`init.py --help` documents the command and must not initialise anything."""
    root = tmp_path / "ws"
    root.mkdir()

    result = _run_init_script(root, flag)

    assert result.returncode == 0, result.stderr
    assert "Usage:" in result.stdout
    assert "idempotent" in result.stdout.lower()
    assert "no arguments" in result.stdout.lower()
    assert list(root.iterdir()) == [], "init --help must not create anything"
    assert "Initializing mAIcelium" not in result.stdout


def test_init_unknown_argument_exits_2_and_touches_nothing(tmp_path):
    """init takes no arguments: an unexpected one must never run it."""
    root = tmp_path / "ws"
    root.mkdir()

    result = _run_init_script(root, "--bogus")

    assert result.returncode == 2
    assert "Usage:" in result.stderr
    assert result.stdout == ""
    assert list(root.iterdir()) == [], "init --bogus must not create anything"
