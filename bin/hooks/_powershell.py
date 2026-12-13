"""PowerShell command text, rewritten so guard_bash's rules read it (#117).

Claude Code's PowerShell tool sends its command in ``tool_input.command``, like
Bash. guard_bash's rules are written for POSIX shells, so a PowerShell command
is normalised first, and only for that tool:

* here-string bodies (``@'...'@``, ``@"..."@``) are data, like heredoc bodies:
  each here-string becomes an empty quoted string;
* a backtick at the end of a line continues the command on the next one;
* a backslash is a path separator, not an escape: it becomes ``/``;
* command names are case-insensitive: the word at each command position is
  lower-cased, so ``ECHO`` is read as ``echo``.

Standard library only; the same best-effort speed-bump as guard_bash.
"""
import re

TOOL_NAME = "PowerShell"

# An opening here-string: @' or @" as the last thing on its line.
_HERE_OPEN = re.compile(r"@(['\"])[ \t\r]*$")
_CONTINUATION = re.compile(r"`\r?\n")
# A command position: the start of a line or a command after | ; & or (.
_COMMAND_WORD = re.compile(r"(^|[|;&(])([ \t]*)([A-Za-z][\w.-]*)", re.MULTILINE)


def applies(tool_name):
    return tool_name == TOOL_NAME


def drop_here_strings(cmd):
    """Replace each here-string with an empty quoted string, body included.

    The closing quote-at sign must start its line (leading blanks allowed); an
    unterminated here-string runs to the end, as in PowerShell.
    """
    out, pending = [], None
    for line in cmd.split("\n"):
        if pending is not None:
            prefix, quote = pending
            body_end = line.lstrip()
            if body_end.startswith(quote + "@"):
                out.append(prefix + quote + quote + body_end[2:])
                pending = None
            continue
        opening = _HERE_OPEN.search(line)
        if opening:
            pending = (line[: opening.start()], opening.group(1))
            continue
        out.append(line)
    if pending is not None:
        out.append(pending[0])
    return "\n".join(out)


def _lower_command_words(cmd):
    return _COMMAND_WORD.sub(lambda m: m.group(1) + m.group(2) + m.group(3).lower(), cmd)


def normalise(cmd):
    """Return *cmd* rewritten so the POSIX-shaped rules read it as PowerShell runs it."""
    cmd = drop_here_strings(cmd)
    cmd = _CONTINUATION.sub(" ", cmd)
    cmd = cmd.replace("\\", "/")
    return _lower_command_words(cmd)
