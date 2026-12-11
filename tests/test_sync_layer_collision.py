"""Tests for layer collisions in sync (issue #73).

When two registered layers ship the same reflected name, the layer registered
FIRST in `mesh_layers:` must win on every sync, and sync must say so. Before the
fix, every layer was planned against the pre-execution disk state, so the
winner alternated: the first layer relinked the reflection to itself, the
second saw "already mine" and did nothing, and the next sync swapped them back.
"""
import io
import os
import sys
from contextlib import redirect_stdout

import pytest

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import sync_symlinks  # noqa: E402

from _marks import requires_symlink  # noqa: E402
from test_sync_layer_reflection import (  # noqa: E402
    _bootstrap_workspace,
    _patch_root,
    _symlink_snapshot,
    _write,
)


# Each case: (path inside the layer, reflection path inside the workspace).
# Both layers use the same client, so flat client content collides too.
CASES = {
    "common-skill": ("skills/_common/planning", "mesh/skills/_common/planning"),
    "domain-skill": ("skills/_domains/devops", "mesh/skills/_domains/devops"),
    "domain-rule": ("rules/_domains/software/x.mdc", "mesh/rules/_domains/software/x.mdc"),
    "client-skill": ("skills/runbook", "mesh/skills/_clients/shared/runbook"),
    "client-rule": ("rules/flat.mdc", "mesh/rules/_clients/shared/flat.mdc"),
}


def _make_layer(tmp_path, name, layer_rel):
    """Create a layer that ships `layer_rel`, with content naming the layer."""
    layer = tmp_path / name
    target = layer / layer_rel
    if layer_rel.endswith(".mdc"):
        _write(str(target), f"# from {name}\n")
    else:
        _write(str(target / "SKILL.md"), f"# from {name}\n")
    return layer


def _register(ws, layers):
    """Write WORKSPACE.md registering `layers` in the given order."""
    body = "mesh_layers:\n"
    for layer in layers:
        body += (
            f"  - name: {layer.name}\n"
            f"    path: {layer}\n"
            "    client: shared\n"
        )
    _write(str(ws / "WORKSPACE.md"), body)


def _sync():
    """Run one full sync and return its stdout."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = sync_symlinks.main([])
    out = buf.getvalue()
    assert rc == 0, f"sync failed:\n{out}"
    return out


def _resolves_into(path, layer, layer_rel):
    return os.path.realpath(str(path)) == os.path.realpath(str(layer / layer_rel))


def _setup(tmp_path, monkeypatch, case):
    layer_rel, ws_rel = CASES[case]
    ws = _bootstrap_workspace(tmp_path)
    alpha = _make_layer(tmp_path, "alpha", layer_rel)
    beta = _make_layer(tmp_path, "beta", layer_rel)
    _patch_root(monkeypatch, ws)
    return ws, alpha, beta, layer_rel, ws / ws_rel


@requires_symlink
@pytest.mark.parametrize("case", sorted(CASES))
def test_first_registered_layer_wins_on_every_sync(tmp_path, monkeypatch, case):
    ws, alpha, beta, layer_rel, reflection = _setup(tmp_path, monkeypatch, case)
    _register(ws, [alpha, beta])

    snapshots = []
    for n in (1, 2, 3):
        _sync()
        assert _resolves_into(reflection, alpha, layer_rel), (
            f"sync {n}: {reflection} resolves to {os.path.realpath(str(reflection))}, "
            f"expected the first registered layer 'alpha'"
        )
        snapshots.append(_symlink_snapshot(ws))
    assert snapshots[1] == snapshots[2], "sync 3 changed links that sync 2 had set"


@requires_symlink
def test_collision_is_reported_once_per_sync(tmp_path, monkeypatch):
    ws, alpha, beta, _, _ = _setup(tmp_path, monkeypatch, "common-skill")
    _register(ws, [alpha, beta])

    for n in (1, 2):
        out = _sync()
        lines = [ln for ln in out.splitlines() if "collision" in ln.lower()]
        assert len(lines) == 1, f"sync {n}: expected one collision line, got:\n{out}"
        line = lines[0]
        assert "'alpha'" in line and "'beta'" in line, line
        assert "mesh/skills/_common/planning" in line, line
        assert str(ws) not in line, f"path should be workspace-relative: {line}"


@requires_symlink
def test_registration_order_decides_the_winner(tmp_path, monkeypatch):
    ws, alpha, beta, layer_rel, reflection = _setup(tmp_path, monkeypatch, "domain-rule")

    _register(ws, [beta, alpha])
    _sync()
    assert _resolves_into(reflection, beta, layer_rel), "beta is registered first"

    _register(ws, [alpha, beta])
    _sync()
    assert _resolves_into(reflection, alpha, layer_rel), (
        "after reordering, the next sync must switch to the new first layer"
    )


@requires_symlink
def test_reflection_left_on_the_second_layer_is_corrected(tmp_path, monkeypatch):
    ws, alpha, beta, layer_rel, reflection = _setup(tmp_path, monkeypatch, "common-skill")
    _register(ws, [alpha, beta])
    _sync()

    # Simulate the old flip-flop state: the reflection points at the loser.
    os.unlink(str(reflection))
    sync_symlinks.create_relative_link(
        str(ws / "mesh" / "layers" / "beta" / layer_rel), str(reflection),
        target_is_directory=True,
    )
    assert _resolves_into(reflection, beta, layer_rel)

    _sync()
    assert _resolves_into(reflection, alpha, layer_rel)


@requires_symlink
def test_missing_layer_claims_nothing(tmp_path, monkeypatch):
    """Regression guard: a registered layer whose path is gone must not win."""
    ws, alpha, beta, layer_rel, reflection = _setup(tmp_path, monkeypatch, "common-skill")
    ghost = tmp_path / "ghost"  # registered, never created
    _register(ws, [ghost, beta])

    out = _sync()
    assert _resolves_into(reflection, beta, layer_rel)
    assert "collision" not in out.lower(), out
