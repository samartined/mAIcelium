"""Empty skill placeholders under mesh/skills/{_common,_domains} (#63).

`init` used to create a real, empty folder for a list of skill and domain
names. The sync never replaces a real folder at a layer reflection's
destination, so a layer shipping one of those names was reported as
`[divergent]` and never reflected, and the empty `_common/workspace-guide`
hid the native `mesh/skills/workspace-guide`.

`init` now creates only the structural folders, and the sync heals an old
workspace: an empty placeholder a layer claims becomes the layer's link in the
same run, and one no layer claims is removed.
"""
import io
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout

import pytest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BIN_DIR = os.path.join(_REPO_ROOT, "bin")
if _BIN_DIR not in sys.path:
    sys.path.insert(0, _BIN_DIR)

import init  # noqa: E402
import sync_symlinks  # noqa: E402

from _marks import requires_symlink  # noqa: E402

_SKILL_DIRS = (
    (".cursor", "skills-cursor"),
    (".claude", "skills"),
    (".agents", "skills"),
)

# What older `init` versions created as empty placeholders.
_OLD_COMMON = ("code-review", "debug", "documentation", "git-workflow", "planning",
               "refactoring", "security-review", "testing", "workspace-guide")
_OLD_DOMAINS = ("frontend-react", "backend-python", "devops", "obsidian", "cursor")


@pytest.fixture(autouse=True)
def _isolate_home(tmp_path, monkeypatch):
    fake = tmp_path / "_home"
    fake.mkdir()
    monkeypatch.setenv("HOME", str(fake))
    monkeypatch.setenv("USERPROFILE", str(fake))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake / ".config"))
    monkeypatch.setenv("MAICELIUM_CONFIG_HOME", str(fake / ".config"))
    monkeypatch.delenv("MAICELIUM_ROOT", raising=False)


def _write(path, content):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as fh:
        fh.write(content)


def _sync(ws, *args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = sync_symlinks.main(list(args), root=str(ws))
    return rc, out.getvalue() + err.getvalue()


def _init(ws):
    out = io.StringIO()
    with redirect_stdout(out):
        rc = init.main(root=str(ws))
    assert rc == 0, out.getvalue()


def _devops_layer(base):
    layer = base / "core-layer"
    _write(layer / "skills" / "_domains" / "devops" / "x" / "SKILL.md",
           "---\nname: x\ndescription: d\n---\nbody\n")
    return layer


def _register_layer(ws, layer, name="core"):
    _write(ws / "WORKSPACE.md",
           f"# Active workspace\n\nmesh_layers:\n- name: {name}\n  path: {layer}\n")


def _dangling(ws):
    found = []
    for parts in _SKILL_DIRS:
        d = os.path.join(str(ws), *parts)
        if not os.path.isdir(d):
            continue
        for entry in os.listdir(d):
            full = os.path.join(d, entry)
            if os.path.islink(full) and not os.path.exists(full):
                found.append(os.path.join(*parts, entry))
    return found


def _make_old_placeholders(ws):
    for name in _OLD_COMMON:
        os.makedirs(os.path.join(str(ws), "mesh", "skills", "_common", name), exist_ok=True)
    for name in _OLD_DOMAINS:
        os.makedirs(os.path.join(str(ws), "mesh", "skills", "_domains", name), exist_ok=True)


def _native_workspace_guide(ws):
    _write(ws / "mesh" / "skills" / "workspace-guide" / "SKILL.md",
           "---\nname: workspace-guide\ndescription: d\n---\nbody\n")


# ── init ─────────────────────────────────────────────────────────────────────


@requires_symlink
def test_init_creates_no_skill_placeholders(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _init(ws)

    for bucket in ("_common", "_domains"):
        bucket_dir = ws / "mesh" / "skills" / bucket
        assert bucket_dir.is_dir(), f"structural folder mesh/skills/{bucket} missing"
        children = [e for e in os.listdir(str(bucket_dir))
                    if os.path.isdir(os.path.join(str(bucket_dir), e))]
        assert children == [], f"init created placeholder folders in {bucket}: {children}"
    assert (ws / "mesh" / "skills" / "_clients").is_dir()


@requires_symlink
def test_init_then_add_layer_reflects_domain_skill(tmp_path):
    """The issue's reproduction: init, then add-layer shipping _domains/devops."""
    ws = tmp_path / "ws"
    ws.mkdir()
    _init(ws)
    layer = _devops_layer(tmp_path)

    env = {**os.environ, "MAICELIUM_ROOT": str(ws)}
    result = subprocess.run(
        [sys.executable, os.path.join(_BIN_DIR, "add_mesh_layer.py"), str(layer), "core"],
        cwd=str(ws), capture_output=True, text=True, env=env,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "divergent" not in result.stdout + result.stderr

    for parts in _SKILL_DIRS:
        link = os.path.join(str(ws), *parts, "devops--x")
        assert os.path.islink(link), f"{'/'.join(parts)}/devops--x missing"
        assert os.path.isfile(os.path.join(link, "SKILL.md"))
    rc, out = _sync(ws, "--check-only")
    assert rc == 0, out


# ── sync heals an old workspace ──────────────────────────────────────────────


@requires_symlink
def test_sync_replaces_empty_placeholder_claimed_by_a_layer(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _make_old_placeholders(ws)
    _register_layer(ws, _devops_layer(tmp_path))

    rc, out = _sync(ws)
    assert rc == 0, out
    assert "divergent" not in out and "drift" not in out.lower(), out

    domain = ws / "mesh" / "skills" / "_domains" / "devops"
    assert domain.is_symlink(), "empty placeholder was not replaced by the layer link"
    for parts in _SKILL_DIRS:
        assert os.path.islink(os.path.join(str(ws), *parts, "devops--x"))


@requires_symlink
def test_sync_removes_orphan_placeholders_and_restores_native_skill(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _native_workspace_guide(ws)
    _make_old_placeholders(ws)
    # An old workspace had already reflected the placeholders.
    rc, out = _sync(ws)
    assert rc == 0, out
    _make_old_placeholders(ws)  # in case the first sync already removed them
    for parts in _SKILL_DIRS:
        d = os.path.join(str(ws), *parts)
        os.makedirs(d, exist_ok=True)
        for name in _OLD_COMMON:
            link = os.path.join(d, name)
            if os.path.lexists(link):
                os.unlink(link)
            os.symlink(os.path.relpath(
                os.path.join(str(ws), "mesh", "skills", "_common", name), d), link)
    _register_layer(ws, _devops_layer(tmp_path))

    rc, out = _sync(ws)
    assert rc == 0, out

    for bucket, names in (("_common", _OLD_COMMON), ("_domains", _OLD_DOMAINS)):
        for name in names:
            p = os.path.join(str(ws), "mesh", "skills", bucket, name)
            if bucket == "_domains" and name == "devops":
                assert os.path.islink(p)
                continue
            assert not os.path.lexists(p), f"orphan placeholder left: {bucket}/{name}"

    guide = ws / ".claude" / "skills" / "workspace-guide"
    assert guide.is_symlink()
    assert os.path.realpath(str(guide)) == os.path.realpath(
        str(ws / "mesh" / "skills" / "workspace-guide"))
    assert _dangling(ws) == [], f"dangling links after one sync: {_dangling(ws)}"


@requires_symlink
def test_sync_heal_is_idempotent(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _native_workspace_guide(ws)
    _make_old_placeholders(ws)
    _register_layer(ws, _devops_layer(tmp_path))

    rc, out = _sync(ws)
    assert rc == 0, out

    def snapshot():
        snap = {}
        for dirpath, dirnames, filenames in os.walk(str(ws)):
            for name in dirnames + filenames:
                full = os.path.join(dirpath, name)
                if os.path.islink(full):
                    snap[os.path.relpath(full, str(ws))] = os.readlink(full)
                elif os.path.isdir(full):
                    snap[os.path.relpath(full, str(ws))] = "<dir>"
        return snap

    first = snapshot()
    rc, out = _sync(ws)
    assert rc == 0, out
    assert snapshot() == first


@requires_symlink
def test_sync_dry_run_shows_placeholder_removals_without_doing_them(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _make_old_placeholders(ws)
    _register_layer(ws, _devops_layer(tmp_path))

    rc, out = _sync(ws, "--dry-run")
    assert rc == 0, out
    common_planning = os.path.join(str(ws), "mesh", "skills", "_common", "planning")
    devops = os.path.join(str(ws), "mesh", "skills", "_domains", "devops")
    assert common_planning in out, out
    assert devops in out, out
    assert os.path.isdir(common_planning) and not os.path.islink(common_planning)
    assert os.path.isdir(devops) and not os.path.islink(devops)


@requires_symlink
def test_check_only_ignores_empty_placeholders(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _make_old_placeholders(ws)
    _register_layer(ws, _devops_layer(tmp_path))

    rc, out = _sync(ws, "--check-only")
    assert rc == 0, out
    assert os.path.isdir(str(ws / "mesh" / "skills" / "_domains" / "devops"))
    assert not (ws / "mesh" / "skills" / "_domains" / "devops").is_symlink()


@requires_symlink
@pytest.mark.parametrize("fix_drift", [False, True])
def test_placeholder_holding_a_file_stays_divergent(tmp_path, fix_drift):
    ws = tmp_path / "ws"
    ws.mkdir()
    held = ws / "mesh" / "skills" / "_domains" / "devops" / "notes.txt"
    _write(held, "local notes\n")
    orphan = ws / "mesh" / "skills" / "_common" / "kept"
    _write(orphan / ".gitkeep", "")
    _register_layer(ws, _devops_layer(tmp_path))

    args = ["--fix-drift"] if fix_drift else []
    rc, out = _sync(ws, *args)
    assert rc == 0, out
    assert "[divergent]" in out, out
    assert held.read_text() == "local notes\n"
    assert not (ws / "mesh" / "skills" / "_domains" / "devops").is_symlink()
    assert (orphan / ".gitkeep").is_file(), "a non-empty unclaimed folder was touched"
    rc, out = _sync(ws, "--check-only")
    assert rc == 1, out


@requires_symlink
def test_sync_leaves_client_containers_alone(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    empty_client = ws / "mesh" / "skills" / "_clients" / "globex"
    empty_client.mkdir(parents=True)

    rc, out = _sync(ws)
    assert rc == 0, out
    assert empty_client.is_dir()
