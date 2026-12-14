"""Tests for _lib.symlinks."""
import os

from _lib.symlinks import detect_junction, find_broken_symlinks
from _marks import requires_symlink


def test_find_broken_symlinks_empty_when_dir_missing(tmp_path):
    missing = tmp_path / "nope"
    assert find_broken_symlinks(str(missing)) == []


@requires_symlink
def test_find_broken_symlinks_detects_dangling(tmp_path):
    link = tmp_path / "dangling"
    os.symlink("/no/such/path/exists", str(link))

    broken = find_broken_symlinks(str(tmp_path))

    assert str(link) in broken


@requires_symlink
def test_find_broken_symlinks_ignores_valid(tmp_path):
    real = tmp_path / "real.txt"
    real.write_text("ok")
    link = tmp_path / "good_link"
    os.symlink(str(real), str(link))

    broken = find_broken_symlinks(str(tmp_path))

    assert str(link) not in broken


@requires_symlink
def test_find_broken_symlinks_respects_maxdepth(tmp_path):
    deep = tmp_path / "a" / "b" / "c" / "d"
    deep.mkdir(parents=True)
    link = deep / "dangling"
    os.symlink("/no/such/target", str(link))

    broken_shallow = find_broken_symlinks(str(tmp_path), maxdepth=2)
    broken_deep = find_broken_symlinks(str(tmp_path), maxdepth=5)

    assert str(link) not in broken_shallow
    assert str(link) in broken_deep


def test_detect_junction_false_for_regular_dir(tmp_path):
    """A regular directory is never a junction, on any platform."""
    d = tmp_path / "regular"
    d.mkdir()
    assert detect_junction(str(d)) is False


# ── is_mesh_reflection (#74) ─────────────────────────────────────────────────


def _mesh_ws(tmp_path):
    ws = tmp_path / "ws"
    for sub in (("mesh", "rules", "_clients", "acme"),
                ("mesh", "skills", "_clients", "acme", "flow"),
                (".claude", "skills")):
        (ws.joinpath(*sub)).mkdir(parents=True)
    (ws / "mesh" / "rules" / "_clients" / "acme" / "r.mdc").write_text("r")
    return ws


@requires_symlink
def test_is_mesh_reflection_true_for_relative_link_into_mesh(tmp_path):
    from _lib.symlinks import is_mesh_reflection

    ws = _mesh_ws(tmp_path)
    skill = ws / ".claude" / "skills" / "acme--flow"
    os.symlink(os.path.join("..", "..", "mesh", "skills", "_clients", "acme", "flow"), str(skill))
    rule = ws / ".claude" / "skills" / "acme--r.mdc"
    os.symlink(os.path.join("..", "..", "mesh", "rules", "_clients", "acme", "r.mdc"), str(rule))

    assert is_mesh_reflection(str(skill), str(ws))
    assert is_mesh_reflection(str(rule), str(ws))


@requires_symlink
def test_is_mesh_reflection_false_for_project_import_and_dangling(tmp_path):
    from _lib.symlinks import is_mesh_reflection

    ws = _mesh_ws(tmp_path)
    repo = tmp_path / "repo" / "skills" / "flow"
    repo.mkdir(parents=True)
    imported = ws / ".claude" / "skills" / "acme--imported"
    os.symlink(str(repo), str(imported))
    dangling = ws / ".claude" / "skills" / "acme--gone"
    os.symlink(str(tmp_path / "nowhere"), str(dangling))
    real_dir = ws / ".claude" / "skills" / "acme--real"
    real_dir.mkdir()

    assert not is_mesh_reflection(str(imported), str(ws))
    assert not is_mesh_reflection(str(dangling), str(ws))
    assert not is_mesh_reflection(str(real_dir), str(ws))


@requires_symlink
def test_is_mesh_reflection_reads_only_the_first_hop(tmp_path):
    """A project import into a repo that is itself linked from mesh/ is not a
    reflection: only the link's own target counts, not where it resolves."""
    from _lib.symlinks import is_mesh_reflection

    ws = _mesh_ws(tmp_path)
    repo = tmp_path / "repo"
    (repo / "skills" / "flow").mkdir(parents=True)
    (ws / "mesh" / "layers").mkdir()
    os.symlink(str(repo), str(ws / "mesh" / "layers" / "acme"))
    imported = ws / ".claude" / "skills" / "acme--flow2"
    os.symlink(str(repo / "skills" / "flow"), str(imported))
    via_layer = ws / ".claude" / "skills" / "acme--flow"
    os.symlink(os.path.join("..", "..", "mesh", "layers", "acme", "skills", "flow"), str(via_layer))

    assert not is_mesh_reflection(str(imported), str(ws))
    # mesh/layers is not mesh/rules or mesh/skills
    assert not is_mesh_reflection(str(via_layer), str(ws))


@requires_symlink
def test_is_mesh_reflection_holds_when_root_is_reached_through_a_link(tmp_path):
    from _lib.symlinks import is_mesh_reflection

    ws = _mesh_ws(tmp_path)
    alias = tmp_path / "alias"
    os.symlink(str(ws), str(alias))
    skill = ws / ".claude" / "skills" / "acme--flow"
    os.symlink(os.path.join("..", "..", "mesh", "skills", "_clients", "acme", "flow"), str(skill))

    assert is_mesh_reflection(str(alias / ".claude" / "skills" / "acme--flow"), str(alias))
    assert is_mesh_reflection(str(skill), str(alias))
