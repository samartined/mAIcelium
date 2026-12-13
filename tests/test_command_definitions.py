"""Static checks on the slash command definitions and their Claude Code bindings.

mesh/commands/*.md is the canonical definition of each slash command;
.claude/commands/<name>.yaml binds it for Claude Code. These tests keep the two
in step, keep the definitions from starting a bare interpreter and from showing
output their scripts no longer print.
"""
import glob
import os
import re

import pytest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_COMMANDS_DIR = os.path.join(_REPO_ROOT, "mesh", "commands")
_BINDINGS_DIR = os.path.join(_REPO_ROOT, ".claude", "commands")

_DEFINITIONS = sorted(glob.glob(os.path.join(_COMMANDS_DIR, "*.md")))
_BINDINGS = sorted(glob.glob(os.path.join(_BINDINGS_DIR, "*.yaml")))

# A line that runs a .py script with a bare interpreter: `python x.py`,
# `python3 x.py`, `py x.py` or `py -3 x.py`. `bin/py.sh x.py` does not match,
# because `py` there is followed by `.sh`, not by whitespace.
_BARE_INTERPRETER = re.compile(r"(?<![\w/.-])(?:python3?|py)(?:\s+-\d)?\s+\S*\.py\b")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _name(path):
    return os.path.splitext(os.path.basename(path))[0]


def test_definitions_are_found():
    assert _DEFINITIONS, "no mesh/commands/*.md found: the checks below would pass vacuously"


@pytest.mark.parametrize("path", _DEFINITIONS, ids=_name)
def test_definitions_run_scripts_through_the_launcher(path):
    """A bare python/python3/py can be a stub that does not start; bin/py.sh picks one that does."""
    offenders = [
        f"{os.path.basename(path)}:{number}: {line.strip()}"
        for number, line in enumerate(_read(path).splitlines(), 1)
        if _BARE_INTERPRETER.search(line)
    ]
    assert offenders == [], "use `bin/py.sh <script>` instead of a bare interpreter:\n" + "\n".join(
        offenders
    )


@pytest.mark.parametrize(
    "definition, script, text",
    [
        ("add_project.md", "bin/add_project.py", "added ->"),
        ("add_mcp_source.md", "bin/add_mcp_source.py", "MCP source registered ->"),
    ],
)
def test_example_output_matches_what_the_script_prints(definition, script, text):
    """The example output in a definition must be text the script really prints."""
    assert text in _read(os.path.join(_COMMANDS_DIR, definition))
    assert text in _read(os.path.join(_REPO_ROOT, script))


@pytest.mark.parametrize("path", _DEFINITIONS, ids=_name)
def test_every_definition_has_a_claude_binding(path):
    binding = os.path.join(_BINDINGS_DIR, _name(path) + ".yaml")
    assert os.path.isfile(binding), f".claude/commands/{_name(path)}.yaml is missing"
    text = _read(binding)
    assert re.search(rf"^name: {re.escape(_name(path))}\s*$", text, re.M)
    assert re.search(r"^description: \S", text, re.M)
    assert f"./mesh/commands/{_name(path)}.md" in text


@pytest.mark.parametrize("path", _BINDINGS, ids=_name)
def test_every_claude_binding_points_at_an_existing_definition(path):
    target = re.search(r"\./mesh/commands/(\S+?\.md)", _read(path))
    assert target, f"{os.path.basename(path)} does not name a mesh/commands definition"
    assert os.path.isfile(os.path.join(_COMMANDS_DIR, target.group(1)))
