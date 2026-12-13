"""PowerShell command text, rewritten so guard_bash's rules read it (#117).

Claude Code's PowerShell tool sends its command in ``tool_input.command``, like
Bash. guard_bash's rules are written for POSIX shells, so a PowerShell command
is normalised first, and only for that tool. One left-to-right pass reads the
quotes the way PowerShell does:

* inside single quotes everything is literal, a backtick included;
* elsewhere a backtick at the end of a line continues the command, and a
  backtick before any other character escapes it: before a word character the
  character is kept (```.env`` is ``.env``), before anything else (a quote, a
  space, an operator) the pair becomes ``_``, so the quotes stay balanced for
  the POSIX reader;
* a here-string (``@'`` or ``@"`` ending its line, up to the line that starts
  with ``'@`` or ``"@``) is data, like a heredoc body: it becomes an empty
  quoted string.

Then a backslash becomes ``/`` (a path separator, not an escape) and the word
at each command position is lower-cased, so ``ECHO`` is read as ``echo``.

Standard library only; the same best-effort speed-bump as guard_bash.
"""
import re

TOOL_NAME = "PowerShell"

# Characters an escape keeps: they mean themselves after a backtick.
_WORD_CHAR = re.compile(r"[\w.\-/\\~:]")
# A command position: the start of a line or a command after | ; & or (.
_COMMAND_WORD = re.compile(r"(^|[|;&(])([ \t]*)([A-Za-z][\w.-]*)", re.MULTILINE)


def applies(tool_name):
    return tool_name == TOOL_NAME


def _escape(cmd, i):
    """Text for the backtick at *i*, and the index after what it consumed."""
    rest = cmd[i + 1 : i + 3]
    if rest.startswith("\n"):
        return " ", i + 2
    if rest == "\r\n":
        return " ", i + 3
    if not rest:
        return "", i + 1
    return (rest[0] if _WORD_CHAR.match(rest[0]) else "_"), i + 2


def _opens_here_string(cmd, i):
    """True if ``@'`` or ``@"`` at *i* is the last thing on its line."""
    if cmd[i] != "@" or cmd[i + 1 : i + 2] not in ("'", '"'):
        return False
    j = i + 2
    while j < len(cmd) and cmd[j] in " \t\r":
        j += 1
    return j == len(cmd) or cmd[j] == "\n"


def _after_here_string(cmd, i, quote):
    """Index after the here-string opened at *i*: past its closing line's
    quote-at sign, or the end of *cmd* when it is never closed."""
    newline = cmd.find("\n", i)
    while newline != -1:
        start = newline + 1
        while start < len(cmd) and cmd[start] in " \t":
            start += 1
        if cmd.startswith(quote + "@", start):
            return start + 2
        newline = cmd.find("\n", start)
    return len(cmd)


def _code_step(cmd, i, state):
    """One step outside single quotes: (text, next index, next state)."""
    c = cmd[i]
    if c == "`":
        text, nxt = _escape(cmd, i)
        return text, nxt, state
    if state is None and _opens_here_string(cmd, i):
        quote = cmd[i + 1]
        return quote * 2, _after_here_string(cmd, i + 2, quote), None
    if c == '"':
        return c, i + 1, (None if state == '"' else '"')
    if c == "'" and state is None:
        return c, i + 1, "'"
    return c, i + 1, state


def read_quotes(cmd):
    """Escapes, continuations and here-strings resolved in one linear pass."""
    out, i, state = [], 0, None
    while i < len(cmd):
        if state == "'":
            out.append(cmd[i])
            state = None if cmd[i] == "'" else state
            i += 1
            continue
        text, i, state = _code_step(cmd, i, state)
        out.append(text)
    return "".join(out)


def _lower_command_words(cmd):
    return _COMMAND_WORD.sub(lambda m: m.group(1) + m.group(2) + m.group(3).lower(), cmd)


def normalise(cmd):
    """Return *cmd* rewritten so the POSIX-shaped rules read it as PowerShell runs it."""
    cmd = read_quotes(cmd)
    cmd = cmd.replace("\\", "/")
    return _lower_command_words(cmd)
