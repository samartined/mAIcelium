#!/usr/bin/env python3
"""PreToolUse hook: best-effort defense-in-depth against dangerous Bash commands.

IMPORTANT — HONEST FRAMING
--------------------------
This hook is a *speed-bump*, not a security boundary. It performs regex
matching over the raw command string as Claude Code passes it to Bash.
A command from Claude Code's PowerShell tool is first rewritten by
``_powershell.normalise`` (here-strings, backtick continuations, backslash
paths, command-name case), and its cmdlets (Set-Content, Out-File, New-Item,
a recursive Remove-Item, ...) are read by ``_powershell.stage_reading`` and
decided on below, under "A shell dialect's own forms" (#117).

It is INHERENTLY BYPASSABLE because:
  - Shell expansion happens after this check (environment variables, command
    substitution, process substitution, eval, base64 decoding, etc.).
  - Quoting styles can be chosen to defeat any literal regex.
  - The pattern rules do not follow a cd (e.g. ``cd /etc && rm -rf foo`` is
    a known gap, documented in the tests); only the destinations in layers 2
    and 3 do.
  - A malicious user could construct an infinite number of equivalent encodings.

The hook FAILS CLOSED (logged to .claude/hook-failures.log):
  - If stdin is malformed, the hook denies the command.
  - If an unexpected exception occurs, the hook denies the command.
  Being a speed-bump is about what it can *detect*; when it cannot run its
  checks at all it refuses rather than waving everything through.
  Real security boundaries are:
    1. Workspace write-scope enforcement via guard_write.py
    2. Human review of agent-proposed commands
    3. Principle of least privilege on the OS side

Decisions are printed as ``hookSpecificOutput.permissionDecision`` (deny or
ask); an allowed command prints nothing.

THREE LAYERS (see docs/security-model.md)
-----------------------------------------
  1. Patterns on commands, not data: heredoc bodies are dropped and quoted
     phrases are blanked before the pattern rules below run.
  2. Destinations through the write policy: every redirection and tee target
     goes through ``_policy.decide`` (the same pipeline as guard_write).
     Agent content (heredoc, herestring, echo, printf) gets Write's decision;
     program output to a protected name is an ask; outside the write roots is
     a deny.
  3. Mounts and guard files: ``ln`` into <ws>/projects/ or <ws>/mesh/ and
     write verbs on bin/hooks/*.py, bin/py.sh, bin/py.cmd or the workspace's
     .claude/settings*.json are denied.
  Layers 2 and 3 resolve a relative path against the directory an earlier
  ``cd`` in the same command left the shell in (#62), starting from the
  payload cwd. A cd operand is chained logically (``cd -P`` resolves
  symlinks); a path with a ``..`` part is walked from the real directory, as
  the kernel does. Inside one && chain a cd succeeded; across ; a line
  break, & or || it may have failed, so what follows is judged from every
  directory the chain went through (strictest wins, at most 8).
  Only the shell's own cd counts (first word exactly ``cd``; not ``env cd``
  or ``sudo cd``). The guard-file and mount-link checks are always also
  judged from the payload cwd, so a cd never lowers them.
  ``cd X || exit`` is judged from both directories too (the line may sit in
  a body that never runs, or in a subshell). When the directory cannot be
  known (``cd "$D"``, ``cd -``, pushd/popd, a cd joined
  by any other || or followed by &), a plain relative redirection or tee
  target is denied with a hint to write it as an absolute path; the
  directories known before stay candidates for ``ln`` and the guard-file
  verbs.

COVERED (common literal destructive cases — best-effort, NOT guaranteed
false-positive-free or complete)
---------------------------------------------------------------------
This list is what the regexes *aim* to catch.  It is a best-effort speed-bump,
not a complete or provably false-positive-free matcher: novel quoting,
wrapper, or encoding tricks can still slip past or, in principle, mis-fire.
  * rm -rf / rm -fr on protected root paths: /, /etc, /home, /usr, /var,
    /bin, /lib, /lib64, /boot, /root, /sys, /proc, /dev, /opt, /srv,
    /sbin (and subpaths thereof, e.g. /home/user, /etc/*)
  * rm -rf on the bare root followed by a glob/dotfile: /* /.* /*.txt /.bashrc
  * A RUN of leading slashes is treated like a single leading slash, because
    the kernel collapses them (``//`` and ``///`` resolve to ``/``).  So
    ``//``, ``///``, ``//*``, ``//etc``, ``//home/user``, ``//.bashrc`` block
    exactly like their single-slash forms.
  * rm -rf on bare cwd/parent/wildcard operands: . .. ./ ../ * ./*
  * rm -rf on ~ / ~/... / $HOME / ${HOME}
  * Per-segment evaluation of compound commands: a dangerous rm -rf in ANY
    segment (split on && || |& ; | newlines and a lone & that sends a command
    to the background, but not the & of 2>&1, >&, <& or &>) blocks the whole
    command even when other segments are safe (``rm -rf dist && rm -rf /`` and
    ``rm -rf dist & rm -rf /etc`` are blocked);
    the safe-operand allowlist only ever waives the block within its own
    segment.
  * Command-position anchoring: ``rm -rf`` is treated as dangerous only when
    ``rm`` is the command actually being run in a segment — after stripping a
    leading run of common wrappers (``sudo`` / ``doas`` INCLUDING their
    flag-only options, ``time``, ``nice [-n N]``, ``env VAR=val ...``).  So
    ``sudo rm -rf /`` AND flagged forms like ``sudo -i rm -rf /``,
    ``sudo --preserve-env rm -rf /`` and ``doas -n rm -rf /`` block, while a
    segment whose command is something else (git/grep/echo/cat/...) is NOT
    blocked merely because it CONTAINS the literal string ``rm -rf /...`` in a
    quoted argument (e.g. ``git commit -m "...rm -rf /..."`` and
    ``grep "rm -rf /" .`` are allowed).
  * Full path to rm: an OPTIONAL path prefix that ENDS IN ``/`` is allowed at
    the anchored command position, so ``/bin/rm -rf /`` and ``/usr/bin/rm -rf
    /etc`` block.  The required trailing ``/`` means only a genuine path matches
    — a word that merely ends in ``rm`` (``charm``, ``myrm``) or a flag
    (``--rm``) never does, so ``git rm -rf src`` and ``charm -rf foo`` stay
    allowed.  The safe-operand allowlist accepts the same prefix, so
    ``/bin/rm -rf node_modules`` stays allowed too.
  * Destructive SQL (DROP TABLE, TRUNCATE)
  * Force push to main/master, per segment and on real words: -f (also in a
    cluster such as -uf), any --force* option or a "+" refspec, whose
    destination (the dst of src:dst, refs/heads/ dropped) is main or master.
    Global git options before the subcommand (``git -C <dir> push``) count.
    Only the first push of a segment is read: a later one's arguments are a
    suffix of its own.
  * Deleting main/master on the remote, per segment and on real words:
    --delete or -d (also in a cluster such as -qd) with main or master as a
    destination, or a refspec with an empty source (:main, +:main,
    :refs/heads/main). refs/tags/main is a tag, not the branch.
  * Low-level disk ops (mkfs, dd)
  * chmod 777
  * Relative write destinations after a literal cd (``cd /etc && echo x >
    passwd``, ``cd projects && ln -s ~ x``): see THREE LAYERS above.
  * The command string of sh, bash, zsh, dash or ksh -c (also -lc, -ec, after
    sudo/env/...): it goes through this whole evaluation as a command of its
    own, starting in the directory tracked where the shell runs, and the
    strictest decision wins (``bash -c 'rm -rf /etc'``, ``sh -c 'echo x >
    .env'``). Options that take a value (-o, +o, -O, +O, --rcfile,
    --init-file) are skipped with it. Nesting deeper than 3 is denied. A
    quoted word that spans lines is read as one word, so a multi-line
    ``bash -c '...'`` is read too; every physical line is also read on its
    own, as before, and the strictest decision wins.

DOCUMENTED GAPS (not blocked — known best-effort limit)
-------------------------------------------------------
  * T=/etc; rm -rf $T          (variable indirection)
  * rm -rf $(echo /etc)        (command substitution)
  * cd /etc && rm -rf foo      (the rm rule does not follow a cd; the
                                destinations of layers 2 and 3 do)
  * echo /etc | xargs rm -rf   (piped operands)
  * find /etc -delete           (non-rm deletion)
  * sudo -u root rm -rf /      (sudo/doas flag that takes a SEPARATE value
                                argument: only flag-only options are consumed;
                                consuming a value generically would wrongly
                                swallow ``rm`` in value-less forms like
                                ``sudo -i rm`` and under-block, so the value
                                form is left as a gap rather than risk it)
  * stdbuf rm -rf / ; setsid rm -rf / ; timeout 5 rm -rf / ; command rm -rf / ;
    \\rm -rf /                  (wrappers / quoting tricks beyond the small
                                stripped set sudo|doas|time|nice|env)
  * rm --recursive --force /   (GNU long-form flags: the flag matcher targets
                                the common short clusters ``-rf``/``-fr``)
  * git push -f ; git push -f origin ; git push --mirror origin
                               (no refspec names the destination: it depends
                                on the current branch, or covers every branch)
  * if x; then cd /etc; fi; echo x > passwd ; { cd /etc; } ; f() { cd /etc; }
    git -C /etc ... ; make -C /etc ; env -C /etc ... ; CDPATH=/etc cd x ;
    Set-Location /etc (PowerShell)
                               (a cd inside a compound command or function
                                body is not tracked; other ways to change
                                directory are not read)
  * bash -c "$CMD" ; bash -c '${CMD}' ; bash -c "$(cat f)" ; bash -c "`cat f`"
                               (a -c string that is nothing but an expansion:
                                the command it runs is not in the text)
  * eval 'rm -rf /' ; bash <<'EOF' ... ; echo 'rm -rf /' | sh ; bash -s ;
    xargs sh -c '...' ; ssh host '...' ; su -c '...' ; docker run img sh -c
    '...' ; pwsh -c ; powershell -Command ; cmd /c
                               (other ways to hand a shell a command string)
  * git push --prune origin 'refs/heads/*:refs/heads/*'
                               (deletes remote branches that no refspec names;
                                --mirror and --all likewise name none)
"""
import collections
import json
import os
import re
import shlex
import sys
from datetime import datetime, timezone

# Protected filesystem roots.  Absolute paths that, if passed to rm -rf,
# would likely cause catastrophic data loss.  /home is included here because
# ``rm -rf /home`` would destroy all user home directories; individual user
# subdirectories (e.g. /home/user) are handled by the subpath branch.
_PROTECTED_ROOTS = frozenset(
    [
        "/",
        "/etc",
        "/home",
        "/usr",
        "/var",
        "/bin",
        "/lib",
        "/lib64",
        "/boot",
        "/root",
        "/sys",
        "/proc",
        "/dev",
        "/opt",
        "/srv",
        "/sbin",
    ]
)

# Alternation of NON-bare protected root NAMES (everything except "/", with the
# leading slash stripped: "etc", "home", ...).  The leading slash is factored
# out of the alternation so a single ``/+`` in _RM_RF_BLOCK can consume a RUN of
# leading slashes ahead of the name (the kernel collapses ``//etc`` to ``/etc``,
# so it must block identically — Finding 1).  The bare root "/" itself is handled
# by dedicated branches in _RM_RF_BLOCK because, unlike a named root such as
# "/etc", a bare "/" must NOT greedily swallow an ordinary subpath like
# "/tmp/foo" (that would be a false positive) — it may only match when it is the
# whole operand ("rm -rf /", "rm -rf //") or is immediately followed by a
# glob/dotfile metachar ("rm -rf /*", "rm -rf //.bashrc").
_PROT_NONROOT_NAMES = "|".join(
    re.escape(r[1:])  # drop the leading "/" — restored as "/+" in the regex
    for r in sorted((x for x in _PROTECTED_ROOTS if x != "/"), key=len, reverse=True)
)

# The complete rm -rf guard (assembled at module load; not inside a loop to
# avoid ReDoS — all alternations are linear prefix-anchored strings).
#
# An operand is captured after optional quoting and optional "--" separator.
# The lookahead (?=[\s"'$]|$) ensures we match only at the END of the operand
# token, which prevents matching subpaths of non-protected directories
# (e.g. "rm -rf ./build" must NOT match even though it starts with ".").
#
# Operand classes:
#  A) protected absolute root (exact, or with subpath, or bare-root + glob)
#  B) bare relative dangerous operands: . .. ./ ../ * ./*
#  C) home shortcuts: ~ ~/ $home ${home}
#
# Bare-root coverage (Finding 1): the catastrophic ``rm -rf /*`` family is a
# bare root "/" immediately followed by a glob/dotfile (``*``, ``.bashrc``,
# ``.*``, ``*.txt``).  A named root such as ``/etc`` can safely use the
# ``(?:/subpath)?`` tail, but the bare root "/" cannot (it would then match an
# ordinary ``/tmp/foo`` and create a false positive).  So the bare root gets
# two dedicated branches: (A2) "/" + glob/dotfile metachar + rest, and (A3) a
# lone "/" that is the entire operand.
#
# Leading-slash RUN (Finding 1, round 3): every absolute branch consumes a RUN
# of leading slashes ``/+`` instead of a single ``/``.  The kernel collapses
# consecutive leading slashes (``//`` and ``///`` resolve to ``/``;
# ``bash -c 'echo //*'`` globs the root filesystem identically to ``/*``), so
# ``//``, ``///``, ``//*``, ``//etc``, ``//home/user`` and ``//.bashrc`` MUST
# block exactly like their single-slash forms.  ``/+`` only matches LEADING
# slashes of the operand; embedded ``//`` in a relative path (``foo//bar``) is
# untouched because the operand does not start with ``/``.
#
# Command-position anchoring (Finding 2): the pattern is anchored with ``^`` and
# applied in _command_is_dangerous only AFTER leading wrappers are stripped from
# the segment, so it fires only when ``rm`` is the command actually being run —
# not when ``rm -rf /...`` merely appears inside a quoted argument to another
# command (``git commit -m "...rm -rf /..."``, ``grep "rm -rf /" .``).
_RM_RF_BLOCK = re.compile(
    r"""
    ^                             # command position (segment start, post-wrapper)
    (?:\S*/)?                     # optional path prefix that ENDS IN "/" (e.g.
                                  # /bin/, /usr/bin/) so a full path to rm is
                                  # covered; the trailing "/" means only a real
                                  # path matches, never a word ending in "rm"
                                  # (charm) or a flag (--rm)
    rm \s+                        # rm command
    (?:                           # optional flags block (e.g. -rf -- or -fr)
      -[a-z]*[rf][a-z]* \s+
    ){1,4}
    (?:--\s+)?                    # optional -- separator
    (?P<q>['"])?                  # optional opening quote
    (?:                           # operand alternatives
      # A1) named protected root (/etc, /home, ...): exact or /subpath or /glob,
      #     preceded by a RUN of leading slashes (//etc collapses to /etc)
      /+ (?:""" + _PROT_NONROOT_NAMES + r""")(?:/[^\s"']*)?
      |
      # A2) bare root run "/+" + glob/dotfile metachar + remainder (rm -rf /*,
      #     //*, /.*, /.bashrc, /*.txt) — the lookahead keeps /tmp/foo out here
      /+(?=[*?.\[~])[^\s"']*
      |
      # A3) bare root run "/+" as the entire operand (rm -rf /, //, ///)
      /+
      |
      # B) bare relative dangerous operands (whole operand only)
      \.\.?/?
      |
      # C) wildcards
      \./?\*?(?!\w)
      |
      \*
      |
      # D) home shortcuts ($home and brace form ${home})
      ~(?:/[^\s"']*)?
      |
      \$\{?home\}?(?:/[^\s"']*)?
    )
    (?P=q)?                       # matching closing quote (back-reference)
    (?=\s|"|'|$)                  # end of operand token
    """,
    re.VERBOSE | re.IGNORECASE,
)

# Safe-operand allowlist — if the rm -rf operand matches one of these the
# block is waived.  Checked PER SEGMENT (see _command_is_dangerous) against the
# same wrapper-stripped, command-position-anchored segment as _RM_RF_BLOCK, so
# the allowlist may only ever waive the block for an rm -rf within its OWN
# segment, never for a dangerous rm -rf elsewhere in a compound command
# (Finding 2).  Anchored with ``^`` for the same command-position reason, and it
# accepts the same optional ``(?:\S*/)?`` path prefix as _RM_RF_BLOCK so a safe
# operand stays allowed even when rm is invoked by full path (``/bin/rm -rf
# node_modules`` must NOT block).
_RM_SAFE_OPERANDS = re.compile(
    r"^(?:\S*/)?rm\s+-[a-z]*[rf][a-z]*\s+(?:--\s+)?"
    r"(?:"
    r"node_modules"
    r"|__pycache__"
    r"|\.cache"
    r"|(?:\./)?(dist|build|target|out|coverage)"
    r"|/tmp/"
    r")",
    re.IGNORECASE,
)

# Command separators used to split a compound command into independently
# evaluated segments: && || |& ; | newlines and a lone & (the background
# operator, #55).  Splitting on these prevents a safe ``rm -rf <allowlisted>``
# in one segment from waiving the block on a dangerous ``rm -rf /`` in another
# (Finding 2).  A ``&`` that belongs to a redirection (``2>&1``, ``>&``, ``<&``,
# ``&>``, ``&>>``) is not a separator.  This is a deliberately shallow split (it
# does not understand quotes/subshells) which is consistent with the
# best-effort nature of the hook: at worst it over-splits, which can only make
# the guard MORE conservative, never less.
_SEGMENT_SPLIT = re.compile(r"&&|\|\||\|&|;|\||\n|(?<![<>&])&(?![&>])")

# Leading command WRAPPERS that delegate to a real command (Finding 2).  A
# segment beginning with a run of these still counts as an ``rm`` invocation if
# ``rm`` is what they ultimately run, so they are stripped before the
# command-position-anchored _RM_RF_BLOCK / _RM_SAFE_OPERANDS check.  Covered:
#   sudo / doas            privilege escalation, INCLUDING flag-only options
#                          (``sudo -i``, ``sudo --preserve-env``, ``doas -n``)
#   time                   timing wrapper
#   nice [-n N]            scheduling-priority wrapper
#   env VAR=val ...        environment-setting wrapper (zero or more assignments)
# The sudo/doas ``(?:\s+-{1,2}\S+)*`` tail consumes only FLAG tokens (those
# starting with ``-``); it deliberately does NOT consume a flag's separate value
# argument, so ``sudo -u <user> rm`` (where ``<user>`` is the arg to ``-u``) is a
# DOCUMENTED residual gap.  Consuming the value generically is unsafe: it would
# swallow ``rm`` itself in ``sudo -i rm`` (a value-less flag) and UNDER-block, so
# the value form is intentionally left as a best-effort gap rather than risk
# either a regression or over-blocking ``sudo <prog> <arg> ...``.
# This is a deliberately SMALL, best-effort set.  Wrappers OUTSIDE it (e.g.
# ``stdbuf``, ``xargs``, ``timeout``, ``setsid``, ``command``, arbitrary
# ``env <prog>``) are a residual gap, consistent with the documented
# variable-indirection / command-substitution gaps — anchoring is NOT claimed to
# be complete.  The anchored ``\d+`` for ``nice -n``, ``\S+=\S+`` for ``env`` and
# the single-star ``(?:\s+-{1,2}\S+)*`` for sudo/doas keep this linear.
_LEADING_WRAPPERS = re.compile(
    r"^\s*(?:(?:"
    r"sudo(?:\s+-{1,2}\S+)*"      # sudo + flag-only options (-i, --preserve-env)
    r"|doas(?:\s+-{1,2}\S+)*"     # doas + flag-only options (-n)
    r"|time"
    r"|nice(?:\s+-n\s+\d+)?"
    r"|env(?:\s+\S+=\S+)*"
    r")\s+)+",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Command vs. data: heredoc bodies and quoted literals
# ---------------------------------------------------------------------------
# A heredoc body or a quoted phrase is data the command receives, not a command
# the shell runs. Matching patterns against it made a Terraform plan or a script
# that merely MENTIONS ``chmod 777`` or a destructive SQL statement look
# dangerous, and since heredocs were the usual way around guard_write the two
# guards multiplied.

_QUOTED = re.compile(r"""'[^']*'|"(?:\\.|[^"\\])*\"""")

# A heredoc operator: << or <<- followed by an optionally quoted delimiter.
# The lookarounds keep the herestring operator <<< out.
_HEREDOC_OP = re.compile(
    r"""(?<!<)<<(?!<)(-?)\s*(?:'([^']*)'|"([^"]*)"|\\?([A-Za-z_][\w.-]*))"""
)


def _blank_quotes(line):
    """Replace quoted strings with same-length filler so operators inside
    quotes are not mistaken for real ones (positions are preserved)."""
    return _QUOTED.sub(lambda m: "_" * len(m.group(0)), line)


def split_heredocs(cmd):
    """Return (code, heredoc_count): *cmd* without heredoc bodies.

    The line holding the ``<<DELIM`` operator stays, so callers still see that
    the command reads a heredoc; the body lines up to the closing delimiter are
    dropped. Operators inside quotes are ignored, so ``echo "<<X"`` does not
    swallow the following lines. An unterminated body runs to the end, as in
    the shell.
    """
    out, pending, count = [], [], 0
    for line in cmd.split("\n"):
        if pending:
            strip_tabs, delim = pending[0]
            candidate = line.lstrip("\t") if strip_tabs else line
            if candidate == delim:
                pending.pop(0)
            continue
        out.append(line)
        for m in _HEREDOC_OP.finditer(_blank_quotes(line)):
            # Re-read the operator from the original line: blanking only
            # touched quoted text, so a quoted delimiter ('EOF') is restored.
            g = _HEREDOC_OP.match(line, m.start()) or m
            if g.group(2) is not None:
                delim = g.group(2)
            elif g.group(3) is not None:
                delim = g.group(3)
            else:
                delim = g.group(4)
            pending.append((g.group(1) == "-", delim))
            count += 1
    return "\n".join(out), count


def _unquote_words(code):
    """Quoted single words become bare words (``"main"`` -> ``main``); quoted
    phrases (anything with whitespace) are blanked: they are messages, prompts
    or source code passed as an argument, not commands. An ``&`` inside a
    quoted word, or escaped with a backslash, is part of that word, so it
    becomes ``_`` and does not split the segment the rules read
    (``git push -f "https://x?a=1&b=2" main`` is one push)."""

    def repl(m):
        inner = m.group(0)[1:-1]
        if inner and not any(c.isspace() for c in inner):
            return inner.replace("&", "_")
        return '""'

    return _QUOTED.sub(repl, code).replace("\\&", "\\_")


# ---------------------------------------------------------------------------
# Where does the command write? Redirections and tee, judged by _policy
# ---------------------------------------------------------------------------
# The rule of gold: judge the destination file, not the tool that writes it. A
# redirection target or a tee argument goes through the same _policy.decide as a
# Write. What changes is who produced the bytes:
#   * agent content -- a heredoc (<<, <<-), a herestring (<<<), echo or printf:
#     the same decision as Write (``cat <<EOF > .env`` is a deny);
#   * program output -- anything else (``./tool.py > .env``,
#     ``sops -d x | tee .env``): an ask on a protected name, because the secret
#     never passed through the agent but the destination is sensitive.
# A target outside every write root is a deny either way. What a script does
# inside (open(".env", "w") in Python) is invisible here, by design.

_OPERATORS = (
    "&>>", "&&", "||", "|&", ">>", ">|", ">&", "<<<", "<<", "<&", "&>",
    ">", "<", "|", ";", "&", "(", ")",
)
_SEPARATORS = frozenset({"&&", "||", ";", "&", "(", ")"})
_PIPES = frozenset({"|", "|&"})
_REDIRECT_OUT = frozenset({">", ">>", ">|", "&>", "&>>"})
_AGENT_PRODUCERS = frozenset({"echo", "printf"})
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_UNRESOLVABLE = set("$`*?[{")


def _split_punct(tok):
    """shlex groups adjacent punctuation (``)>``); split it into operators."""
    out, i = [], 0
    while i < len(tok):
        for op in _OPERATORS:
            if tok.startswith(op, i):
                out.append(op)
                i += len(op)
                break
        else:
            out.append(tok[i])
            i += 1
    return out


def _tokens(line):
    lex = shlex.shlex(line, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    out = []
    for tok in lex:
        if tok and all(c in "();<>|&" for c in tok):
            out.extend(_split_punct(tok))
        else:
            out.append(tok)
    return out


def _logical_lines(code):
    """Split *code* at the line breaks the shell sees: a line break inside
    quotes belongs to the quoted word (``bash -c '<newline>...'``).

    One linear pass reads quotes, backslash escapes and comments the way the
    tokenizer does (shlex in POSIX mode, where ``#`` starts a comment). A
    backslash before a line break does not join the lines, as before. If a
    quote is still open at the end, the lines from the last logical line on
    are returned one by one, as they were read before this split existed.
    """
    lines, start, state, i, n = [], 0, None, 0, len(code)
    while i < n:
        c = code[i]
        if state == "'":
            if c == "'":
                state = None
        elif state == '"':
            if c == "\\":
                i += 1
            elif c == '"':
                state = None
        elif c == "\n":
            lines.append(code[start:i])
            start = i + 1
        elif c in "'\"":
            state = c
        elif c == "\\" and code[i + 1 : i + 2] != "\n":
            i += 1
        elif c == "#":
            end = code.find("\n", i)
            i = n if end == -1 else end
            continue
        i += 1
    if state is None:
        lines.append(code[start:])
    else:
        lines.extend(code[start:].split("\n"))
    return lines


def _sequence(code, per_line=False):
    """Yield the command in order: ("pipeline", [stage tokens, ...]) and
    ("sep", operator) for && || ; & ( ), with "\\n" after every line. Lines
    that shlex cannot parse (unbalanced quotes) are skipped: this layer is a
    speed-bump, and the pattern rules above still saw them. *per_line*
    reads every physical line on its own, as before quoted words could span
    lines."""
    for line in code.split("\n") if per_line else _logical_lines(code):
        try:
            toks = _tokens(line)
        except ValueError:
            continue
        pipeline, stage = [], []
        for t in toks:
            if t in _SEPARATORS:
                if stage:
                    pipeline.append(stage)
                if pipeline:
                    yield "pipeline", pipeline
                yield "sep", t
                pipeline, stage = [], []
            elif t in _PIPES:
                pipeline.append(stage)
                stage = []
            else:
                stage.append(t)
        if stage:
            pipeline.append(stage)
        if pipeline:
            yield "pipeline", pipeline
        yield "sep", "\n"


def _pipelines(code, per_line=False):
    """Yield each pipeline as a list of stages (lists of tokens)."""
    for kind, value in _sequence(code, per_line):
        if kind == "pipeline":
            yield value


def _strip_wrappers(words):
    """Drop leading assignments and the wrappers guard_bash already knows
    (sudo/doas with flag options, time, nice [-n N], env [VAR=val ...])."""
    i = 0
    while i < len(words):
        w = words[i]
        base = os.path.basename(w)
        if _ASSIGNMENT.match(w):
            i += 1
        elif base in ("sudo", "doas", "env"):
            i += 1
            while i < len(words) and (words[i].startswith("-") or _ASSIGNMENT.match(words[i])):
                i += 1
        elif base == "time":
            i += 1
        elif base == "nice":
            i += 1
            if i + 1 < len(words) and words[i] == "-n":
                i += 2
        else:
            break
    return words[i:]


class _Stage:
    __slots__ = ("first", "cmd", "args", "targets", "agent")

    def __init__(self, tokens):
        words, targets, agent = [], [], False
        i = 0
        while i < len(tokens):
            t = tokens[i]
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            if t in _REDIRECT_OUT:
                if words and words[-1] in ("1", "2"):
                    words.pop()  # the fd number of 2> / 1>>
                if nxt is not None:
                    targets.append(nxt)
                i += 2
                continue
            if t == ">&":
                if words and words[-1] in ("1", "2"):
                    words.pop()
                if nxt is not None and not (nxt.isdigit() or nxt == "-"):
                    targets.append(nxt)  # csh-style ">& file"
                i += 2
                continue
            if t in ("<<", "<<<"):
                agent = True
                i += 2
                continue
            if t in ("<", "<&"):
                i += 2
                continue
            words.append(t)
            i += 1
        self.first = words[0] if words else ""  # before any wrapper is stripped
        words = _strip_wrappers(words)
        self.cmd = os.path.basename(words[0]) if words else ""
        self.args = words[1:]
        self.targets = targets
        self.agent = agent or self.cmd in _AGENT_PRODUCERS


def _stages(code, per_line=False):
    for pipeline in _pipelines(code, per_line):
        yield [_Stage(st) for st in pipeline]


def _expand(tok):
    """*tok* with ~ and $HOME expanded, or None when it cannot be known
    statically (variables other than $HOME, globs, command substitution)."""
    if not tok or tok == "-" or tok.startswith("/dev/"):
        return None
    home = os.path.expanduser("~")
    if tok == "~" or tok.startswith("~/"):
        tok = home + tok[1:]
    for var in ("${HOME}", "$HOME"):
        if tok == var or tok.startswith(var + "/"):
            tok = home + tok[len(var):]
            break
    if any(c in _UNRESOLVABLE for c in tok):
        return None
    return tok


def _resolve(tok, cwd):
    """Absolute path for a shell word, or None when it cannot be known
    statically: see ``_expand``, or a relative word while *cwd* is None.

    The kernel resolves ``..`` from the physical directory, so a relative word
    with a ``..`` part is joined to the real path of *cwd*: after
    ``cd projects/<repo>``, ``../x`` lies beside the real repo.
    """
    tok = _expand(tok)
    if tok is None:
        return None
    if not os.path.isabs(tok):
        if cwd is None:
            return None
        if ".." in re.split(r"[/\\]", tok):
            return _physical_join(cwd, tok)
        tok = os.path.join(cwd, tok)
    return os.path.abspath(tok)


def _physical_join(cwd, tok):
    """*cwd*/*tok* the way the kernel walks it: every ``..`` leaves the real
    directory reached so far. ``realpath`` runs only on a path that is not
    real yet, so a long run of parts stays linear."""
    if os.path.isabs(tok):
        drive, tok = os.path.splitdrive(tok)
        cur, real = drive + os.sep, True
    else:
        cur, real = cwd, False
    for part in re.split(r"[/\\]+", tok):
        if part in ("", "."):
            continue
        if part == "..":
            cur = os.path.dirname(cur if real else os.path.realpath(cur))
            real = True
        else:
            cur, real = os.path.join(cur, part), False
    return os.path.abspath(cur)


def _needs_cwd(tok):
    """True if *tok* is a relative path the shell resolves against its cwd."""
    tok = _expand(tok)
    return tok is not None and not os.path.isabs(tok)


def _payload_cwd(payload):
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd and "\x00" not in cwd and os.path.isabs(cwd):
        return cwd
    return os.getcwd()


class _Dirs(collections.namedtuple("_Dirs", "cands unknown")):
    """The directories the shell may be in at one point of a command.

    ``cands`` are the candidates, in the order they appeared; a relative path
    is judged from each of them and the strictest decision wins. ``unknown``
    is True when a cd made the real directory impossible to know: then a plain
    relative redirection or tee target is denied, while the ln rule and the
    guard-file verbs still judge every candidate (unknown never erases).
    """

    __slots__ = ()

    def union(self, other):
        return _capped(self.cands + other.cands, self.unknown or other.unknown)


_MAX_CANDIDATE_DIRS = 8


def _capped(cands, unknown):
    """_Dirs of *cands* without duplicates; past the cap, the first ones are
    kept and the directory is unknown."""
    unique = tuple(dict.fromkeys(cands))
    if len(unique) > _MAX_CANDIDATE_DIRS:
        return _Dirs(unique[:_MAX_CANDIDATE_DIRS], True)
    return _Dirs(unique, unknown)


class _Context:
    """Where the structural rules stand while they read a command.

    ``dirs`` are the directories relative paths resolve against (a _Dirs).
    ``depth`` counts the ``sh -c`` strings the command is nested in (0 for the
    command the tool received).
    """

    __slots__ = ("dirs", "depth", "floor")

    def __init__(self, dirs, depth=0, floor=None):
        self.dirs = dirs
        self.depth = depth
        self.floor = floor if floor is not None else dirs.cands[0]


def _floored(dirs, floor):
    """*dirs* plus the payload cwd: the guard-file and mount-link rules always
    judge from it too, so a cd can never lower their verdict."""
    return _Dirs(tuple(dict.fromkeys(dirs.cands + (floor,))), dirs.unknown)


# Where an earlier cd leaves the shell (#62). The pipelines are walked in order
# and the directories are carried along. A cd counts only as a whole simple
# command (a cd inside a pipeline runs in a subshell), and ( ... ) scopes it,
# which also covers $( ... ).
#   * Inside one && chain a cd succeeded, or nothing after it ran: one
#     directory. When the chain ends at ; a line break, & or ||, any cd of it
#     may have failed, so what follows is judged from every directory the
#     chain went through (option A), ``cd X || exit [n]`` included: the
#     line may sit in a body that never runs, or in a subshell. A foreground
#     ``|| exit`` only keeps the cd from counting as unknown. The per-line
#     reading of a multi-line quote does not track cd (it is dev's reading).
#   * The directory becomes unknown after a cd whose operand is not a literal,
#     cd -, more than one operand, pushd, popd, and a cd joined to its
#     neighbour by any other || or followed by &. Unknown never erases: the
#     candidates known before it stay candidates.
#   * A relative cd moves every candidate; an absolute one, inside a chain,
#     makes the directory known again.
_CD_OPTIONS = frozenset({"-L", "-P", "-e", "-@"})
_DIRECTORY_STACK_CMDS = frozenset({"pushd", "popd"})


def _cd_operand(args):
    """(word, physical) for ``cd <args>``: the expanded operand (home when
    there is none), or None when it cannot be known."""
    operands, physical = list(args), False
    while operands and operands[0] in _CD_OPTIONS:
        physical = operands[0] == "-P" or (physical and operands[0] != "-L")
        operands.pop(0)
    if operands and operands[0] == "--":
        operands.pop(0)
    if not operands:
        return os.path.expanduser("~"), physical
    if len(operands) > 1:
        return None, physical
    tok = _expand(operands[0])
    if tok is None or (tok.startswith("~") and tok != "~"):
        return None, physical  # a variable, glob, substitution or ~user
    return tok, physical


def _cd_destination(tok, physical, cwd):
    """Where ``cd tok`` from *cwd* leads. The operand is chained logically, as
    ``cd`` (``-L``) does: ``a/..`` is the directory that holds ``a``, even
    when ``a`` is a symlink. ``-P`` resolves symlinks, like the shell."""
    if physical:
        return os.path.realpath(_physical_join(cwd, tok))
    return os.path.abspath(os.path.join(cwd, tok))


def _after_cd(st, dirs, uncertain):
    """The directories after the simple command *st* run from *dirs*;
    *uncertain* when the cd is joined to its neighbour by || or followed by &."""
    # Only the shell's own cd moves the shell: env cd, sudo cd, /usr/bin/cd,
    # command cd and the like run or reach something else.
    if st.first in _DIRECTORY_STACK_CMDS:
        return _Dirs(dirs.cands, True)
    if st.first != "cd":
        return dirs
    tok, physical = _cd_operand(st.args)
    if tok is None:
        return _Dirs(dirs.cands, True)
    dests = tuple(_cd_destination(tok, physical, c) for c in dirs.cands)
    if uncertain or (dirs.unknown and not os.path.isabs(tok)):
        return _capped(dirs.cands + dests, True)
    return _capped(dests, False)


def _leaves_on_failure(items, n):
    """True if the item at *n* is ``||`` followed by ``exit [n]``, not sent to
    the background: then the cd before it is not made unknown, though what
    follows is still judged from both directories. (``return`` does not leave
    a top-level shell, and ``cd X || exit 1 &`` runs in a background
    subshell.)"""
    if n + 1 >= len(items) or items[n] != ("sep", "||") or items[n + 1][0] != "pipeline":
        return False
    stages = items[n + 1][1]
    if len(stages) != 1 or (n + 2 < len(items) and items[n + 2] == ("sep", "&")):
        return False
    st = _Stage(stages[0])
    return st.cmd == "exit" and len(st.args) <= 1


def _located_pipelines(code, ctx, per_line=False):
    """Yield (stages, dirs) for every pipeline of *code*, with the directories
    its relative paths resolve against (a _Dirs)."""
    items = list(_sequence(code, per_line))
    cur = chain = ctx.dirs
    saved, before = [], None
    for n, (kind, value) in enumerate(items):
        if kind == "sep":
            if value == "(":
                saved.append((cur, chain))
                chain = cur
            elif value == ")":
                if saved:
                    cur, chain = saved.pop()
            elif value != "&&":
                cur = chain  # ; newline & ||: any cd of the chain may have failed
            before = value
            continue
        stages = [_Stage(st) for st in value]
        yield stages, cur
        if len(stages) == 1 and not per_line:
            after = items[n + 1][1] if n + 1 < len(items) else None
            uncertain = before == "||" or (after == "||" and not _leaves_on_failure(items, n + 1)) or after == "&"
            cur = _after_cd(stages[0], cur, uncertain)
            chain = chain.union(cur)
        before = None


def _relative_paths(tok, dirs):
    """The absolute paths *tok* may name from *dirs*: one for an absolute
    word, one per candidate for a relative one, none when it cannot be known."""
    if not _needs_cwd(tok):
        path = _resolve(tok, None)
        return [path] if path else []
    return list(dict.fromkeys(_resolve(tok, c) for c in dirs.cands))


def _write_targets(located):
    """Yield (token, agent_content, dirs) for every redirection and tee
    target, with the directories the shell may resolve it against."""
    for stages, dirs in located:
        previous_agent = False
        for st in stages:
            for tok in st.targets:
                yield tok, st.agent, dirs
            if st.cmd == "tee":
                for tok in st.args:
                    if not tok.startswith("-"):
                        yield tok, previous_agent, dirs
            previous_agent = st.agent


def _target_decisions(policy, tok, agent, dirs, payload, ws_root, floor):
    """Decisions for a write target *tok* the shell may resolve from *dirs*:
    a guard file is denied, anything else goes through the write policy. A
    plain relative target under an unknown directory is denied. The guard
    files are also judged from the payload cwd (*floor*)."""
    if dirs.unknown and _needs_cwd(tok):
        return [_unknown_cwd_denial(policy, tok)]
    out = []
    if any(policy.is_guard_target(p, ws_root) for p in _relative_paths(tok, _floored(dirs, floor))):
        out.append(policy.deny(_guard_message(tok)))
    for path in _relative_paths(tok, dirs):
        if policy.is_guard_target(path, ws_root):
            out.append(policy.deny(_guard_message(tok)))
        else:
            out.append(_target_decision(policy, tok, path, agent, payload, ws_root))
    return out


def _unknown_cwd_denial(policy, tok):
    return policy.deny(
        f"Blocked: shell output to '{tok}' after a `cd` whose directory cannot be "
        f"known here (a variable, glob or substitution, `cd -`, more than one "
        f"operand, pushd/popd, or a cd joined by || or &). Write the target as "
        f"an absolute path.",
        policy.PERIMETER,
    )


def _target_decision(policy, tok, path, agent, payload, ws_root):
    d = policy.decide("Write", {"file_path": path}, payload, ws_root)
    if d.kind == policy.ALLOW:
        return d
    if d.scope == policy.PERIMETER:
        return policy.deny(f"Blocked: shell output to '{tok}'. {d.reason}", policy.PERIMETER)
    if agent:
        return d  # same decision and message as a Write of that content
    return policy.ask(
        f"Program output redirected to a protected file ('{tok}'). {d.reason} "
        f"The content does not pass through the agent, so this is a confirmation, "
        f"not a block."
    )


# Write verbs that must not touch the guard files (#44, Bash side). Reading them
# (cat, grep, rg, git diff, pytest) stays allowed.
_GUARD_WRITE_CMDS = frozenset({"cp", "mv", "rm", "chmod", "truncate", "install", "patch", "tee"})


def _writes_operands(st):
    """True if this stage's command writes to (some of) its operands."""
    if st.cmd in _GUARD_WRITE_CMDS:
        return True
    if st.cmd == "sed":
        return any(
            a.startswith("--in-place")
            or (a.startswith("-") and not a.startswith("--") and "i" in a[1:])
            for a in st.args
        )
    if st.cmd == "git" and st.args:
        sub = st.args[0]
        return (sub == "checkout" and "--" in st.args) or sub == "restore"
    return False


def _guard_message(tok):
    return (
        f"Blocked: this command would modify the guard file '{tok}'. The guards "
        f"and the workspace settings can only change through Write/Edit, where "
        f"the user confirms each change. Ask the user if this change is intended."
    )


def _ln_destination(st, cwd):
    """Where an ``ln`` invocation creates its link(s), as an absolute path."""
    target_dir, operands, args, i = None, [], st.args, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            operands.extend(args[i + 1:])
            break
        if a == "--target-directory" or (a.startswith("-") and not a.startswith("--") and a.endswith("t")):
            target_dir = args[i + 1] if i + 1 < len(args) else None
            i += 2
            continue
        if a.startswith("--target-directory="):
            target_dir = a.split("=", 1)[1]
        elif a.startswith("-t") and len(a) > 2:
            target_dir = a[2:]
        elif not a.startswith("-"):
            operands.append(a)
        i += 1
    if target_dir:
        return _resolve(target_dir, cwd)
    if len(operands) >= 2:
        return _resolve(operands[-1], cwd)
    if len(operands) == 1 and cwd is not None:
        return os.path.abspath(cwd)
    return None


def _is_mount_folder_target(path, ws_root, policy):
    """True if *path* is <ws>/projects/... or <ws>/mesh/... (either identity)."""
    bases = []
    for ws in {os.path.abspath(ws_root), os.path.realpath(ws_root)}:
        bases += [os.path.join(ws, "projects"), os.path.join(ws, "mesh")]
    idents = {os.path.abspath(path), os.path.realpath(path)}
    return any(policy.is_under(i, b) for i in idents for b in bases)


def _command_decisions(located, ws_root, policy, floor):
    """ln into the mount folders, and write verbs on the guard files, judged
    from the tracked directories and always from the payload cwd (*floor*)."""
    out = []
    for stages, tracked in located:
        dirs = _floored(tracked, floor)
        for st in stages:
            dests = {_ln_destination(st, c) for c in dirs.cands} if st.cmd == "ln" else ()
            if any(d and _is_mount_folder_target(d, ws_root, policy) for d in dests):
                out.append(
                    policy.deny(
                        "Blocked: `ln` into projects/ or mesh/. Those folders hold "
                        "the mounts mAIcelium manages, and a hand-made link there "
                        "becomes a write root. Mount repos with `mai add <name> "
                        "<path>`, layers with `mai add-layer <name> <path>` and MCP "
                        "sources with `mai add-mcp <path>`."
                    )
                )
            if _writes_operands(st):
                for tok in st.args:
                    if tok.startswith("-"):
                        continue
                    if any(policy.is_guard_target(p, ws_root) for p in _relative_paths(tok, dirs)):
                        out.append(policy.deny(_guard_message(tok)))
    return out


# A command string passed to a shell with -c (#59) is a command in its own
# right: it goes through the whole evaluation, patterns and structure, starting
# in the directory tracked where the shell runs, read exactly as a command the
# tool received (a $VAR inside a word is the usual per-word gap). Only a string
# that is nothing but an expansion ($CMD, ${CMD}, $(...), `...`) is not read:
# the command it runs is not in the text.
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_LONE_EXPANSION = re.compile(r"\s*(?:\$(?:\w+|[@*#?$!-])|\$\{[^}]*\}|`[^`]*`)\s*")


def _is_lone_expansion(text):
    """True if *text* is one expansion and nothing else: $VAR, ${...}, one
    backtick pair, or one ``$( ... )`` whose closing parenthesis (nested ones
    counted) is the last non-space character."""
    if _LONE_EXPANSION.fullmatch(text):
        return True
    body = text.strip()
    if not body.startswith("$("):
        return False
    depth = 0
    for i, c in enumerate(body):
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i == len(body) - 1
    return False
_SHELL_OPTIONS_WITH_VALUE = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})
_MAX_SHELL_DEPTH = 3


def _shell_command_string(st):
    """The command string of ``sh -c <string>`` (or bash, zsh, dash, ksh with
    -c alone or in a cluster such as -lc), or None."""
    if st.cmd not in _SHELLS:
        return None
    args, i, has_c = st.args, 0, False
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1
            break
        if a in _SHELL_OPTIONS_WITH_VALUE:
            i += 2
            continue
        if a.startswith("--"):
            i += 1
            continue
        if len(a) > 1 and a[0] in "-+":
            has_c = has_c or (a[0] == "-" and "c" in a[1:])
            # A cluster such as -eo takes the value of its o, like -o.
            i += 2 if ("o" in a[1:] or "O" in a[1:]) else 1
            continue
        break
    if has_c and i < len(args):
        return args[i]
    return None


def _nested_decisions(located, payload, ws_root, policy, ctx):
    out = []
    for stages, dirs in located:
        for st in stages:
            inner = _shell_command_string(st)
            if inner is None or _is_lone_expansion(inner):
                continue
            if ctx.depth >= _MAX_SHELL_DEPTH:
                out.append(
                    policy.deny(
                        f"Blocked: `{st.cmd} -c` nested more than {_MAX_SHELL_DEPTH} "
                        f"levels deep is too deep to analyse. Run the inner "
                        f"command directly."
                    )
                )
                continue
            nested = _Context(dirs, ctx.depth + 1, ctx.floor)
            out.append(_evaluate(inner, payload, ws_root, policy, None, nested))
    return out


def structural_decisions(code, payload, ws_root, policy, dialect=None, ctx=None):
    """Decisions for where *code* (heredoc bodies already removed) writes.

    *ctx* is the evaluation context; by default the payload ``cwd`` at depth 0.
    """
    if ctx is None:
        ctx = _Context(_Dirs((_payload_cwd(payload),), False))
    out = []
    for per_line in _readings(code):
        located = list(_located_pipelines(code, ctx, per_line))
        out.extend(_command_decisions(located, ws_root, policy, ctx.floor))
        if not per_line:
            out.extend(_nested_decisions(located, payload, ws_root, policy, ctx))
        for tok, agent, dirs in _write_targets(located):
            out.extend(_target_decisions(policy, tok, agent, dirs, payload, ws_root, ctx.floor))
        if dialect is not None:
            out.extend(_dialect_decisions(located, payload, ws_root, policy, dialect, ctx.floor))
    return out


def _readings(code):
    """The readings of *code* to judge: the logical lines, and, when a quoted
    word spans lines, also every physical line on its own (the reading before
    quoted words could span lines). The strictest decision wins, so a quote
    that spans lines never lowers a verdict; ``-c`` strings are read in the
    logical reading only."""
    if _logical_lines(code) == code.split("\n"):
        return (False,)
    return (False, True)


# ---------------------------------------------------------------------------
# A shell dialect's own forms (PowerShell cmdlets, #117)
# ---------------------------------------------------------------------------
# The dialect module reads each stage's words and names what the stage writes,
# links or removes; the decisions below are the same as for the POSIX forms.
# They only add to the list that ``policy.strictest`` reduces, so they can only
# tighten what the rules above decided.

_LINK_MOUNT_MESSAGE = (
    "Blocked: a link (New-Item -ItemType SymbolicLink, Junction or HardLink) into "
    "projects/ or mesh/. Those folders hold the mounts mAIcelium manages. Mount "
    "repos with `mai add <name> <path>`, layers with `mai add-layer <name> <path>` "
    "and MCP sources with `mai add-mcp <path>`."
)


def _dialect_readings(pipelines, dialect):
    """Yield (reading, previous stage's agent flag) for every stage."""
    for stages in pipelines:
        previous_agent = False
        for st in stages:
            yield dialect.stage_reading([st.cmd] + st.args), previous_agent
            previous_agent = st.agent


def _dialect_reading_decisions(reading, previous_agent, dirs, payload, ws_root, policy, floor):
    out = []
    floored = _floored(dirs, floor)
    for tok in reading.links:
        if any(_is_mount_folder_target(p, ws_root, policy) for p in _relative_paths(tok, floored)):
            out.append(policy.deny(_LINK_MOUNT_MESSAGE))
    for tok in reading.operands:
        if any(policy.is_guard_target(p, ws_root) for p in _relative_paths(tok, floored)):
            out.append(policy.deny(_guard_message(tok)))
    agent = reading.agent or previous_agent
    for tok in reading.writes:
        out.extend(_target_decisions(policy, tok, agent, dirs, payload, ws_root, floor))
    return out


def _dialect_decisions(located, payload, ws_root, policy, dialect, floor):
    out = []
    for stages, dirs in located:
        for reading, previous_agent in _dialect_readings([stages], dialect):
            out.extend(_dialect_reading_decisions(reading, previous_agent, dirs, payload, ws_root, policy, floor))
    return out


# Operands a recursive Remove-Item must not get, read as whole tokens (lower
# case, / separators). C:/Users and its direct children are blocked, not what
# lies deeper, because a Windows workspace itself lives under C:/Users/<name>.
_DANGEROUS_REMOVAL = re.compile(
    r"(?:\.|\.\.|\./|\.\./|\*|\./\*|~|~/|~/\*|\$home|\$home/|\$home/\*|/+|/+\*"
    r"|[a-z]:/*\*?"
    r"|[a-z]:/+windows(?:/.*)?"
    r"|[a-z]:/+users(?:/+[^/]*)?/*"
    r"|/+(?:" + _PROT_NONROOT_NAMES + r")(?:/.*)?)"
)


def _dangerous_removals(code, dialect):
    """Operands of a recursive Remove-Item (or alias) that hit a dangerous target."""
    return [
        tok
        for per_line in _readings(code)
        for reading, _ in _dialect_readings(_stages(code, per_line), dialect)
        for tok in reading.removals
        if _DANGEROUS_REMOVAL.fullmatch(tok.lower())
    ]


def _segments(cmd):
    """Yield each segment of *cmd* the way the pattern rules see it.

    The lower-cased command is split on separators (``_SEGMENT_SPLIT``); each
    segment has its whitespace collapsed, a trailing space appended (so
    operand-terminating lookaheads still fire at end of segment) and its
    leading wrappers stripped (``_LEADING_WRAPPERS``), so a command-position
    anchor sees the real command token.
    """
    for segment in _SEGMENT_SPLIT.split(cmd.lower()):
        seg_norm = " ".join(segment.split()) + " "
        yield _LEADING_WRAPPERS.sub("", seg_norm, count=1)


def _command_is_dangerous(cmd):
    """Return True if any segment of *cmd* is a blockable rm -rf invocation.

    The raw (lower-cased) command is split into segments on command separators
    and EACH segment is evaluated independently.  Within a segment, leading
    command wrappers (``sudo`` / ``doas`` with their flag-only options,
    ``time``, ``nice [-n N]``, ``env VAR=val ...``) are stripped, then the
    command-position-anchored ``_RM_RF_BLOCK`` must match AND
    ``_RM_SAFE_OPERANDS`` must not.  Because the block pattern is anchored at the
    (post-wrapper) segment start — allowing only an optional ``/``-terminated
    path prefix before ``rm`` — ``rm -rf`` is treated as dangerous only when
    ``rm`` (possibly via a full path like ``/bin/rm``) is the command actually
    being run.

    A single dangerous segment blocks the whole command regardless of how many
    safe segments accompany it; conversely the safe-operand allowlist can only
    waive the block within the segment it appears in.

    Consequences (all intentional):
      * ``git rm -rf src`` / ``cd app && rm -rf dist`` stay allowed.
      * ``git commit -m "...rm -rf /..."``, ``grep "rm -rf /" .`` and other
        commands that merely CONTAIN the literal string ``rm -rf /...`` in a
        quoted argument are allowed (the segment's command is git/grep/...,
        not rm) — Finding 2.
      * ``sudo rm -rf /`` / ``doas rm -rf /`` still block (wrappers stripped),
        as do their flagged forms ``sudo -i rm -rf /`` /
        ``sudo --preserve-env rm -rf /`` / ``doas -n rm -rf /``.
      * ``/bin/rm -rf /`` / ``/usr/bin/rm -rf /etc`` block (full path to rm);
        ``/bin/rm -rf node_modules`` stays allowed (safe operand).
      * Wrappers beyond the listed set, a sudo/doas flag taking a SEPARATE value
        argument (``sudo -u root rm``), and GNU long flags are residual
        best-effort gaps (see module docstring).
    """
    return any(
        _RM_RF_BLOCK.search(seg_cmd) and not _RM_SAFE_OPERANDS.search(seg_cmd)
        for seg_cmd in _segments(cmd)
    )


# Force push to main/master, judged per segment on real words. A push forces
# with -f (alone or in a cluster such as -uf), any --force* option, or a "+" on
# a refspec, which forces that refspec only. The destination is the dst of
# src:dst (the whole refspec when it has no colon) without refs/heads/. Every
# word that is not an option is read as a refspec, the repository included,
# which errs on the side of blocking.
_PROTECTED_BRANCHES = frozenset({"main", "master"})

# git's global options that take their value as the next word. Lower-cased,
# so "-c" stands for both -c and -C.
_GIT_OPTIONS_WITH_VALUE = frozenset(
    {"-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source"}
)


def _git_push_args(words):
    """The arguments of the first ``git [global options] push`` in *words*,
    to the end of the segment, or None.

    A later push's arguments are a suffix of these, and the push rules only
    fire on more arguments, so reading the first push is enough. Reading every
    push over the rest of the segment made the work grow with the square of
    the number of pushes.
    """
    for i, word in enumerate(words):
        if os.path.basename(word) != "git":
            continue
        j = i + 1
        while j < len(words) and words[j].startswith("-"):
            j += 2 if words[j] in _GIT_OPTIONS_WITH_VALUE else 1
        if j < len(words) and words[j] == "push":
            return words[j + 1:]
    return None


def _is_force_option(arg):
    if arg.startswith("--"):
        return arg.startswith("--force")
    return arg.startswith("-") and "f" in arg[1:]


def _is_delete_option(arg):
    if arg.startswith("--"):
        return arg == "--delete"
    return arg.startswith("-") and "d" in arg[1:]


def _destination(spec):
    """The branch a refspec writes: the dst of src:dst without refs/heads/."""
    return spec.lstrip("+").rpartition(":")[2].removeprefix("refs/heads/")


def _forces_protected_branch(push_args):
    force = any(_is_force_option(a) for a in push_args)
    refspecs = [a for a in push_args if not a.startswith("-")]
    for spec in refspecs:
        if _destination(spec) in _PROTECTED_BRANCHES and (force or spec.startswith("+")):
            return True
    return False


def _deletes_protected_branch(push_args):
    """True if the push deletes main or master: --delete/-d naming it, or a
    refspec with an empty source (:main, +:main, :refs/heads/main)."""
    delete = any(_is_delete_option(a) for a in push_args)
    for spec in (a for a in push_args if not a.startswith("-")):
        if _destination(spec) not in _PROTECTED_BRANCHES:
            continue
        if delete or spec.lstrip("+").startswith(":"):
            return True
    return False


def _pushes(cmd):
    """Yield the arguments of every push in *cmd*, segment by segment.

    ``git`` may stand anywhere in its segment, not only at command position:
    ``(git push ...)``, ``then git push ...`` and ``timeout 60 git push ...``
    are pushes too, so parentheses and backticks are dropped first.
    """
    for segment in _segments(cmd):
        args = _git_push_args(re.sub(r"[()`]", " ", segment).split())
        if args is not None:
            yield args


def _is_force_push_to_protected_branch(cmd):
    """True if a segment of *cmd* force-pushes to main or master."""
    return any(_forces_protected_branch(args) for args in _pushes(cmd))


def _is_deletion_of_protected_branch(cmd):
    """True if a segment of *cmd* deletes main or master on the remote."""
    return any(_deletes_protected_branch(args) for args in _pushes(cmd))


_HOOK = "guard_bash"


def _get_root():
    """Resolve workspace root. Allow override via MAICELIUM_ROOT for tests."""
    env_root = os.environ.get("MAICELIUM_ROOT")
    if env_root:
        return env_root
    # bin/hooks/guard_bash.py -> root is 2 levels up from the file
    return os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    )


def _log_failure(reason):
    """Append a line to .claude/hook-failures.log."""
    root = _get_root()
    log_path = os.path.join(root, ".claude", "hook-failures.log")
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        ts = datetime.now(timezone.utc).isoformat()
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"{ts} {_HOOK} {reason}\n")
    except OSError:
        pass


def _deny(reason):
    """Print a deny decision (current hook output contract)."""
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


def _block(reason):
    _deny(reason)
    sys.exit(0)


def _evaluate(cmd, payload=None, ws_root=None, policy=None, dialect=None, ctx=None):
    """Run every block check against *cmd*.

    Calls ``_block`` (which exits 0 with a deny decision) on the first pattern
    match, otherwise returns the strictest structural decision (None without
    a policy).  Isolated from stdin handling so the caller can wrap it in a
    fail-closed guard (see ``main``). *ctx* is the evaluation context passed to
    the structural rules (default: the payload ``cwd`` at depth 0).
    """
    # Heredoc bodies are data: drop them before any pattern runs.
    cmd, _ = split_heredocs(cmd)
    code = cmd
    # Normalise: collapse whitespace, lowercase for pattern matching.
    # Append a trailing space so patterns anchored on a following whitespace
    # (e.g. "/ " or "~ ") still match when the command ends at the target.
    # ``norm`` keeps quoted text, because SQL is normally passed quoted to a
    # client (psql -c "..."); ``bare`` blanks quoted phrases for the rules that
    # only make sense on real command words (chmod, force push, mkfs/dd).
    norm = " ".join(cmd.lower().split()) + " "
    bare = " ".join(_unquote_words(cmd).lower().split()) + " "

    # -----------------------------------------------------------------------
    # Catastrophic deletion guard (rm -rf on dangerous targets)
    # -----------------------------------------------------------------------
    # Evaluated PER SEGMENT (Finding 2): the command is split on separators and
    # each segment is wrapper-stripped then checked at command position
    # (block-pattern matches AND safe-operand allowlist does not).  A safe
    # ``rm -rf dist`` can no longer waive the block on a dangerous ``rm -rf /``
    # in another segment.  ``git rm -rf src`` stays allowed because its segment's
    # command is ``git`` (the anchored block-pattern needs ``rm`` at command
    # position), ``cd app && rm -rf dist`` stays allowed because the only rm
    # segment hits the allowlist, and ``grep "rm -rf /" .`` stays allowed
    # because its command is ``grep`` (the literal string is just an argument).
    # See _command_is_dangerous for the full rationale.
    if _command_is_dangerous(cmd):
        _block(
            "Blocked: rm -rf on a protected or dangerous target. "
            "This is a best-effort guard — targets root, home, system dirs, "
            "or bare relative/wildcard operands. "
            "Real boundary: write-scope + guard_write.py + human review."
        )

    # SQL destruction
    if re.search(r"(drop\s+(table|database)|truncate\s+table)", norm):
        _block(
            "Blocked: destructive SQL command (DROP/TRUNCATE). "
            "Verify intent before executing."
        )

    # Force push to main/master
    if _is_force_push_to_protected_branch(bare):
        _block(
            "Blocked: force push to main/master. "
            "This rewrites shared history."
        )

    # Deleting main/master on the remote
    if _is_deletion_of_protected_branch(bare):
        _block(
            "Blocked: deleting main/master on the remote. "
            "This destroys shared history for everyone who uses the repository."
        )

    # Dangerous disk ops
    if re.search(r"(mkfs\.|>\s*/dev/sd|dd\s+if=.*/dev/)", bare):
        _block(
            "Blocked: low-level disk operation (mkfs/dd). "
            "This could destroy disk data."
        )

    # chmod 777
    if re.search(r"chmod\s+777", bare):
        _block(
            "Blocked: chmod 777 sets world-writable permissions. "
            "Use more restrictive permissions."
        )

    # Recursive Remove-Item on a dangerous target (PowerShell's rm -rf)
    if dialect is not None and _dangerous_removals(code, dialect):
        _block(
            "Blocked: recursive Remove-Item on a protected or dangerous target "
            "(a drive root, Windows, Users or a user folder, home, . .. or *). "
            "This is a best-effort guard. "
            "Real boundary: write-scope + guard_write.py + human review."
        )

    if policy is None:
        return None
    return policy.strictest(
        structural_decisions(code, payload or {}, ws_root, policy, dialect, ctx)
    )


def _read_command():
    """Return the command string, or None after denying malformed input."""
    try:
        data = json.loads(sys.stdin.read())
    except ValueError as e:
        _log_failure(f"stdin-parse-error: {e}")
        _deny(f"{_HOOK}: invalid hook input (not JSON); refusing.")
        return None
    if not isinstance(data, dict):
        _log_failure("stdin-not-object")
        _deny(f"{_HOOK}: invalid hook input (not an object); refusing.")
        return None
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        _deny(f"{_HOOK}: hook input has no tool_input object; refusing.")
        return None
    cmd = tool_input.get("command", "")
    if not isinstance(cmd, str):
        _deny(f"{_HOOK}: command is not a string; refusing.")
        return None
    return cmd, data


def main():
    # Fail closed: a legitimate block raises SystemExit (from _block), which
    # derives from BaseException and passes through untouched; any other
    # exception means the checks could not run, so the command is denied.
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import _policy
        import _powershell

        read = _read_command()
        if read and read[0]:
            cmd, data = read
            dialect = None
            if _powershell.applies(data.get("tool_name")):
                cmd = _powershell.normalise(cmd)
                dialect = _powershell
            decision = _evaluate(cmd, data, _get_root(), _policy, dialect)
            if decision is not None:
                _policy.emit(decision, data)
    except Exception as e:  # noqa: BLE001 - intentional broad fail-closed
        reason = f"{_HOOK} crashed: {type(e).__name__}: {e}"
        _log_failure(reason)
        _deny(f"Blocked: {reason}. Refusing as a safety measure.")
    sys.exit(0)


if __name__ == "__main__":
    main()
