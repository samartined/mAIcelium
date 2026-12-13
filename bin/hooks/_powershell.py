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
import collections
import re

TOOL_NAME = "PowerShell"

# Write-Output and its alias write are echo: what they print is the agent's.
_OUTPUT_ALIASES = {"write-output": "echo", "write": "echo"}
# The user's home, however PowerShell names it, read as $HOME.
_HOME_VAR = re.compile(r"\$(?:env:(?:userprofile|home)|home)(?![\w:])", re.IGNORECASE)
# A quoted string where a statement starts is a value PowerShell prints, like
# echo; after a lone & it is a command to run, so & is not a statement start.
_LITERAL_STATEMENT = re.compile(r"(^|[|;({]|&&)([ \t]*)(?=['\"])", re.MULTILINE)
_BLOCK_OPEN = re.compile(r"(?<!\$)\{")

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


def _command_word(m):
    word = m.group(3).lower()
    return m.group(1) + m.group(2) + _OUTPUT_ALIASES.get(word, word)


def normalise(cmd):
    """Return *cmd* rewritten so the POSIX-shaped rules read it as PowerShell runs it."""
    cmd = read_quotes(cmd)
    cmd = _HOME_VAR.sub("$HOME", cmd)
    cmd = cmd.replace("\\", "/")
    # A script block's body is a statement of its own (% { ... }); ${...} is a
    # variable name, not a block.
    cmd = _BLOCK_OPEN.sub("{;", cmd)
    cmd = _COMMAND_WORD.sub(_command_word, cmd)
    return _LITERAL_STATEMENT.sub(lambda m: m.group(1) + m.group(2) + "echo ", cmd)


# ---------------------------------------------------------------------------
# Cmdlets: what one pipeline stage writes, links or removes
# ---------------------------------------------------------------------------
# Pure functions: a stage's words in, tokens out. guard_bash resolves the
# tokens and makes every policy decision. Parameter names, positions and
# aliases are those of PowerShell 7 (Get-Command <cmdlet>; Get-Alias).

Reading = collections.namedtuple("Reading", "writes agent links operands removals")
_NOTHING = Reading([], False, [], [], [])

_LITERAL_PATH = {"literalpath": ("pspath", "lp")}
# The common parameters that take a value (Get-Command <cmdlet>).Parameters;
# the switches among them (-Verbose, -WhatIf, ...) need no entry.
_COMMON = dict(
    erroraction=("ea",), warningaction=("wa",), informationaction=("infa",),
    progressaction=("proga",), errorvariable=("ev",), warningvariable=("wv",),
    informationvariable=("iv",), outvariable=("ov",), outbuffer=("ob",),
    pipelinevariable=("pv",),
)


def _spec(positions, **values):
    """A cmdlet's positional parameters and its value parameters, the cmdlet's
    own first so a prefix resolves to them before a common parameter."""
    return positions, dict(values, **_COMMON)


_SPECS = {
    "set-content": _spec(("path", "value"), **_LITERAL_PATH, path=(), value=(), filter=(),
                         include=(), exclude=(), credential=(), encoding=(), stream=()),
    "out-file": _spec(("filepath", "encoding"), **_LITERAL_PATH, filepath=("path",),
                      encoding=(), width=(), inputobject=()),
    "tee-object": _spec(("filepath",), **_LITERAL_PATH, filepath=("path",), encoding=(),
                        variable=(), inputobject=()),
    "new-item": _spec(("path",), path=(), name=(), itemtype=("type",), value=("target",),
                      credential=()),
    "remove-item": _spec(("path",), **_LITERAL_PATH, path=(), filter=(), include=(),
                         exclude=(), credential=(), stream=()),
}
_SPECS["add-content"] = _SPECS["set-content"]

# sc is Set-Content in Windows PowerShell 5.1 (sc.exe in PowerShell 7): read
# as Set-Content, which can only make the reading stricter.
_CMDLETS = {
    "set-content": "set-content", "sc": "set-content",
    "add-content": "add-content", "ac": "add-content",
    "out-file": "out-file",
    "tee-object": "tee-object", "tee": "tee-object",
    "new-item": "new-item", "ni": "new-item",
    "remove-item": "remove-item", "del": "remove-item", "erase": "remove-item",
    "rd": "remove-item", "ri": "remove-item", "rm": "remove-item", "rmdir": "remove-item",
    "copy-item": "copy-item", "copy": "copy-item", "cp": "copy-item", "cpi": "copy-item",
    "move-item": "move-item", "mi": "move-item", "move": "move-item", "mv": "move-item",
    "rename-item": "rename-item", "ren": "rename-item", "rni": "rename-item",
    "clear-content": "clear-content", "clc": "clear-content",
}
_WRITE_CMDLETS = frozenset({"set-content", "add-content", "out-file", "tee-object"})
_LINK_TYPES = frozenset({"symboliclink", "junction", "hardlink"})


def _command_positions(words):
    """Indexes where a command starts: the stage start (after ``$x =``, ``&``
    or ``.``) and right after a ``{`` (a ForEach-Object or Where-Object block).
    A cmdlet name anywhere else is an argument (``rg Remove-Item``)."""
    start = 0
    while start < len(words) and (
        words[start].strip("{}()") in ("", "&", ".", "=") or words[start].startswith("$")
    ):
        start += 1
    after_brace = {i for i in range(1, len(words)) if words[i - 1].endswith("{")}
    opening = {i for i, w in enumerate(words) if w.startswith("{")}
    return sorted({start} | after_brace | opening)


def _find_cmdlet(words):
    """(cmdlet, its arguments) for the first cmdlet at a command position."""
    for i in _command_positions(words):
        name = words[i].strip("{}()").lower() if i < len(words) else ""
        if name in _CMDLETS:
            args = [w.strip("{}()") for w in words[i + 1:]]
            return _CMDLETS[name], [a for a in args if a]
    return None, []


def _operands(args):
    """Every word that may name a file: plain words and -Name:value values."""
    out = []
    for arg in args:
        if not arg.startswith("-"):
            out.append(arg)
        elif ":" in arg and arg.partition(":")[2]:
            out.append(arg.partition(":")[2])
    return out


def _parameter(values, name):
    """The canonical parameter *name* stands for: a prefix of a name or an alias."""
    for canon, aliases in values.items():
        if canon.startswith(name) or name in aliases:
            return canon
    return None


def _bind(spec, args):
    """({parameter: [values]}, {switch: on}) the way PowerShell binds *args*."""
    positions, values = spec
    bound, switches, positional, i = {}, {}, [], 0
    while i < len(args):
        arg = args[i]
        if not (arg.startswith("-") and len(arg) > 1):
            positional.append(arg)
            i += 1
            continue
        name, colon, inline = arg[1:].lower().partition(":")
        canon = _parameter(values, name)
        if canon is None:
            switches[name] = inline != "$false"
        elif colon:
            bound.setdefault(canon, []).append(inline)
        elif i + 1 < len(args):
            bound.setdefault(canon, []).append(args[i + 1])
            i += 1
        i += 1
    for canon in positions:
        if canon not in bound and positional:
            bound[canon] = [positional.pop(0)]
    return bound, switches


def _paths(bound):
    return bound.get("path", []) + bound.get("filepath", []) + bound.get("literalpath", [])


def _new_item(bound, operands):
    path, name = bound.get("path", [None])[0], bound.get("name", [None])[0]
    location = f"{path.rstrip('/')}/{name}" if path and name else (path or name)
    if location is None:
        return Reading([], False, [], operands, [])
    # -ItemType takes a prefix, as PowerShell does (sym, j, d).
    kind = bound.get("itemtype", ["file"])[0].lower()
    if kind and any(link.startswith(kind) for link in _LINK_TYPES):
        return Reading([], False, [location], operands, [])
    if kind and "directory".startswith(kind):
        return Reading([], False, [], operands, [])
    return Reading([location], "value" in bound, [], operands, [])


def _recursive(switches):
    return any("recurse".startswith(name) and on for name, on in switches.items())


def stage_reading(words):
    """What the cmdlet in one pipeline stage writes, links or removes."""
    cmdlet, args = _find_cmdlet(words)
    if cmdlet is None:
        return _NOTHING
    operands = _operands(args)
    if cmdlet not in _SPECS:
        return Reading([], False, [], operands, [])
    bound, switches = _bind(_SPECS[cmdlet], args)
    if cmdlet in _WRITE_CMDLETS:
        agent = "value" in bound or "inputobject" in bound
        return Reading(_paths(bound), agent, [], operands, [])
    if cmdlet == "new-item":
        return _new_item(bound, operands)
    # A recursive removal is judged on every word that may name a target.
    return Reading([], False, [], operands, operands if _recursive(switches) else [])
