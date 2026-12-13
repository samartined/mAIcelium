"""guard_bash on PowerShell's own cmdlets (#117, second part).

The first part sends the PowerShell tool through guard_bash and rewrites its
text so the POSIX rules read it. This part reads what PowerShell writes with
cmdlets instead of redirections: Set-Content, Add-Content, Out-File,
Tee-Object, New-Item (files and links), the cmdlets that write or remove the
guard files, and a recursive Remove-Item on a dangerous target.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_guard_powershell import _powershell  # noqa: E402
from test_hooks import REPO_ROOT  # noqa: E402

sys.path.insert(0, os.path.join(REPO_ROOT, "bin", "hooks"))
import _powershell as ps  # noqa: E402


def _read(*words):
    return ps.stage_reading(list(words))


# ---------------------------------------------------------------------------
# The stage reader (pure: words in, tokens out)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "words,writes,agent",
    [
        (("set-content", "-Path", ".env", "-Value", "K=v"), [".env"], True),
        (("set-content", ".env", "K=v"), [".env"], True),
        (("set-content", ".env"), [".env"], False),
        (("set-content", "-Lit", ".env"), [".env"], False),
        (("set-content", "-LP", ".env"), [".env"], False),
        (("set-content", "-Path:.env", "-Encoding", "utf8"), [".env"], False),
        (("add-content", ".env", "K=v"), [".env"], True),
        (("ac", ".env", "K=v"), [".env"], True),
        (("out-file", "-FilePath", "a.txt", "-Encoding", "utf8"), ["a.txt"], False),
        (("out-file", "a.txt", "utf8"), ["a.txt"], False),
        (("out-file", "-InputObject", "K=v", "a.txt"), ["a.txt"], True),
        (("tee-object", "log.txt"), ["log.txt"], False),
        (("tee-object", "-Variable", "v"), [], False),
        (("$x", "=", "set-content", "a.txt"), ["a.txt"], False),
        (("foreach-object", "{", "set-content", "a.txt", "}"), ["a.txt"], False),
        (("get-childitem",), [], False),
    ],
)
def test_write_cmdlets_name_their_targets(words, writes, agent):
    reading = _read(*words)
    assert reading.writes == writes
    assert reading.agent is agent


@pytest.mark.parametrize(
    "words,links,writes",
    [
        (("new-item", "-ItemType", "SymbolicLink", "-Path", "projects/x", "-Target", "c:/x"), ["projects/x"], []),
        (("new-item", "-Path", "projects", "-Name", "x", "-Type", "Junction", "-Value", "c:/x"), ["projects/x"], []),
        (("ni", "-ItemType", "HardLink", "mesh/x", "-Value", "a"), ["mesh/x"], []),
        (("new-item", "-ItemType", "Directory", "d"), [], []),
        (("new-item", "a.txt", "-Value", "x"), [], ["a.txt"]),
    ],
)
def test_new_item_names_links_and_files(words, links, writes):
    reading = _read(*words)
    assert reading.links == links
    assert reading.writes == writes


@pytest.mark.parametrize(
    "words,removals",
    [
        (("remove-item", "-Recurse", "-Force", "c:/"), ["c:/"]),
        (("rm", "-r", "-fo", "."), ["."]),
        (("remove-item", "-LiteralPath", "~", "-Recurse"), ["~"]),
        (("remove-item", "c:/"), []),
        (("remove-item", "-Recurse:$false", "."), []),
        (("git", "rm", "-r", "."), []),
    ],
)
def test_recursive_remove_item_names_its_operands(words, removals):
    assert _read(*words).removals == removals


def test_guard_verbs_name_every_operand():
    reading = _read("copy-item", "-Path", "x", "-Destination", "bin/hooks/guard_bash.py")
    assert "bin/hooks/guard_bash.py" in reading.operands


# ---------------------------------------------------------------------------
# Through the hook, as a PowerShell payload
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        "Set-Content -Path .env -Value 'K=v'",
        "Add-Content .env 'K=v'",
        "'K=v' | Set-Content .env",
        "@'\nK=v\n'@ | Out-File .env",
        "@'\nK=v\n'@ > .env",
        "'K=v' > .env",
        "Write-Output K=v > .env",
        "New-Item .env -Value 'K=v'",
        "New-Item -ItemType SymbolicLink -Path projects/x -Target C:/x",
        "Copy-Item x bin/hooks/guard_bash.py",
        "Remove-Item -Recurse -Force ~",
        "rm -r -fo .",
        "Remove-Item -Recurse $env:USERPROFILE",
        "Remove-Item -Recurse C:\\",
        "Remove-Item -Recurse -Force C:\\Windows\\System32",
        "Remove-Item -Recurse C:\\Users\\someone",
    ],
)
def test_powershell_cmdlet_forms_are_denied(tmp_path, command):
    assert _powershell(command, tmp_path) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        # A common parameter that takes a value must not shift the positionals.
        "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue C:\\",
        "Set-Content -ErrorAction Stop .env 'K=v'",
        "Remove-Item -Recurse -ea 0 -LiteralPath ~",
        # The -Name:value form still names its file.
        "Remove-Item -Path:bin/hooks/guard_bash.py",
        "Copy-Item x -Destination:bin/hooks/guard_bash.py",
        # An alias right after { is a command (ForEach-Object's % { }).
        "Get-ChildItem | % { rm -r -fo C:\\ }",
        "Get-ChildItem | % { 'K=v' > .env }",
        # sc is Set-Content in Windows PowerShell 5.1.
        "sc .env 'K=v'",
        # -ItemType takes a prefix, as PowerShell does.
        "New-Item -ItemType sym -Path projects/x -Target C:/x",
    ],
)
def test_powershell_parameter_forms_are_denied(tmp_path, command):
    assert _powershell(command, tmp_path) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        # A cmdlet name as an argument of another command is not a command.
        "rg Remove-Item bin/hooks/guard_bash.py",
        "git log --grep Set-Content -- .env.example",
    ],
)
def test_a_cmdlet_name_as_an_argument_is_not_a_command(tmp_path, command):
    assert _powershell(command, tmp_path) is None


def test_new_item_item_type_takes_a_prefix():
    reading = _read("new-item", "-ItemType", "d", "x")
    assert (reading.writes, reading.links) == ([], [])


def test_program_output_through_set_content_asks(tmp_path):
    assert _powershell("Get-Content a.txt | Set-Content .env", tmp_path) == "ask"


@pytest.mark.parametrize(
    "command",
    [
        "Tee-Object -Variable v",
        "Set-Content notes.txt 'x'",
        "Remove-Item -Recurse build",
        "Remove-Item -Recurse C:\\Users\\someone\\dev\\app\\build",
        "New-Item -ItemType Directory d",
        "git rm -r .",
    ],
)
def test_ordinary_powershell_work_is_allowed(tmp_path, command):
    assert _powershell(command, tmp_path) is None


# ---------------------------------------------------------------------------
# bin/hook_metrics.py counts the PowerShell tool with the shell guard
# ---------------------------------------------------------------------------


def test_hook_metrics_counts_powershell_here_strings_and_denials(tmp_path):
    import json

    sys.path.insert(0, os.path.join(REPO_ROOT, "bin"))
    import hook_metrics

    ws = tmp_path / "ws"
    ws.mkdir()

    def entry(ts, item):
        return {"cwd": str(ws), "timestamp": ts, "message": {"content": [item]}}

    entries = [
        entry("2026-12-01T10:00:00Z", {"type": "tool_use", "name": "PowerShell",
                                       "input": {"command": "@'\nK=v\n'@ | Set-Content a.txt"}}),
        entry("2026-12-01T11:00:00Z", {"type": "tool_use", "name": "PowerShell",
                                       "input": {"command": "Get-ChildItem"}}),
        entry("2026-12-02T10:00:00Z", {"type": "tool_result", "is_error": True,
                                       "content": "PreToolUse:PowerShell hook error: Protected file: .env."}),
    ]
    log = tmp_path / "projects" / "-ws" / "a.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")

    months = hook_metrics.scan(str(tmp_path / "projects"), workspace=str(ws))
    assert months["2026-12"]["heredocs"] == 1
    assert months["2026-12"]["bash_denied"] == 1
