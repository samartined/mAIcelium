"""`add_project.py --code-only` is remembered and survives the sync (#75).

The choice is stored as `code_only: true` in the project's WORKSPACE.md entry.
The sync then reflects none of the project's own rules or skills, removes the
import links an earlier import left (not the reflections of a same-named
layer), and `.claude/projects-context.md` carries a one-line note instead of
the project's rules and skills.
"""
import io
import os
import shutil
import sys
from contextlib import redirect_stdout

import pytest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BIN_DIR = os.path.join(_REPO_ROOT, "bin")
if _BIN_DIR not in sys.path:
    sys.path.insert(0, _BIN_DIR)

import add_project  # noqa: E402
import remove_project  # noqa: E402
import set_project_flag  # noqa: E402
import sync_symlinks  # noqa: E402

from _marks import requires_symlink  # noqa: E402

_IMPORT_DIRS = (
    (".cursor", "rules"),
    (".cursor", "skills-cursor"),
    (".claude", "skills"),
)


@pytest.fixture
def ws(tmp_path, monkeypatch):
    root = tmp_path / "ws"
    (root / "projects").mkdir(parents=True)
    (root / "mesh").mkdir()
    shutil.copy(os.path.join(_REPO_ROOT, "mesh", "conventions.json"),
                str(root / "mesh" / "conventions.json"))
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("MAICELIUM_ROOT", str(root))
    monkeypatch.delenv("MAICELIUM_CALLER_CWD", raising=False)
    return root


def _repo(base, name):
    """A project repo with one rule, one skill and one data folder."""
    repo = base / name
    (repo / ".cursor" / "rules").mkdir(parents=True)
    (repo / ".cursor" / "rules" / "r.mdc").write_text(f"# {name} project rule body\n")
    (repo / ".cursor" / "skills" / "sk").mkdir(parents=True)
    (repo / ".cursor" / "skills" / "sk" / "SKILL.md").write_text(
        f"---\nname: sk\ndescription: {name} project skill\n---\nbody\n")
    (repo / ".cursor" / "plans").mkdir()
    return repo


def _run(fn, argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = fn(argv)
    assert rc == 0, buf.getvalue()


def _add(*args):
    _run(add_project.main, ["add_project.py", *args])


def _sync(root):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = sync_symlinks.main([], root=str(root))
    assert rc == 0, buf.getvalue()


def _set_flag(name, value):
    _run(set_project_flag.main, ["set_project_flag.py", name, "code_only", value])


def _import_links(root, name):
    """`<name>--*` links in the three import folders that are not mesh reflections."""
    from _lib.symlinks import is_mesh_reflection

    found = set()
    for parts in _IMPORT_DIRS:
        d = os.path.join(str(root), *parts)
        if not os.path.isdir(d):
            continue
        for entry in os.listdir(d):
            full = os.path.join(d, entry)
            if entry.startswith(f"{name}--") and os.path.islink(full) \
                    and not is_mesh_reflection(full, str(root)):
                found.add("/".join(parts) + "/" + entry)
    return found


def _context(root):
    return (root / ".claude" / "projects-context.md").read_text(encoding="utf-8")


def _section(context, name):
    start = context.index(f"### {name}\n")
    nxt = context.find("\n### ", start + 1)
    return context[start:] if nxt == -1 else context[start:nxt]


def _client_layer(base, name):
    layer = base / f"{name}-layer"
    (layer / "skills" / "jira-flow").mkdir(parents=True)
    (layer / "skills" / "jira-flow" / "SKILL.md").write_text(
        "---\nname: jira-flow\ndescription: layer skill\n---\nbody\n")
    (layer / "rules").mkdir()
    (layer / "rules" / "conv.mdc").write_text("# layer rule body\n")
    return layer


def _register_layer(root, name, path):
    (root / "WORKSPACE.md").write_text(
        f"# Active workspace\n\nmesh_layers:\n- name: {name}\n  path: {path}\n  client: {name}\n",
        encoding="utf-8")


_EXPECTED_IMPORTS = {
    ".cursor/rules/{n}--r.mdc",
    ".cursor/skills-cursor/{n}--sk",
    ".claude/skills/{n}--sk",
}


def _expected(name):
    return {e.format(n=name) for e in _EXPECTED_IMPORTS}


@requires_symlink
def test_code_only_survives_the_sync(ws, tmp_path):
    _add("--code-only", "lean", str(_repo(tmp_path, "lean-repo")))
    _add("full", str(_repo(tmp_path, "full-repo")))

    content = (ws / "WORKSPACE.md").read_text(encoding="utf-8")
    block = content[content.index("- name: lean"):content.index("- name: full")]
    assert "code_only: true" in block, content

    _sync(ws)

    assert _import_links(ws, "lean") == set(), "code-only project imported by the sync"
    assert _import_links(ws, "full") == _expected("full")
    # The project itself stays mounted, with its data links.
    assert (ws / "projects" / "lean").is_symlink()
    assert (ws / ".agents" / "projects" / "lean" / "plans").is_symlink()


@requires_symlink
def test_set_flag_true_removes_imports_and_keeps_layer_reflections(ws, tmp_path):
    _register_layer(ws, "acme", _client_layer(tmp_path, "acme"))
    _add("acme", str(_repo(tmp_path, "acme-repo")))
    _sync(ws)
    assert _import_links(ws, "acme") == _expected("acme")

    _set_flag("acme", "true")
    _sync(ws)

    assert _import_links(ws, "acme") == set()
    for parts in ((".cursor", "skills-cursor"), (".claude", "skills"), (".agents", "skills")):
        assert os.path.islink(os.path.join(str(ws), *parts, "acme--jira-flow")), parts
    for parts in ((".cursor", "rules"), (".agents", "rules")):
        assert os.path.islink(os.path.join(str(ws), *parts, "acme--conv.mdc")), parts


@requires_symlink
def test_set_flag_false_restores_imports(ws, tmp_path):
    _add("--code-only", "lean", str(_repo(tmp_path, "lean-repo")))
    _sync(ws)
    assert _import_links(ws, "lean") == set()

    _set_flag("lean", "false")
    _sync(ws)

    assert _import_links(ws, "lean") == _expected("lean")


@requires_symlink
def test_context_notes_code_only_and_keeps_same_named_layer(ws, tmp_path):
    _register_layer(ws, "acme", _client_layer(tmp_path, "acme"))
    _add("--code-only", "acme", str(_repo(tmp_path, "acme-repo")))
    _sync(ws)

    section = _section(_context(ws), "acme")
    assert "code-only" in section.lower(), section
    assert "acme-repo project rule body" not in section
    assert "acme--sk" not in section
    assert "layer rule body" in section, "the same-named layer's rules were dropped"
    assert "acme--jira-flow" in section, "the same-named layer's skills were dropped"


@requires_symlink
def test_readding_without_the_flag_imports_normally(ws, tmp_path):
    repo = _repo(tmp_path, "lean-repo")
    _add("--code-only", "lean", str(repo))
    _sync(ws)
    _run(remove_project.main, ["remove_project.py", "lean"])

    _add("lean", str(repo))
    _sync(ws)

    assert "code_only" not in (ws / "WORKSPACE.md").read_text(encoding="utf-8")
    assert _import_links(ws, "lean") == _expected("lean")
    assert "lean-repo project rule body" in _section(_context(ws), "lean")


@requires_symlink
def test_code_only_keeps_layer_skill_of_the_same_flat_name_in_one_sync(ws, tmp_path):
    """Layer `acme` ships skill `sk`, project `acme` too: both are `acme--sk`.

    The import link the project left is replaced by the layer's reflection in
    the same run that applies `code_only: true`, not deleted with it.
    """
    layer = _client_layer(tmp_path, "acme")
    (layer / "skills" / "sk").mkdir()
    (layer / "skills" / "sk" / "SKILL.md").write_text(
        "---\nname: sk\ndescription: layer sk\n---\nbody\n")
    _register_layer(ws, "acme", layer)
    _add("acme", str(_repo(tmp_path, "acme-repo")))
    # The project's import holds the flat name before the flag is set.
    from _lib.symlinks import is_mesh_reflection
    claude_sk = os.path.join(str(ws), ".claude", "skills", "acme--sk")
    assert os.path.islink(claude_sk) and not is_mesh_reflection(claude_sk, str(ws))

    _set_flag("acme", "true")
    _sync(ws)

    for parts in ((".cursor", "skills-cursor"), (".claude", "skills"), (".agents", "skills")):
        link = os.path.join(str(ws), *parts, "acme--sk")
        assert os.path.islink(link), f"{parts}: layer skill lost"
        assert is_mesh_reflection(link, str(ws)), parts
