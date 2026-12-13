"""`mai kit update <repo>`: bring a skills repo's engine up to the kit's.

Why this file exists: every skills repo carries its own copy of the engine, and its owner
must be able to take the kit's improvements without losing anything of theirs. The
upgrade replaces the engine files and the engine's hook wiring only. It never touches
skills, rules, the repo's own hooks or its identity, it stops when an engine file was
edited in the repo, and it refuses to leave a wired hook that nothing declares, because
the dispatcher would silently stop running it.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

from _lib.layer_kit import generator


@pytest.fixture
def repo(tmp_path):
    destination = str(tmp_path / "acme-skills")
    generator.create(destination, name="acme-skills", owner="Ada")
    os.makedirs(os.path.join(destination, "skills/_common/mine"))
    with open(os.path.join(destination, "skills/_common/mine/SKILL.md"), "w") as handle:
        handle.write("---\nname: mine\ndescription: d\n---\nbody\n")
    hooks_dir = os.path.join(destination, "claude/hooks")
    for name in ("guard.py", "test_guard.py"):
        with open(os.path.join(hooks_dir, name), "w") as handle:
            handle.write("pass\n")
    registry = json.load(open(os.path.join(hooks_dir, "registry.json")))
    registry["guard"] = {"script": "guard.py", "test": "test_guard.py", "skills": ["_common/mine"],
                         "needs": [], "origin": "repo"}
    json.dump(registry, open(os.path.join(hooks_dir, "registry.json"), "w"))
    wiring = json.load(open(os.path.join(hooks_dir, "hooks.json")))
    wiring["hooks"]["PreToolUse"] = [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/run.py" guard', "timeout": 10}]}]
    json.dump(wiring, open(os.path.join(hooks_dir, "hooks.json"), "w"))
    return destination


@pytest.fixture
def newer_kit(tmp_path, monkeypatch):
    """A later kit: one engine file changed, one added, one removed."""
    engine = str(tmp_path / "kit-engine")
    shutil.copytree(generator.ENGINE, engine, ignore=shutil.ignore_patterns("__pycache__"))
    with open(os.path.join(engine, "maintenance.py"), "a") as handle:
        handle.write("\n# newer\n")
    with open(os.path.join(engine, "added.py"), "w") as handle:
        handle.write("# new engine file\n")
    os.remove(os.path.join(engine, "tests", "test_identity.py"))
    monkeypatch.setattr(generator, "ENGINE", engine)
    return engine


def read(repo, relative):
    with open(os.path.join(repo, relative), encoding="utf-8") as handle:
        return handle.read()


def test_replaces_adds_and_removes_engine_files(repo, newer_kit):
    report = generator.upgrade(repo)
    assert read(repo, "claude/maintenance.py").endswith("# newer\n")
    assert os.path.isfile(os.path.join(repo, "claude/added.py"))
    assert not os.path.exists(os.path.join(repo, "claude/tests/test_identity.py"))
    assert (report["updated"], report["added"], report["removed"]) == (
        ["maintenance.py"], ["added.py"], ["tests/test_identity.py"])
    recorded = json.loads(read(repo, "claude/engine.json"))["files"]
    assert "added.py" in recorded and "tests/test_identity.py" not in recorded


def test_leaves_the_owners_files_alone(repo, newer_kit):
    before = {relative: read(repo, relative) for relative in (
        "skills/_common/mine/SKILL.md", "claude/.claude-plugin/plugin.json", "claude/global.json",
        "claude/hard-rules.md", "README.md", "AGENTS.md", "claude/hooks/guard.py")}
    generator.upgrade(repo)
    assert {relative: read(repo, relative) for relative in before} == before
    registry = json.loads(read(repo, "claude/hooks/registry.json"))
    assert registry["guard"]["origin"] == "repo"
    assert "guard" in read(repo, "claude/hooks/hooks.json")


def test_an_engine_file_edited_in_the_repo_stops_the_upgrade(repo, newer_kit):
    with open(os.path.join(repo, "claude/doctor.py"), "a") as handle:
        handle.write("# local tweak\n")
    with pytest.raises(generator.LayerError) as refusal:
        generator.upgrade(repo)
    assert "doctor.py" in str(refusal.value)
    assert not read(repo, "claude/maintenance.py").endswith("# newer\n")
    generator.upgrade(repo, force=True)
    assert "# local tweak" not in read(repo, "claude/doctor.py")


def test_a_repo_without_an_engine_record_needs_force(repo, newer_kit):
    os.remove(os.path.join(repo, "claude/engine.json"))
    with pytest.raises(generator.LayerError):
        generator.upgrade(repo)
    generator.upgrade(repo, force=True)
    assert os.path.isfile(os.path.join(repo, "claude/engine.json"))


def test_a_wired_hook_that_nothing_declares_stops_the_upgrade(repo, newer_kit):
    registry = json.loads(read(repo, "claude/hooks/registry.json"))
    del registry["guard"]
    json.dump(registry, open(os.path.join(repo, "claude/hooks/registry.json"), "w"))
    with pytest.raises(generator.LayerError) as refusal:
        generator.upgrade(repo, force=True)
    assert "guard" in str(refusal.value)


NOTHING_CHANGED = {"updated": [], "added": [], "removed": [], "rewritten": [], "unrecognised": []}
OLD_FORM = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/run.py" %s'
NEW_FORM = 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" "${CLAUDE_PLUGIN_ROOT}/hooks/run.py" %s'


def commands(repo):
    """Every hook command in the repo's hooks.json, in file order."""
    wiring = json.loads(read(repo, "claude/hooks/hooks.json"))
    return [hook["command"] for groups in wiring["hooks"].values() for group in groups for hook in group["hooks"]]


def test_an_up_to_date_repo_changes_nothing(repo):
    # The fixture's own hook still uses the form before #89, so the first run rewrites it.
    generator.upgrade(repo)
    assert generator.upgrade(repo) == NOTHING_CHANGED


def test_hook_commands_from_before_the_launcher_are_rewritten_to_it(repo):
    """A layer made before #89 calls bare python3, the Windows Store stub on Windows."""
    wiring = json.loads(read(repo, "claude/hooks/hooks.json"))
    wiring["hooks"]["SessionStart"][0]["hooks"][0]["command"] = OLD_FORM % "session-start"
    with open(os.path.join(repo, "claude/hooks/hooks.json"), "w") as handle:
        json.dump(wiring, handle)
    report = generator.upgrade(repo)
    # The repo's own hook is rewritten; the engine's session-start is replaced by the
    # kit's wiring, so it ends up in the new form without being a rewrite.
    assert report["rewritten"] == ["guard"]
    assert sorted(commands(repo)) == sorted([NEW_FORM % "guard", NEW_FORM % "session-start"])


def test_a_python_command_of_another_shape_is_reported_and_left_alone(repo):
    wiring = json.loads(read(repo, "claude/hooks/hooks.json"))
    custom = "python3 ~/bin/custom-hook.py --strict"
    wiring["hooks"]["PostToolUse"] = [{"matcher": "Bash", "hooks": [{"type": "command", "command": custom}]}]
    with open(os.path.join(repo, "claude/hooks/hooks.json"), "w") as handle:
        json.dump(wiring, handle)
    report = generator.upgrade(repo)
    assert report["unrecognised"] == [custom]
    assert custom in commands(repo)


def test_a_clone_with_crlf_line_endings_is_not_mistaken_for_local_edits(repo, tmp_path):
    """Git for Windows checks text files out with CRLF by default."""
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    for args in (["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-q", "-m", "init"]):
        subprocess.run(["git", "-C", repo, *args], check=True, env=env, capture_output=True)
    clone = str(tmp_path / "clone")
    subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=true", repo, clone], check=True, env=env,
                   capture_output=True)
    with open(os.path.join(clone, "claude", "doctor.py"), "rb") as handle:
        assert b"\r\n" in handle.read()
    generator.upgrade(clone)


def test_the_upgraded_repo_keeps_its_invariants(repo, newer_kit):
    generator.upgrade(repo)
    completed = subprocess.run([sys.executable, os.path.join(repo, "claude/tests/test_repo_invariants.py")],
                               capture_output=True, text=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_the_command_line_upgrades_and_reports(repo, tmp_path):
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "kit.py")
    os.remove(os.path.join(repo, "claude/engine.json"))
    refused = subprocess.run([sys.executable, script, "update", "./acme-skills"], capture_output=True, text=True,
                             env=dict(os.environ, MAICELIUM_CALLER_CWD=str(tmp_path), MAICELIUM_ROOT=str(tmp_path / "ws")))
    assert refused.returncode == 2 and "--force" in refused.stderr
    done = subprocess.run([sys.executable, script, "update", "./acme-skills", "--force"], capture_output=True,
                          text=True, env=dict(os.environ, MAICELIUM_CALLER_CWD=str(tmp_path), MAICELIUM_ROOT=str(tmp_path / "ws")))
    assert done.returncode == 0, done.stderr
    assert "engine is up to date" in done.stdout


def test_a_record_written_from_a_crlf_checkout_still_matches(repo):
    """A kit made by an older mAIcelium from a Windows checkout recorded the hashes of
    CRLF files. Those files are unedited, so update must not refuse them."""
    import hashlib
    claude = os.path.join(repo, "claude")
    record_path = os.path.join(claude, "engine.json")
    record = json.loads(read(repo, "claude/engine.json"))
    for relative in record["files"]:
        path = os.path.join(claude, relative)
        with open(path, "rb") as handle:
            data = handle.read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        with open(path, "wb") as handle:
            handle.write(data)
        record["files"][relative] = hashlib.sha256(data).hexdigest()
    with open(record_path, "w") as handle:
        json.dump(record, handle)
    generator.upgrade(repo)


def test_an_engine_file_already_equal_to_the_kits_is_not_an_edit(repo, newer_kit):
    """The owner moved their fix into the kit, so their file now equals the kit's: update
    must take it without --force, as its refusal message asks."""
    shutil.copyfile(os.path.join(newer_kit, "maintenance.py"), os.path.join(repo, "claude", "maintenance.py"))
    generator.upgrade(repo)
