"""Tests for bin/add_project.py and bin/remove_project.py.

These tests build a miniature workspace under tmp_path that mimics the
real layout (bin/, bin/_lib/, mesh/conventions.json) so the scripts can
operate against a clean root via the ``--root`` injection done by
``resolve_root`` patching.
"""
import io
import os
import shutil
import subprocess
import sys
import textwrap
from contextlib import redirect_stdout

import pytest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BIN_DIR = os.path.join(_REPO_ROOT, "bin")
if _BIN_DIR not in sys.path:
    sys.path.insert(0, _BIN_DIR)

import add_project  # noqa: E402
import remove_project  # noqa: E402
import separate_git  # noqa: E402

from _marks import requires_symlink


def _bootstrap_workspace(tmp_path):
    """Create a minimal real workspace under tmp_path/workspace and return its path.

    The workspace contains:
      - bin/ symlink to the real bin/ so the scripts can import _lib
      - mesh/conventions.json copied from the real one
      - empty projects/ directory
    """
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "projects").mkdir()
    (ws / "mesh").mkdir()
    shutil.copy(
        os.path.join(_REPO_ROOT, "mesh", "conventions.json"),
        str(ws / "mesh" / "conventions.json"),
    )
    return ws


def _make_fake_project(base, name, with_rule=True, with_skill=True):
    """Create a fake project repo with optional rule and skill content."""
    repo = base / name
    repo.mkdir()
    if with_rule:
        rules_dir = repo / ".cursor" / "rules"
        rules_dir.mkdir(parents=True)
        (rules_dir / "rule.md").write_text("# test rule\n")
    if with_skill:
        skill_dir = repo / ".cursor" / "skills" / "myskill"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("# skill body\n")
    return repo


def _patch_root(monkeypatch, workspace):
    """Force resolve_root to return our temp workspace for all modules."""
    workspace_str = str(workspace)
    monkeypatch.setattr(add_project, "resolve_root", lambda: workspace_str)
    monkeypatch.setattr(remove_project, "resolve_root", lambda: workspace_str)
    monkeypatch.setattr(separate_git, "resolve_root", lambda: workspace_str)


# ────────────────────────────────────────────────────────────────────────────
# add_project
# ────────────────────────────────────────────────────────────────────────────


@requires_symlink
def test_add_project_creates_symlinks_and_workspace_entry(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "demo", str(repo)])

    assert rc == 0, buf.getvalue()

    link = ws / "projects" / "demo"
    assert link.is_symlink()
    assert os.path.realpath(str(link)) == os.path.realpath(str(repo))

    rule_link = ws / ".cursor" / "rules" / "demo--rule.md"
    assert rule_link.is_symlink()

    skill_link = ws / ".cursor" / "skills-cursor" / "demo--myskill"
    assert skill_link.is_symlink()

    wf = ws / "WORKSPACE.md"
    assert wf.is_file()
    content = wf.read_text()
    assert "- name: demo" in content
    assert f"path: {os.path.realpath(str(repo))}" in content

    code_ws = ws / "mAIcelium.code-workspace"
    assert code_ws.is_file()

    claude_ctx = ws / ".claude" / "projects-context.md"
    assert claude_ctx.is_file()


def test_add_project_rejects_invalid_name(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "bad name!", str(repo)])

    assert rc == 1
    assert "Invalid project name" in buf.getvalue()


def test_add_project_rejects_missing_path(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    _patch_root(monkeypatch, ws)

    bogus = tmp_path / "does_not_exist"

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "demo", str(bogus)])

    assert rc == 1
    assert "does not exist" in buf.getvalue()


@requires_symlink
def test_add_project_refuses_duplicate(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        add_project.main(["add_project.py", "demo", str(repo)])
        rc = add_project.main(["add_project.py", "demo", str(repo)])

    assert rc == 1
    assert "already exists" in buf.getvalue()


@requires_symlink
def test_add_project_code_only_skips_imports(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "--code-only", "demo", str(repo)])

    assert rc == 0
    assert (ws / "projects" / "demo").is_symlink()
    assert not (ws / ".cursor" / "rules" / "demo--rule.md").exists()
    assert not (ws / ".cursor" / "skills-cursor" / "demo--myskill").exists()


@requires_symlink
def test_add_project_reversed_order_path_first(tmp_path, monkeypatch):
    """Either-order: <path> <name> works the same as the classic <name> <path>."""
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", str(repo), "demo"])  # path first

    assert rc == 0, buf.getvalue()
    link = ws / "projects" / "demo"
    assert link.is_symlink()
    assert os.path.realpath(str(link)) == os.path.realpath(str(repo))


@requires_symlink
def test_add_project_bare_cwd_folder_as_path(tmp_path, monkeypatch):
    """A folder in the current directory given WITHOUT a slash is detected as the path."""
    ws = _bootstrap_workspace(tmp_path)
    _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)
    monkeypatch.chdir(tmp_path)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "fakeproj", "demo"])  # bare, no slash

    assert rc == 0, buf.getvalue()
    link = ws / "projects" / "demo"
    assert link.is_symlink()
    assert os.path.realpath(str(link)) == os.path.realpath(str(tmp_path / "fakeproj"))


def test_add_project_ambiguous_two_existing_dirs_errors(tmp_path, monkeypatch):
    """Both args are bare existing directories -> hard error forcing --path/--name; nothing created."""
    ws = _bootstrap_workspace(tmp_path)
    (tmp_path / "aaa").mkdir()
    (tmp_path / "bbb").mkdir()
    _patch_root(monkeypatch, ws)
    monkeypatch.chdir(tmp_path)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "aaa", "bbb"])

    out = buf.getvalue()
    assert rc == 1
    assert "mbiguous" in out
    assert "--path" in out and "--name" in out
    assert not (ws / "projects" / "aaa").exists()
    assert not (ws / "projects" / "bbb").exists()


@requires_symlink
def test_add_project_explicit_flags(tmp_path, monkeypatch):
    """--path/--name resolve roles unambiguously regardless of order/existence."""
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "--path", str(repo), "--name", "demo"])

    assert rc == 0, buf.getvalue()
    assert (ws / "projects" / "demo").is_symlink()


# ────────────────────────────────────────────────────────────────────────────
# remove_project
# ────────────────────────────────────────────────────────────────────────────


@requires_symlink
def test_add_then_remove_leaves_clean_state(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        add_project.main(["add_project.py", "demo", str(repo)])
        rc = remove_project.main(["remove_project.py", "demo"])

    assert rc == 0, buf.getvalue()

    assert not (ws / "projects" / "demo").exists()
    assert not (ws / "projects" / "demo").is_symlink()
    assert not (ws / ".cursor" / "rules" / "demo--rule.md").exists()
    assert not (ws / ".cursor" / "skills-cursor" / "demo--myskill").exists()

    content = (ws / "WORKSPACE.md").read_text()
    assert "- name: demo" not in content
    assert f"path: {os.path.realpath(str(repo))}" not in content

    assert repo.is_dir()
    assert (repo / ".cursor" / "rules" / "rule.md").is_file()


@requires_symlink
def test_add_and_remove_update_local_additional_directories(tmp_path, monkeypatch):
    """Mounting a repo lists its real path as a Claude Code working directory,
    so Write/Edit through projects/<name> is not judged outside the workspace;
    unmounting removes it again."""
    import json

    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)
    settings = ws / ".claude" / "settings.local.json"

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "demo", str(repo)])
    assert rc == 0, buf.getvalue()
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data["permissions"]["additionalDirectories"] == [os.path.realpath(str(repo))]

    with redirect_stdout(buf):
        rc = remove_project.main(["remove_project.py", "demo"])
    assert rc == 0, buf.getvalue()
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert "additionalDirectories" not in data.get("permissions", {})


def test_remove_nonexistent_project_does_not_crash(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = remove_project.main(["remove_project.py", "ghost"])

    out = buf.getvalue()
    assert rc == 1
    assert "does not exist" in out


def test_remove_invalid_name(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = remove_project.main(["remove_project.py", "bad name!"])

    assert rc == 1
    assert "Invalid project name" in buf.getvalue()


def test_remove_no_arg_shows_usage(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = remove_project.main(["remove_project.py"])

    out = buf.getvalue()
    assert rc == 1
    assert "Usage:" in out
    assert "Active projects" in out


@requires_symlink
def test_remove_preserves_other_sections(tmp_path, monkeypatch):
    """WORKSPACE.md with mesh_layers + projects: remove keeps mesh_layers intact."""
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    wf = ws / "WORKSPACE.md"
    wf.write_text(
        textwrap.dedent(
            f"""\
            # Active workspace

            mesh_layers:
              - name: client_a
                path: /abs/path/client_a
                client: clienta
              - name: client_b
                path: /abs/path/client_b

            projects:
            - name: demo
              path: {os.path.realpath(str(repo))}
              added: 2024-01-01T00:00:00
            - name: keep_me
              path: /some/where
              added: 2024-01-02T00:00:00

            mcp_source:
              path: /some/mcp
            """
        )
    )

    os.symlink(str(repo), str(ws / "projects" / "demo"))

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = remove_project.main(["remove_project.py", "demo"])

    assert rc == 0, buf.getvalue()

    after = wf.read_text()
    assert "mesh_layers:" in after
    assert "client_a" in after
    assert "client_b" in after
    assert "mcp_source:" in after
    assert "keep_me" in after
    assert "- name: demo" not in after
    assert os.path.realpath(str(repo)) not in after


@requires_symlink
def test_remove_cleans_agents_projects_tree(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    agents_proj = ws / ".agents" / "projects" / "demo"
    agents_proj.mkdir(parents=True)
    target = tmp_path / "agents-target"
    target.mkdir()
    os.symlink(str(target), str(agents_proj / "link"))

    buf = io.StringIO()
    with redirect_stdout(buf):
        add_project.main(["add_project.py", "demo", str(repo)])
        rc = remove_project.main(["remove_project.py", "demo"])

    assert rc == 0
    assert not agents_proj.exists()
    assert target.is_dir()


# ────────────────────────────────────────────────────────────────────────────
# --help on the project scripts (exit 0, usage on stdout, nothing changed)
# ────────────────────────────────────────────────────────────────────────────


def _run_script(script, root, *args):
    env = os.environ.copy()
    env["MAICELIUM_ROOT"] = str(root)
    return subprocess.run(
        [sys.executable, os.path.join(_REPO_ROOT, "bin", script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=30,
    )


def _snapshot(root):
    return sorted(
        os.path.relpath(os.path.join(d, n), str(root))
        for d, dirs, files in os.walk(str(root))
        for n in dirs + files
    )


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_add_project_help_prints_usage_and_changes_nothing(tmp_path, flag):
    ws = _bootstrap_workspace(tmp_path)
    before = _snapshot(ws)

    result = _run_script("add_project.py", ws, flag)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Usage: add_project.py" in result.stdout
    assert "Unknown flag" not in result.stdout
    assert _snapshot(ws) == before


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_remove_project_help_prints_usage_and_changes_nothing(tmp_path, flag):
    ws = _bootstrap_workspace(tmp_path)
    before = _snapshot(ws)

    result = _run_script("remove_project.py", ws, flag)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Usage: remove_project.py" in result.stdout
    assert "Invalid project name" not in result.stdout
    assert _snapshot(ws) == before


# ────────────────────────────────────────────────────────────────────────────
# separate_git (smoke test only)
# ────────────────────────────────────────────────────────────────────────────


def test_separate_git_help_smoke():
    """separate_git imports cleanly and --help prints usage."""
    result = subprocess.run(
        [sys.executable, os.path.join(_REPO_ROOT, "bin", "separate_git.py"), "--help"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "separate_git.py" in result.stdout
    assert ".git" in result.stdout


def test_separate_git_no_git_dir_errors_clean(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = separate_git.main(["separate_git.py"])

    out = buf.getvalue()
    assert rc == 1
    assert "No .git directory found" in out


def test_separate_git_moves_git_and_emits_alias(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    (ws / "bin").mkdir()
    (ws / ".git").mkdir()
    (ws / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = separate_git.main(["separate_git.py"])

    assert rc == 0, buf.getvalue()
    assert not (ws / ".git").exists()
    backup = tmp_path / "workspace-git-backup"
    assert (backup / ".git" / "HEAD").is_file()
    alias = ws / "bin" / ".git-alias.sh"
    assert alias.is_file()
    assert "maicelium-git" in alias.read_text()


def test_separate_git_refuses_existing_backup(tmp_path, monkeypatch):
    ws = _bootstrap_workspace(tmp_path)
    (ws / ".git").mkdir()
    backup = tmp_path / "workspace-git-backup"
    backup.mkdir()
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = separate_git.main(["separate_git.py"])

    out = buf.getvalue()
    assert rc == 1
    assert "Backup directory already exists" in out


# ────────────────────────────────────────────────────────────────────────────
# BUG-01 regression: blank lines inside an entry must not survive removal
# ────────────────────────────────────────────────────────────────────────────


@requires_symlink
def test_remove_project_preserves_following_entry_with_blank_line(tmp_path, monkeypatch):
    """Removing 'alpha' must not leave orphaned indented lines from its block.

    WORKSPACE.md has a blank line inside the alpha entry (between 'path:' and
    'added:').  After removal only the beta entry must remain, with no orphaned
    '  added: 2024-01-01' line.
    """
    ws = _bootstrap_workspace(tmp_path)
    repo_alpha = _make_fake_project(tmp_path, "alpha_repo")
    repo_beta = _make_fake_project(tmp_path, "beta_repo")
    _patch_root(monkeypatch, ws)

    # Seed WORKSPACE.md with a blank line *inside* the alpha entry block.
    wf = ws / "WORKSPACE.md"
    wf.write_text(
        "# Active workspace\n"
        "projects:\n"
        "- name: alpha\n"
        "  path: /a\n"
        "\n"
        "  added: 2024-01-01\n"
        "- name: beta\n"
        "  path: /b\n"
    )

    # Create the symlink so remove_project accepts the request.
    (ws / "projects").mkdir(exist_ok=True)
    os.symlink(str(repo_alpha), str(ws / "projects" / "alpha"))

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = remove_project.main(["remove_project.py", "alpha"])

    assert rc == 0, buf.getvalue()

    content = wf.read_text()
    assert "- name: alpha" not in content
    # The orphan line that was previously left behind.
    assert "  added: 2024-01-01" not in content
    # The beta entry must be fully intact.
    assert "- name: beta" in content
    assert "  path: /b" in content


# ────────────────────────────────────────────────────────────────────────────
# BUG-03 regression: separate_git cleans empty backup on move failure
# ────────────────────────────────────────────────────────────────────────────


def test_separate_git_cleans_backup_on_move_failure(tmp_path, monkeypatch):
    """When shutil.move raises, the empty backup directory must be removed.

    Without the fix, the backup dir is left empty and a subsequent invocation
    refuses to run ("Backup directory already exists"), creating an
    unrecoverable state without manual intervention.
    """
    ws = _bootstrap_workspace(tmp_path)
    (ws / "bin").mkdir()
    (ws / ".git").mkdir()
    (ws / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    _patch_root(monkeypatch, ws)

    # Make shutil.move fail unconditionally.
    monkeypatch.setattr(shutil, "move", lambda *a, **kw: (_ for _ in ()).throw(OSError("simulated move failure")))

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = separate_git.main(["separate_git.py"])

    assert rc == 1, buf.getvalue()

    backup = tmp_path / "workspace-git-backup"
    # The backup directory must have been cleaned up.
    assert not backup.exists(), (
        f"Empty backup dir was not removed after failed move: {backup}"
    )
    # The original .git must still be intact.
    assert (ws / ".git" / "HEAD").is_file(), ".git was lost despite failed move"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


# ────────────────────────────────────────────────────────────────────────────
# .claude/skills/ reflection (Claude Code native skill discovery)
# ────────────────────────────────────────────────────────────────────────────


@requires_symlink
def test_add_project_imports_skills_into_claude_skills(tmp_path, monkeypatch):
    """A plugged-in project's skills must land in .claude/skills/ too, so Claude
    Code registers them natively instead of relying on the operator to browse
    mesh/ by hand."""
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "demo", str(repo)])

    assert rc == 0, buf.getvalue()

    claude_link = ws / ".claude" / "skills" / "demo--myskill"
    assert claude_link.is_symlink(), (
        ".claude/skills/demo--myskill missing — project skills are not "
        "registered for Claude Code"
    )
    assert (claude_link / "SKILL.md").is_file()


@requires_symlink
def test_remove_project_prunes_claude_skills(tmp_path, monkeypatch):
    """Unplugging must prune .claude/skills/<name>--*.

    The link points at the real repo, which still exists on disk, so it never
    goes dangling — sync's broken-symlink cleanup would not catch it. Without
    an explicit prune the unplugged project's skills stay registered in Claude
    Code forever.
    """
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        add_project.main(["add_project.py", "demo", str(repo)])
        assert (ws / ".claude" / "skills" / "demo--myskill").is_symlink()
        rc = remove_project.main(["remove_project.py", "demo"])

    assert rc == 0, buf.getvalue()
    assert not os.path.lexists(str(ws / ".claude" / "skills" / "demo--myskill")), (
        "unplugged project skill still registered under .claude/skills/"
    )
    # The real repo must be untouched.
    assert (repo / ".cursor" / "skills" / "myskill" / "SKILL.md").is_file()


@requires_symlink
def test_add_project_code_only_skips_claude_skills(tmp_path, monkeypatch):
    """--code-only must not register skills in .claude/skills/ either."""
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "fakeproj")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = add_project.main(["add_project.py", "--code-only", "demo", str(repo)])

    assert rc == 0
    assert not (ws / ".claude" / "skills" / "demo--myskill").exists()


# ────────────────────────────────────────────────────────────────────────────
# remove_project keeps the reflections of a same-named mesh layer (#74)
# ────────────────────────────────────────────────────────────────────────────

_LINK_DIRS = (
    (".cursor", "rules"),
    (".cursor", "skills-cursor"),
    (".claude", "skills"),
    (".agents", "rules"),
    (".agents", "skills"),
)


def _sync(ws):
    """Run one full sync against the temp workspace (imported lazily: it is heavy)."""
    import sync_symlinks

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = sync_symlinks.main([], root=str(ws))
    assert rc == 0, buf.getvalue()


def _register_layer(ws, name, path):
    """Write a WORKSPACE.md that registers one mesh layer (projects come later)."""
    (ws / "WORKSPACE.md").write_text(
        f"# Active workspace\n\nmesh_layers:\n- name: {name}\n  path: {path}\n",
        encoding="utf-8",
    )


def _make_client_layer(base, name):
    """A layer shipping one client skill and one client rule."""
    layer = base / name
    (layer / "skills" / "jira-flow").mkdir(parents=True)
    (layer / "skills" / "jira-flow" / "SKILL.md").write_text("# jira flow\n")
    (layer / "rules").mkdir(parents=True)
    (layer / "rules" / f"{name}-conventions.mdc").write_text("# conventions\n")
    return layer


def _links_named(ws, entry):
    """The folders (as 'a/b') of _LINK_DIRS that hold a link called `entry`."""
    return {
        "/".join(parts) for parts in _LINK_DIRS
        if os.path.islink(os.path.join(str(ws), *parts, entry))
    }


@requires_symlink
def test_remove_project_keeps_same_named_layer_reflections(tmp_path, monkeypatch):
    """A client layer and its project are routinely both called `acme` (KI-003).

    The layer is reflected as `acme--<skill>` / `acme--<rule>` into the same
    folders the project's imports use. Unplugging the project must take away
    only the project's own links, without waiting for a sync to restore the
    layer's.
    """
    ws = _bootstrap_workspace(tmp_path)
    layer = _make_client_layer(tmp_path / "layers", "acme")
    repo = _make_fake_project(tmp_path, "acme-repo")
    _register_layer(ws, "acme", layer)
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert add_project.main(["add_project.py", "acme", str(repo)]) == 0
    _sync(ws)
    all_five = {"/".join(p) for p in _LINK_DIRS}
    assert _links_named(ws, "acme--jira-flow") == {
        ".cursor/skills-cursor", ".claude/skills", ".agents/skills"}
    assert _links_named(ws, "acme--acme-conventions.mdc") == {
        ".cursor/rules", ".agents/rules"}
    assert _links_named(ws, "acme--myskill")
    assert _links_named(ws, "acme--rule.md")

    with redirect_stdout(buf):
        rc = remove_project.main(["remove_project.py", "acme"])
    assert rc == 0, buf.getvalue()

    kept = _links_named(ws, "acme--jira-flow") | _links_named(ws, "acme--acme-conventions.mdc")
    assert kept == all_five, "the same-named layer's reflections were removed"
    assert _links_named(ws, "acme--myskill") == set(), "project skill left behind"
    assert _links_named(ws, "acme--rule.md") == set(), "project rule left behind"


@requires_symlink
def test_remove_project_named_like_a_skill_domain_keeps_domain_skills(tmp_path, monkeypatch):
    """A project called like a skill domain shares the `<domain>--` prefix."""
    ws = _bootstrap_workspace(tmp_path)
    layer = tmp_path / "layers" / "core"
    (layer / "skills" / "_domains" / "devops" / "x").mkdir(parents=True)
    (layer / "skills" / "_domains" / "devops" / "x" / "SKILL.md").write_text("# x\n")
    repo = _make_fake_project(tmp_path, "devops-repo")
    _register_layer(ws, "core", layer)
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert add_project.main(["add_project.py", "devops", str(repo)]) == 0
    _sync(ws)
    domain_dirs = {".cursor/skills-cursor", ".claude/skills", ".agents/skills"}
    assert _links_named(ws, "devops--x") == domain_dirs

    with redirect_stdout(buf):
        assert remove_project.main(["remove_project.py", "devops"]) == 0

    assert _links_named(ws, "devops--x") == domain_dirs, "domain skill removed"
    assert _links_named(ws, "devops--myskill") == set()
    assert _links_named(ws, "devops--rule.md") == set()


@requires_symlink
def test_remove_project_mounted_also_as_layer_keeps_layer_links(tmp_path, monkeypatch):
    """One repository mounted both as layer `acme` and as project `acme`.

    The layer's reflections then also resolve inside the removed project's
    repository, so "resolves inside the repo" cannot tell them apart; only
    "points into the workspace's own mesh/" can.
    """
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "acme-repo")
    (repo / "skills" / "jira-flow").mkdir(parents=True)
    (repo / "skills" / "jira-flow" / "SKILL.md").write_text("# jira flow\n")
    (repo / "rules").mkdir()
    (repo / "rules" / "acme-conventions.mdc").write_text("# conventions\n")
    _register_layer(ws, "acme", repo)
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert add_project.main(["add_project.py", "acme", str(repo)]) == 0
    _sync(ws)

    with redirect_stdout(buf):
        assert remove_project.main(["remove_project.py", "acme"]) == 0

    assert _links_named(ws, "acme--jira-flow") == {
        ".cursor/skills-cursor", ".claude/skills", ".agents/skills"}
    assert _links_named(ws, "acme--acme-conventions.mdc") == {
        ".cursor/rules", ".agents/rules"}
    assert _links_named(ws, "acme--myskill") == set()
    assert _links_named(ws, "acme--rule.md") == set()


@requires_symlink
def test_remove_project_without_layer_removes_every_prefixed_link(tmp_path, monkeypatch):
    """No layer: every `<name>--*` link goes, a dangling one included."""
    ws = _bootstrap_workspace(tmp_path)
    repo = _make_fake_project(tmp_path, "solo-repo")
    _patch_root(monkeypatch, ws)

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert add_project.main(["add_project.py", "solo", str(repo)]) == 0
    dangling = ws / ".claude" / "skills" / "solo--gone"
    os.symlink(str(tmp_path / "nowhere"), str(dangling))

    with redirect_stdout(buf):
        assert remove_project.main(["remove_project.py", "solo"]) == 0

    for entry in ("solo--myskill", "solo--rule.md", "solo--gone"):
        assert _links_named(ws, entry) == set(), entry
