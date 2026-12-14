"""guard_bash on Claude Code's PowerShell tool (#117).

The PowerShell tool sends its command in ``tool_input.command`` like Bash, so
the same guard runs on it once the matcher names it. Before the rules run, the
command text is normalised for what PowerShell writes differently: backslash
paths, backtick line continuations, here-strings and command names in any case.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin"))

import init  # noqa: E402
from test_hooks import GUARD_BASH, REPO_ROOT, _decision, _run_hook  # noqa: E402


def _matchers(settings):
    return [e["matcher"].split("|") for e in settings["hooks"]["PreToolUse"]]


def _bash_matcher(settings):
    return next(m for m in _matchers(settings) if "Bash" in m)


def _powershell(command, ws):
    payload = {
        "tool_name": "PowerShell",
        "tool_input": {"command": command},
        "cwd": str(ws),
    }
    return _decision(_run_hook(GUARD_BASH, payload, env={"MAICELIUM_ROOT": str(ws)}))


def test_workspace_settings_send_the_powershell_tool_to_guard_bash():
    with open(os.path.join(REPO_ROOT, ".claude", "settings.json"), encoding="utf-8") as f:
        matcher = _bash_matcher(json.load(f))
    assert {"Bash", "Shell", "PowerShell"} <= set(matcher)


def test_init_template_sends_the_powershell_tool_to_guard_bash():
    matcher = _bash_matcher(json.loads(init._SETTINGS_JSON))
    assert {"Bash", "Shell", "PowerShell"} <= set(matcher)


@pytest.mark.parametrize(
    "command,decision",
    [
        ("echo K=v > .env", "deny"),
        ("git push -f origin main", "deny"),
        ("Get-ChildItem", None),
    ],
)
def test_guard_bash_reads_a_powershell_payload(tmp_path, command, decision):
    assert _powershell(command, tmp_path) == decision


@pytest.mark.parametrize(
    "command,decision",
    [
        # & is PowerShell's call operator: splitting on it changes nothing here.
        ("& 'tool.exe' arg", None),
        ("& 'C:\\tools\\gen.exe' --out x > out.txt", None),
        ("& git push -f origin main", "deny"),
    ],
)
def test_the_call_operator_keeps_its_verdict(tmp_path, command, decision):
    assert _powershell(command, tmp_path) == decision


@pytest.mark.parametrize(
    "template",
    [
        "cd {out}; Set-Content -Path passwd -Value x",
        "cd {out}; echo x > passwd",
        "cd projects; New-Item -ItemType SymbolicLink -Path x -Target ~",
    ],
)
def test_a_cmdlet_after_cd_resolves_against_the_new_directory(tmp_path, template):
    ws, outside = tmp_path / "ws", tmp_path / "elsewhere"
    (ws / "projects").mkdir(parents=True)
    outside.mkdir()
    command = template.format(out=str(outside).replace("\\", "/"))
    assert _powershell(command, ws) == "deny"


@pytest.mark.parametrize(
    "command",
    ["bash -c 'echo K=v > .env'", "bash -c 'git push -f origin main'", "sh -c 'rm -rf /'"],
)
def test_a_nested_bash_c_is_read_as_posix(tmp_path, command):
    assert _powershell(command, tmp_path) == "deny"


def test_a_recursive_remove_item_inside_a_multiline_quote_is_still_read(tmp_path):
    """Both readings of a quoted word that spans lines are judged, as for Bash."""
    assert _powershell('Write-Host "a\nRemove-Item -Recurse C:\\\n"', tmp_path) == "deny"


def test_pwsh_c_stays_unread(tmp_path):
    assert _powershell("pwsh -c 'Set-Content -Path .env -Value x'", tmp_path) is None


def test_a_cmdlet_write_after_an_unknown_cd_is_denied(tmp_path):
    assert _powershell("cd $dir; Set-Content -Path out.txt -Value x", tmp_path) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        # A backslash is a path separator, not an escape: sub\.env is sub/.env.
        "echo K=v > sub\\.env",
        # A backtick at the end of a line continues the command.
        "echo K=v `\n> .env",
        # Command names are case-insensitive: ECHO is echo, so agent content.
        "ECHO K=v > .env",
    ],
)
def test_powershell_forms_of_an_agent_write_to_env_are_denied(tmp_path, command):
    assert _powershell(command, tmp_path) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "$t = @'\nrm -rf /\n'@\n$t | Out-Null",
        '$t = @"\nK=v > .env\n"@\n$t | Out-Null',
    ],
)
def test_powershell_here_string_bodies_are_data(tmp_path, command):
    assert _powershell(command, tmp_path) is None


@pytest.mark.parametrize(
    "command",
    [
        "$p = $mail -split '@'\necho K=v > .env",
        '$p = $mail -split "@"\necho K=v > .env',
    ],
)
def test_a_quoted_at_sign_does_not_open_a_here_string(tmp_path, command):
    """'@' at the end of a line is a string, not a here-string: the next line
    is still a command."""
    assert _powershell(command, tmp_path) == "deny"


def test_a_backtick_escaped_quote_does_not_hide_the_redirection(tmp_path):
    """`" is an escaped quote inside a PowerShell string; read as a POSIX
    shell it unbalances the quotes and the line used to be skipped."""
    assert _powershell('echo "a`"b" > .env', tmp_path) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        # A backtick is literal inside single quotes: the string still ends.
        "echo 'a`' > .env",
        # `. is the character . itself, so `.env is .env.
        "echo K=v > `.env",
        # An apostrophe inside double quotes does not open a single-quoted string.
        "echo \"it's a`\"b\" > .env",
        # A here-string body with an odd quote does not flip the reading after it.
        "$t = @'\nit's\n'@\necho \"a`\"b\" > .env",
        # An escaped quote before @\" inside a string is not a here-string opener.
        "$x = \"`\"@\"\necho K=v > .env",
    ],
)
def test_backticks_quotes_and_here_strings_are_read_in_one_pass(tmp_path, command):
    assert _powershell(command, tmp_path) == "deny"


def test_normalise_is_linear_on_an_unterminated_string_of_escaped_quotes():
    import time

    sys.path.insert(0, os.path.join(REPO_ROOT, "bin", "hooks"))
    import _powershell

    for cmd in ['"' + "`\"" * 20000 + "\n@'", '@"x"' * 20000, "@'" * 20000]:
        start = time.perf_counter()
        _powershell.normalise(cmd)
        assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize("command", ["echo K=v > sub\\.env", "ECHO K=v > .env"])
def test_cursor_shell_is_not_rewritten_as_powershell(tmp_path, command):
    payload = {"tool_name": "Shell", "tool_input": {"command": command}, "cwd": str(tmp_path)}
    assert _decision(_run_hook(GUARD_BASH, payload, env={"MAICELIUM_ROOT": str(tmp_path)})) != "deny"


def test_bash_keeps_reading_a_backslash_as_an_escape(tmp_path):
    payload = {"tool_name": "Bash", "tool_input": {"command": "echo K=v > sub\\.env"}, "cwd": str(tmp_path)}
    assert _decision(_run_hook(GUARD_BASH, payload, env={"MAICELIUM_ROOT": str(tmp_path)})) is None
