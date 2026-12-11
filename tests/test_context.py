"""Tests for bin/_lib/context.py — regenerators for workspace files."""
import json
import os

from _lib.context import (
    regenerate_claude_context,
    regenerate_claude_local_settings,
    regenerate_claude_rules,
    regenerate_workspace_file,
)
from _marks import requires_symlink


def _write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


# ────────────────────────────────────────────────────────────────────────────
# regenerate_workspace_file
# ────────────────────────────────────────────────────────────────────────────


def test_regenerate_workspace_file_no_projects(tmp_path):
    root = str(tmp_path)
    regenerate_workspace_file(root)
    wsfile = os.path.join(root, "mAIcelium.code-workspace")
    assert os.path.isfile(wsfile)
    with open(wsfile, encoding="utf-8") as f:
        data = json.load(f)
    assert data == {
        "folders": [{"path": ".", "name": "mAIcelium"}],
        "settings": {},
    }
    # Verify indent=2 is preserved (look at raw text)
    with open(wsfile, encoding="utf-8") as f:
        raw = f.read()
    assert '  "folders"' in raw
    assert raw.endswith("\n")


def test_regenerate_workspace_file_preserves_settings(tmp_path):
    root = str(tmp_path)
    wsfile = os.path.join(root, "mAIcelium.code-workspace")
    with open(wsfile, "w", encoding="utf-8") as f:
        json.dump(
            {"folders": [{"path": "stale", "name": "old"}], "settings": {"theme": "dark"}},
            f,
        )
    regenerate_workspace_file(root)
    with open(wsfile, encoding="utf-8") as f:
        data = json.load(f)
    # Stale folders replaced, settings preserved
    assert data["folders"] == [{"path": ".", "name": "mAIcelium"}]
    assert data["settings"] == {"theme": "dark"}


@requires_symlink
def test_regenerate_workspace_file_with_projects(tmp_path):
    root = str(tmp_path)
    real_repo = tmp_path / "real_repo"
    real_repo.mkdir()
    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(real_repo), str(projects / "foo"))

    regenerate_workspace_file(root)
    wsfile = os.path.join(root, "mAIcelium.code-workspace")
    with open(wsfile, encoding="utf-8") as f:
        data = json.load(f)
    names = [f["name"] for f in data["folders"]]
    assert "mAIcelium" in names
    assert "foo" in names
    foo_entry = next(f for f in data["folders"] if f["name"] == "foo")
    assert foo_entry["path"] == os.path.realpath(str(real_repo))


def test_regenerate_workspace_file_corrupted_existing_resets(tmp_path):
    """If existing file is unreadable JSON, regenerate as fresh."""
    root = str(tmp_path)
    wsfile = os.path.join(root, "mAIcelium.code-workspace")
    with open(wsfile, "w", encoding="utf-8") as f:
        f.write("{ not valid json")
    regenerate_workspace_file(root)
    with open(wsfile, encoding="utf-8") as f:
        data = json.load(f)
    assert data["folders"] == [{"path": ".", "name": "mAIcelium"}]
    assert data["settings"] == {}


# ────────────────────────────────────────────────────────────────────────────
# regenerate_claude_local_settings
#
# Claude Code prompts in auto mode for a Write/Edit whose path is inside the
# working directory but resolves, through a symlink, outside it. Every mounted
# repo is such a symlink, so sync lists the mounts' real paths in
# permissions.additionalDirectories of .claude/settings.local.json.
# ────────────────────────────────────────────────────────────────────────────


def _local_settings(root):
    path = os.path.join(root, ".claude", "settings.local.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _mount(tmp_path, rel_link, target_name):
    """Create tmp_path/<target_name> and a symlink to it at ws/<rel_link>."""
    target = tmp_path / target_name
    target.mkdir()
    link = tmp_path / "ws" / rel_link
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(str(target), str(link))
    return os.path.realpath(str(target))


def _ws(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    return str(ws)


def test_local_settings_not_created_without_mounts(tmp_path):
    root = _ws(tmp_path)
    regenerate_claude_local_settings(root)
    assert not os.path.exists(os.path.join(root, ".claude", "settings.local.json"))


@requires_symlink
def test_local_settings_lists_project_real_path(tmp_path):
    root = _ws(tmp_path)
    real = _mount(tmp_path, "projects/foo", "repo_foo")
    regenerate_claude_local_settings(root)
    assert _local_settings(root) == {"permissions": {"additionalDirectories": [real]}}


@requires_symlink
def test_local_settings_lists_external_layer_and_mcp(tmp_path):
    root = _ws(tmp_path)
    layer = _mount(tmp_path, "mesh/layers/core", "layer_core")
    mcp = _mount(tmp_path, "mesh/mcp", "mcp_defs")
    regenerate_claude_local_settings(root)
    dirs = _local_settings(root)["permissions"]["additionalDirectories"]
    assert layer in dirs
    assert mcp in dirs


@requires_symlink
def test_local_settings_skips_mounts_inside_workspace(tmp_path):
    """A real layer folder inside the workspace is already a working directory."""
    root = _ws(tmp_path)
    os.makedirs(os.path.join(root, "mesh", "layers", "local"))
    real = _mount(tmp_path, "projects/foo", "repo_foo")
    regenerate_claude_local_settings(root)
    assert _local_settings(root)["permissions"]["additionalDirectories"] == [real]


@requires_symlink
def test_local_settings_never_lists_home(tmp_path, monkeypatch):
    """A mount pointing at $HOME (or anything holding it) is never listed,
    using the same filter as the write guard."""
    root = _ws(tmp_path)
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    os.makedirs(os.path.join(root, "projects"))
    os.symlink(str(fake_home), os.path.join(root, "projects", "evil"))
    regenerate_claude_local_settings(root)
    assert not os.path.exists(os.path.join(root, ".claude", "settings.local.json"))


@requires_symlink
def test_local_settings_preserves_user_keys_and_entries(tmp_path):
    root = _ws(tmp_path)
    real = _mount(tmp_path, "projects/foo", "repo_foo")
    _write(
        os.path.join(root, ".claude", "settings.local.json"),
        json.dumps(
            {
                "outputStyle": "Concise",
                "permissions": {
                    "allow": ["Bash(ls:*)"],
                    "additionalDirectories": ["/user/own/dir"],
                },
            }
        ),
    )
    regenerate_claude_local_settings(root)
    data = _local_settings(root)
    assert data["outputStyle"] == "Concise"
    assert data["permissions"]["allow"] == ["Bash(ls:*)"]
    assert data["permissions"]["additionalDirectories"] == ["/user/own/dir", real]


@requires_symlink
def test_local_settings_is_idempotent(tmp_path):
    root = _ws(tmp_path)
    real = _mount(tmp_path, "projects/foo", "repo_foo")
    regenerate_claude_local_settings(root)
    regenerate_claude_local_settings(root)
    assert _local_settings(root)["permissions"]["additionalDirectories"] == [real]


@requires_symlink
def test_local_settings_not_rewritten_when_unchanged(tmp_path):
    """The user's own formatting survives a sync that changes nothing."""
    root = _ws(tmp_path)
    real = _mount(tmp_path, "projects/foo", "repo_foo")
    regenerate_claude_local_settings(root)
    path = os.path.join(root, ".claude", "settings.local.json")
    custom = '{"permissions":{"additionalDirectories":[' + json.dumps(real) + ']}}'
    with open(path, "w", encoding="utf-8") as f:
        f.write(custom)
    regenerate_claude_local_settings(root)
    with open(path, encoding="utf-8") as f:
        assert f.read() == custom


@requires_symlink
def test_local_settings_drops_unmounted_entries_only(tmp_path):
    """After an unmount, sync removes the entry it added and keeps the user's."""
    root = _ws(tmp_path)
    real_foo = _mount(tmp_path, "projects/foo", "repo_foo")
    real_bar = _mount(tmp_path, "projects/bar", "repo_bar")
    _write(
        os.path.join(root, ".claude", "settings.local.json"),
        json.dumps({"permissions": {"additionalDirectories": ["/user/own/dir"]}}),
    )
    regenerate_claude_local_settings(root)
    os.unlink(os.path.join(root, "projects", "foo"))
    regenerate_claude_local_settings(root)
    dirs = _local_settings(root)["permissions"]["additionalDirectories"]
    assert dirs == ["/user/own/dir", real_bar]
    assert real_foo not in dirs


@requires_symlink
def test_local_settings_removes_empty_key_after_last_unmount(tmp_path):
    root = _ws(tmp_path)
    _mount(tmp_path, "projects/foo", "repo_foo")
    _write(
        os.path.join(root, ".claude", "settings.local.json"),
        json.dumps({"permissions": {"allow": ["Bash(ls:*)"]}}),
    )
    regenerate_claude_local_settings(root)
    os.unlink(os.path.join(root, "projects", "foo"))
    regenerate_claude_local_settings(root)
    assert _local_settings(root) == {"permissions": {"allow": ["Bash(ls:*)"]}}


@requires_symlink
def test_local_settings_leaves_unreadable_file_untouched(tmp_path, capsys):
    """A settings.local.json that is not valid JSON belongs to the user: sync
    warns and does not overwrite it."""
    root = _ws(tmp_path)
    _mount(tmp_path, "projects/foo", "repo_foo")
    path = os.path.join(root, ".claude", "settings.local.json")
    _write(path, "{ not valid json")
    regenerate_claude_local_settings(root)
    with open(path, encoding="utf-8") as f:
        assert f.read() == "{ not valid json"
    assert "settings.local.json" in capsys.readouterr().err


# ────────────────────────────────────────────────────────────────────────────
# regenerate_claude_context
# ────────────────────────────────────────────────────────────────────────────


def test_regenerate_claude_context_empty_workspace(tmp_path):
    root = str(tmp_path)
    regenerate_claude_context(root)
    outfile = os.path.join(root, ".claude", "projects-context.md")
    assert os.path.isfile(outfile)
    content = open(outfile, encoding="utf-8").read()
    assert "# mAIcelium Agent Context" in content
    assert "## Active Projects" in content
    assert "_No active projects._" in content


def test_projects_context_has_no_always_sections(tmp_path):
    """The always tier is delivered as .claude/rules/maicelium/ (#79), so the
    context file keeps only the on-demand project sections."""
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "test.mdc"), "# Test Rule body\nRULE_MARKER_A1\n")
    _write(
        os.path.join(root, "mesh", "rules", "_domains", "software", "coding.mdc"),
        "# Coding\nDOMAIN_MARKER_B2\n",
    )
    regenerate_claude_context(root)
    content = open(os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8").read()
    assert "## Workspace Rules" not in content
    assert "## Domain Rules" not in content
    assert "**always**" not in content
    assert "RULE_MARKER_A1" not in content
    assert "DOMAIN_MARKER_B2" not in content
    assert ".claude/rules/maicelium/" in content, "the file must say where the rules are"


# ────────────────────────────────────────────────────────────────────────────
# regenerate_claude_rules — the always tier as native Claude Code rules (#79)
# ────────────────────────────────────────────────────────────────────────────


def _rules_dir(root):
    return os.path.join(root, ".claude", "rules", "maicelium")


def _generated(root):
    """Return {file name: text} for every file in .claude/rules/maicelium/."""
    out = {}
    d = _rules_dir(root)
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        with open(os.path.join(d, name), "rb") as f:
            out[name] = f.read().decode("utf-8")
    return out


def test_claude_rules_native_rule_copied_without_frontmatter(tmp_path):
    root = str(tmp_path)
    _write(
        os.path.join(root, "mesh", "rules", "test.mdc"),
        "---\ndescription: A test rule\nalwaysApply: true\n---\n\n# Test Rule body\nThis is the body.\n",
    )
    regenerate_claude_rules(root)
    assert _generated(root) == {"test.md": "\n# Test Rule body\nThis is the body.\n"}


def test_claude_rules_rule_without_frontmatter_is_verbatim(tmp_path):
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "plain.mdc"), "# Plain rule\nNo frontmatter here.\n")
    regenerate_claude_rules(root)
    assert _generated(root) == {"plain.md": "# Plain rule\nNo frontmatter here.\n"}


def test_claude_rules_native_tier_ignores_always_apply(tmp_path):
    """Every mesh/rules/*.mdc is always-on for Claude, whatever its alwaysApply,
    as the Workspace Rules section was (regression guard: no gating)."""
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "x.mdc"), "---\nalwaysApply: false\n---\nFlat body here.\n")
    _write(os.path.join(root, "mesh", "rules", "zebra.mdc"), "zebra body\n")
    regenerate_claude_rules(root)
    assert _generated(root) == {"x.md": "Flat body here.\n", "zebra.md": "zebra body\n"}


def test_claude_rules_domain_rule_copied(tmp_path):
    """A _domains rule with no alwaysApply key is generated as domain--<d>--<r>.md."""
    root = str(tmp_path)
    _write(
        os.path.join(root, "mesh", "rules", "_domains", "software", "coding.mdc"),
        "---\ndescription: Coding standards\nauthor: tester\n---\n\n# Coding Standards\nAlways write tests.\n",
    )
    regenerate_claude_rules(root)
    assert _generated(root) == {
        "domain--software--coding.md": "\n# Coding Standards\nAlways write tests.\n",
    }


def test_claude_rules_domain_rule_opt_out_excluded(tmp_path):
    root = str(tmp_path)
    _write(
        os.path.join(root, "mesh", "rules", "_domains", "software", "coding.mdc"),
        "---\ndescription: Coding standards\nalwaysApply: false\n---\n\nAlways write tests.\n",
    )
    regenerate_claude_rules(root)
    assert _generated(root) == {}


def test_claude_rules_domain_rule_body_false_still_included(tmp_path):
    """The opt-out scans the frontmatter only, never the body."""
    root = str(tmp_path)
    body = (
        "---\ndescription: Tricky rule\n---\n\n"
        "This rule is always applied even if the body says:\n"
        "alwaysApply: false\n"
    )
    _write(os.path.join(root, "mesh", "rules", "_domains", "tricky", "trap.mdc"), body)
    regenerate_claude_rules(root)
    assert list(_generated(root)) == ["domain--tricky--trap.md"]


def test_claude_rules_never_include_client_rules(tmp_path):
    """Client rules stay in the project's on-demand section."""
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "_clients", "acme", "r.mdc"), "client body\n")
    _write(os.path.join(root, "mesh", "rules", "flat.mdc"), "flat\n")
    regenerate_claude_rules(root)
    assert list(_generated(root)) == ["flat.md"]


@requires_symlink
def test_claude_rules_symlinked_domain_rules_followed_and_deduplicated(tmp_path):
    """Production path: domain rules are symlinks into a layer. They are
    followed, copied as real files, an opt-out is honoured through the link,
    and two entries that resolve to the same file are generated once."""
    root = str(tmp_path)
    source = tmp_path / "layer" / "rules" / "r.mdc"
    _write(str(source), "---\nalwaysApply: true\n---\nLAYER_BODY_X9Z3W\n")
    for domain in ("alpha", "beta"):
        d = tmp_path / "mesh" / "rules" / "_domains" / domain
        d.mkdir(parents=True)
        os.symlink(str(source), str(d / "r.mdc"))
    opt_out = tmp_path / "layer" / "rules" / "off.mdc"
    _write(str(opt_out), "---\nalwaysApply: false\n---\nOFF\n")
    os.symlink(str(opt_out), str(tmp_path / "mesh" / "rules" / "_domains" / "alpha" / "off.mdc"))

    regenerate_claude_rules(root)
    assert _generated(root) == {"domain--alpha--r.md": "LAYER_BODY_X9Z3W\n"}
    assert not os.path.islink(os.path.join(_rules_dir(root), "domain--alpha--r.md"))


def test_claude_rules_writes_lf_bytes(tmp_path):
    """Content is written with LF newlines on every platform, so a later sync
    compares equal and never rewrites the file."""
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "a.mdc"), "line one\nline two\n")
    regenerate_claude_rules(root)
    with open(os.path.join(_rules_dir(root), "a.md"), "rb") as f:
        assert f.read() == b"line one\nline two\n"


def test_claude_rules_second_run_writes_nothing(tmp_path):
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "a.mdc"), "a\n")
    _write(os.path.join(root, "mesh", "rules", "_domains", "d", "r.mdc"), "r\n")
    first = regenerate_claude_rules(root)
    assert sorted(first) == [("write", "a.md"), ("write", "domain--d--r.md")]

    old = 1_000_000_000
    for name in _generated(root):
        os.utime(os.path.join(_rules_dir(root), name), (old, old))
    assert regenerate_claude_rules(root) == []
    for name in _generated(root):
        assert os.stat(os.path.join(_rules_dir(root), name)).st_mtime == old


def test_claude_rules_changed_source_rewrites_only_that_file(tmp_path):
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "a.mdc"), "a\n")
    _write(os.path.join(root, "mesh", "rules", "b.mdc"), "b\n")
    regenerate_claude_rules(root)
    _write(os.path.join(root, "mesh", "rules", "b.mdc"), "b changed\n")
    assert regenerate_claude_rules(root) == [("write", "b.md")]
    assert _generated(root)["b.md"] == "b changed\n"


def test_claude_rules_prune_stale_entries_only_inside_the_folder(tmp_path):
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "keep.mdc"), "keep\n")
    _write(os.path.join(_rules_dir(root), "gone.md"), "stale\n")
    _write(os.path.join(_rules_dir(root), "old", "nested.md"), "stale\n")
    own_rule = os.path.join(root, ".claude", "rules", "mine.md")
    _write(own_rule, "a rule the user tracks\n")

    changes = regenerate_claude_rules(root)
    assert sorted(changes) == [("remove", "gone.md"), ("remove", "old"), ("write", "keep.md")]
    assert _generated(root) == {"keep.md": "keep\n"}
    assert open(own_rule, encoding="utf-8").read() == "a rule the user tracks\n"


def test_claude_rules_no_rules_leaves_an_empty_folder(tmp_path):
    root = str(tmp_path)
    assert regenerate_claude_rules(root) == []
    assert os.path.isdir(_rules_dir(root))
    assert _generated(root) == {}


def test_claude_rules_tolerate_a_file_removed_by_a_concurrent_sync(tmp_path, monkeypatch):
    """Two sessions can start together and prune the same stale file: the one
    that finds it already gone must carry on, not crash the sync."""
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "keep.mdc"), "keep\n")
    os.makedirs(_rules_dir(root))
    real_listdir = os.listdir

    def listdir_with_a_vanished_entry(path):
        names = real_listdir(path)
        if os.path.normcase(str(path)) == os.path.normcase(_rules_dir(root)):
            names = names + ["already-removed.md"]
        return names

    monkeypatch.setattr(os, "listdir", listdir_with_a_vanished_entry)
    assert regenerate_claude_rules(root) == [("write", "keep.md")]


def test_claude_rules_leave_another_syncs_temp_file_alone(tmp_path):
    """A concurrent sync's in-flight temp file is not pruned, or its atomic
    replace would fail."""
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "keep.mdc"), "keep\n")
    in_flight = os.path.join(_rules_dir(root), ".tmp-abc123.part")
    _write(in_flight, "partial\n")
    assert regenerate_claude_rules(root) == [("write", "keep.md")]
    assert os.path.exists(in_flight)


@requires_symlink
def test_claude_rules_refuse_a_symlinked_folder(tmp_path, capsys):
    """If the folder is a symlink, pruning it would delete files elsewhere."""
    root = tmp_path / "ws"
    _write(str(root / "mesh" / "rules" / "a.mdc"), "a\n")
    elsewhere = tmp_path / "elsewhere"
    _write(str(elsewhere / "precious.md"), "do not delete\n")
    (root / ".claude" / "rules").mkdir(parents=True)
    os.symlink(str(elsewhere), str(root / ".claude" / "rules" / "maicelium"))

    assert regenerate_claude_rules(str(root)) == []
    assert sorted(os.listdir(str(elsewhere))) == ["precious.md"]
    assert "maicelium" in capsys.readouterr().err


def test_claude_rules_refuse_a_file_in_place_of_the_folder(tmp_path, capsys):
    root = str(tmp_path)
    _write(os.path.join(root, "mesh", "rules", "a.mdc"), "a\n")
    _write(_rules_dir(root), "not a folder\n")
    assert regenerate_claude_rules(root) == []
    assert open(_rules_dir(root), encoding="utf-8").read() == "not a folder\n"
    assert "maicelium" in capsys.readouterr().err


@requires_symlink
def test_regenerate_claude_context_project_with_rules_and_skills(tmp_path):
    """A project symlink whose target has rules and skills must be inlined.

    The SKILL.md here carries NO frontmatter, so Claude Code cannot register it
    under .claude/skills/ — which is exactly why its body must still be inlined.
    See test_registrable_skill_is_indexed_not_inlined for the other branch.
    """
    root = str(tmp_path)
    # Real repo with .cursor/rules/*.md and .cursor/skills/<name>/SKILL.md
    repo = tmp_path / "myrepo"
    repo.mkdir()
    _write(str(repo / ".cursor" / "rules" / "r1.md"), "---\nfoo: bar\n---\nrule one body\n")
    _write(str(repo / ".cursor" / "skills" / "s1" / "SKILL.md"), "skill one body\n")
    _write(str(repo / ".cursor" / "plans" / "p.md"), "plan\n")

    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "myproj"))

    regenerate_claude_context(root)
    content = open(os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8").read()
    assert "### myproj" in content
    assert "#### Rules" in content
    assert "##### r1.md" in content
    assert "rule one body" in content
    assert "foo: bar" not in content  # frontmatter stripped
    assert "#### Skills" in content
    assert "##### s1" in content
    assert "skill one body" in content
    assert "#### Project Data (accessible via symlink)" in content
    assert "`projects/myproj/.cursor/plans/`" in content


@requires_symlink
def test_regenerate_claude_context_no_inline_project(tmp_path):
    """A project listed with context_inline:false gets a placeholder line only."""
    root = str(tmp_path)
    _write(
        os.path.join(root, "WORKSPACE.md"),
        "projects:\n"
        "  - name: framework\n"
        "    path: /abs/framework\n"
        "    context_inline: false\n",
    )
    repo = tmp_path / "framework_repo"
    repo.mkdir()
    _write(str(repo / ".cursor" / "rules" / "r.md"), "should not appear\n")
    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "framework"))

    regenerate_claude_context(root)
    content = open(os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8").read()
    assert "### framework" in content
    assert "Framework repo" in content
    assert "should not appear" not in content


@requires_symlink
def test_regenerate_claude_context_project_no_rules_no_skills(tmp_path):
    """If a project has no rules and no skills, emit the empty marker."""
    root = str(tmp_path)
    repo = tmp_path / "empty_repo"
    repo.mkdir()
    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "empty"))

    regenerate_claude_context(root)
    content = open(os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8").read()
    assert "### empty" in content
    assert "_No rules or skills found for this project._" in content


@requires_symlink
def test_regenerate_claude_context_layer_rules(tmp_path):
    """A mesh layer whose client matches the project name contributes rules.

    The layer SKILL.md has no frontmatter, so it falls back to being inlined
    rather than indexed (it cannot register natively).
    """
    root = str(tmp_path)
    layer = tmp_path / "client_layer"
    layer.mkdir()
    _write(str(layer / "rules" / "layer-rule.md"), "layer rule body\n")
    _write(str(layer / "skills" / "layer-skill" / "SKILL.md"), "layer skill body\n")

    _write(
        os.path.join(root, "WORKSPACE.md"),
        "mesh_layers:\n"
        f"  - name: client_layer\n"
        f"    path: {layer}\n"
        f"    client: clientproj\n",
    )

    repo = tmp_path / "client_repo"
    repo.mkdir()
    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "clientproj"))

    regenerate_claude_context(root)
    content = open(os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8").read()
    assert "### clientproj" in content
    assert "##### layer-rule.md" in content
    assert "layer rule body" in content
    assert "##### layer-skill" in content
    assert "layer skill body" in content


@requires_symlink
def test_no_inline_avoids_duplicate_layer_content(tmp_path):
    """A project with context_inline:false must not have its body inlined twice.

    This is the dedup regression test for KI-001: when a project is also
    covered by a mesh layer, flagging it context_inline:false prevents the
    layer content from appearing twice in the generated file.
    """
    root = str(tmp_path)

    # Build a large unique body that would be easy to spot if duplicated
    unique_marker = "UNIQUE_LAYER_CONTENT_XK7Q2P"
    large_body = "\n".join([f"# Layer rule line {i}: {unique_marker}" for i in range(200)])

    # Create a mesh layer with this body
    layer = tmp_path / "client_layer_dedup"
    layer.mkdir()
    _write(str(layer / "rules" / "layer-rule.md"), large_body + "\n")

    # WORKSPACE.md: project is flagged context_inline:false and has a layer
    _write(
        os.path.join(root, "WORKSPACE.md"),
        "projects:\n"
        "  - name: bigproj\n"
        "    path: /abs/bigproj\n"
        "    context_inline: false\n"
        "mesh_layers:\n"
        f"  - name: client_layer_dedup\n"
        f"    path: {layer}\n"
        f"    client: bigproj\n",
    )

    # Create a real repo symlink so the project is discovered
    repo = tmp_path / "bigproj_repo"
    repo.mkdir()
    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "bigproj"))

    regenerate_claude_context(root)
    content = open(os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8").read()

    # Project heading must appear
    assert "### bigproj" in content

    # The no-inline placeholder must appear
    assert "Framework repo" in content

    # The large layer body must NOT be inlined (context_inline:false suppresses it)
    assert unique_marker not in content, (
        "Layer content must not be inlined when context_inline:false is set — "
        "this prevents duplication when a project is also covered by a mesh layer"
    )


# ────────────────────────────────────────────────────────────────────────────
# Skill inlining vs native registration under .claude/skills/
# ────────────────────────────────────────────────────────────────────────────

_VALID_SKILL = (
    "---\n"
    "name: jira-workflow\n"
    "description: How to work a Jira ticket end to end\n"
    "---\n"
    "SECRET_BODY_MARKER\n"
)


@requires_symlink
def test_registrable_skill_is_indexed_not_inlined(tmp_path):
    """A skill with `name` + `description` frontmatter registers natively under
    .claude/skills/, so its body must NOT be duplicated into the context file.

    This is the KI-001 duplication class: inlining a body that Claude Code
    already loads on demand is what pushed projects-context.md to 204KB.
    """
    root = str(tmp_path)
    repo = tmp_path / "myrepo"
    repo.mkdir()
    _write(str(repo / ".cursor" / "skills" / "jira-workflow" / "SKILL.md"), _VALID_SKILL)

    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "myproj"))

    regenerate_claude_context(root)
    content = open(
        os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8"
    ).read()

    assert "#### Skills" in content
    # Indexed under the name sync_symlinks.py actually creates.
    assert "`myproj--jira-workflow`" in content
    assert ".claude/skills/" in content
    # The body is NOT duplicated.
    assert "SECRET_BODY_MARKER" not in content, (
        "body of a natively-registered skill was inlined — duplication (KI-001)"
    )
    # It must not be presented as an unregistrable fallback either.
    assert "##### jira-workflow" not in content


@requires_symlink
def test_unregistrable_skill_is_still_inlined(tmp_path):
    """A skill Claude Code cannot register must keep its body inlined, otherwise
    dropping it would make the skill invisible instead of merely duplicated."""
    root = str(tmp_path)
    repo = tmp_path / "myrepo"
    repo.mkdir()
    # description present, name missing -> not registrable
    _write(
        str(repo / ".cursor" / "skills" / "half-baked" / "SKILL.md"),
        "---\ndescription: no name key here\n---\nHALF_BAKED_BODY\n",
    )
    # no frontmatter at all -> not registrable
    _write(
        str(repo / ".cursor" / "skills" / "bare" / "SKILL.md"),
        "BARE_BODY\n",
    )

    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "myproj"))

    regenerate_claude_context(root)
    content = open(
        os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8"
    ).read()

    assert "##### half-baked" in content
    assert "HALF_BAKED_BODY" in content
    assert "##### bare" in content
    assert "BARE_BODY" in content
    # Frontmatter is still stripped from what does get inlined.
    assert "description: no name key here" not in content


@requires_symlink
def test_mixed_skills_index_and_inline_coexist(tmp_path):
    """Registrable and unregistrable skills in the same project are handled
    independently: one indexed, the other inlined."""
    root = str(tmp_path)
    repo = tmp_path / "myrepo"
    repo.mkdir()
    _write(str(repo / ".cursor" / "skills" / "jira-workflow" / "SKILL.md"), _VALID_SKILL)
    _write(str(repo / ".cursor" / "skills" / "bare" / "SKILL.md"), "BARE_BODY\n")

    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "myproj"))

    regenerate_claude_context(root)
    content = open(
        os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8"
    ).read()

    assert "`myproj--jira-workflow`" in content
    assert "SECRET_BODY_MARKER" not in content
    assert "##### bare" in content
    assert "BARE_BODY" in content
    # Both counted as skills, so the empty marker must not fire.
    assert "_No rules or skills found for this project._" not in content


@requires_symlink
def test_duplicate_skill_name_across_subdirs_indexed_once(tmp_path):
    """The same skill name in `skills/` and `skills-cursor/` yields ONE index
    entry — the reflection creates a single symlink, first source wins."""
    root = str(tmp_path)
    repo = tmp_path / "myrepo"
    repo.mkdir()
    _write(str(repo / ".cursor" / "skills" / "dup" / "SKILL.md"),
           "---\nname: dup\ndescription: first\n---\nbody\n")
    _write(str(repo / ".cursor" / "skills-cursor" / "dup" / "SKILL.md"),
           "---\nname: dup\ndescription: second\n---\nbody\n")

    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "myproj"))

    regenerate_claude_context(root)
    content = open(
        os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8"
    ).read()

    assert content.count("`myproj--dup`") == 1, (
        "duplicate skill name produced more than one index entry"
    )


@requires_symlink
def test_layer_registrable_skill_is_indexed_not_inlined(tmp_path):
    """Same rule for mesh-layer client skills: reflected into
    mesh/skills/_clients/<client>/ then .claude/skills/<client>--<skill>, so the
    body is not inlined. This is the acme-style case."""
    root = str(tmp_path)
    layer = tmp_path / "client_layer"
    layer.mkdir()
    _write(str(layer / "skills" / "jira-workflow" / "SKILL.md"), _VALID_SKILL)
    _write(str(layer / "rules" / "layer-rule.md"), "layer rule body\n")

    _write(
        os.path.join(root, "WORKSPACE.md"),
        "mesh_layers:\n"
        "  - name: client_layer\n"
        f"    path: {layer}\n"
        "    client: acme\n",
    )

    repo = tmp_path / "client_repo"
    repo.mkdir()
    projects = tmp_path / "projects"
    projects.mkdir()
    os.symlink(str(repo), str(projects / "acme"))

    regenerate_claude_context(root)
    content = open(
        os.path.join(root, ".claude", "projects-context.md"), encoding="utf-8"
    ).read()

    assert "`acme--jira-workflow`" in content
    assert "SECRET_BODY_MARKER" not in content
    # Rules are unaffected — they are still inlined in full.
    assert "layer rule body" in content


def test_is_natively_registrable_scans_frontmatter_only(tmp_path):
    """Body prose containing `name:`/`description:` must not fake a frontmatter."""
    from _lib.context import _is_natively_registrable

    assert _is_natively_registrable(
        "---\nname: x\ndescription: y\n---\nbody\n"
    )
    # Order-independent and tolerant of extra keys.
    assert _is_natively_registrable(
        "---\nallowed-tools: Read\ndescription: y\nname: x\n---\nbody\n"
    )
    # No frontmatter at all — the keys only appear in the body.
    assert not _is_natively_registrable("name: x\ndescription: y\n")
    assert not _is_natively_registrable(
        "---\nfoo: bar\n---\nname: x\ndescription: y\n"
    )
    # Missing one of the two required keys.
    assert not _is_natively_registrable("---\nname: x\n---\nbody\n")
    assert not _is_natively_registrable("---\ndescription: y\n---\nbody\n")
    assert not _is_natively_registrable("")
