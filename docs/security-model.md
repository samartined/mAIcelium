# Security model

How mAIcelium's PreToolUse hooks decide what an agent may write, and what they
deliberately leave to other layers.

The two hooks are `bin/hooks/guard_write.py` (Write, Edit, MultiEdit,
NotebookEdit) and `bin/hooks/guard_bash.py` (Bash, Cursor's `Shell` and Claude
Code's `PowerShell`). Both delegate file decisions
to one shared, standard-library-only module, `bin/hooks/_policy.py`.

## Threat model

**Defends against:** an agent that makes a mistake, or that content in a repo it
reads has manipulated, acting with the user's own permissions.

**Does not defend against:** the user themselves, or anyone with access to the
machine. Neither hook is a sandbox.

**Protects:**
- The agent only writes where the user has deliberately mounted something:
  - the workspace;
  - the repos linked under `projects/`, `mesh/layers/` and `mesh/mcp`;
  - the harness folders listed under [Write roots](#write-roots).
- Inside those, it does not touch secrets, `.git` internals, lockfiles, agent
  settings or the guards themselves.

**Deliberately not protected:** Bash is not a boundary. A program the agent runs
can write anywhere the user can. `guard_bash` is a speed-bump against obvious
mistakes, plus a check on the files a command visibly writes. See
[Residual risks](#residual-risks).

**Rule of gold:** judge the destination file, not the tool that writes it. The
same `.env` gets the same decision from `Write` and from `cat <<EOF > .env`.

## Hook stacking

Claude Code runs every hook registered for an event, and one deny is enough:
- the global hooks in `~/.claude/settings.json`;
- the hooks of the project the session was launched in, `.claude/settings.json`;
- the hooks of any `--settings` file.

No guard can relax another. mAIcelium's hooks are registered only in the
workspace's own `.claude/settings.json`. They apply to sessions launched in
mAIcelium and are **not** meant to be installed globally.

The hook commands use `"${CLAUDE_PROJECT_DIR:-.}"/…` paths, so they work from
any working directory, and fall back to the working directory when a runner does
not set `CLAUDE_PROJECT_DIR`. On Windows, Claude Code runs command hooks with Git Bash, so
`bin/py.sh` is the launcher there too. `bin/py.cmd` is for running the scripts
by hand from `cmd`. Both run the first of `python3`, `python` and `py -3` that
actually starts, not the first that exists: Windows' App execution aliases put
Microsoft Store stubs named `python3.exe` and `python.exe` on `PATH` that only
exit with an error, and a guard that cannot start blocks the tool call.

## Decision contract

Each hook prints at most one decision:

```json
{"hookSpecificOutput": {"hookEventName": "PreToolUse",
  "permissionDecision": "deny" | "ask", "permissionDecisionReason": "..."}}
```

- **Allow prints nothing.** An explicit `"allow"` would skip Claude Code's own
  permission prompts, which is not the guard's call.
- **Ask needs a human.** In `claude -p` and in the `dontAsk` permission mode
  there is nobody to confirm, so `ask` behaves as deny. That is expected.
- **Both hooks fail closed.** Invalid stdin or any unexpected exception produces
  a deny with the reason, logged to `.claude/hook-failures.log`.
- **A guard that does not run blocks too.** Both guard entries set
  `"onFailure": "block"`, so a guard that cannot start, exits with a code other
  than 0 or 2, or hits its 10 s timeout blocks the tool call instead of letting
  it through. Claude Code needs v2.1.295 or later for this; older versions treat
  those failures as non-blocking. The SessionStart sync does not set it: a
  failed sync must not stop the session.
- **Every deny says what to do instead:** mount the repo, use the scratchpad,
  confirm the ask, use the package manager, or `mai sync`.

## The write pipeline (`_policy.decide`)

1. **Take the target path:** `file_path`, or `notebook_path` for NotebookEdit.
   A missing, relative or unrepresentable path is a deny. Unrepresentable means
   it contains a NUL byte or a lone surrogate.
2. **Build two identities:**
   - `lexical`: `abspath`;
   - `real`: `realpath`, which also resolves the existing ancestors of a new
     file.
3. **Check the perimeter:** `real` must fall under one of the
   [write roots](#write-roots), otherwise deny.
4. **Apply the [name rules](#name-rules)** to both identities, per path
   component and case-insensitively. A symlink with an innocent name cannot
   alias a protected file, and `.CLAUDE/settings.json` is
   `.claude/settings.json`.
5. **The most restrictive decision wins:** deny > ask > allow.

### Write roots

| Root | Source | Condition |
|---|---|---|
| Workspace | `MAICELIUM_ROOT`, or three levels above the hook | always |
| Mounted repos | real path of each direct child of `projects/` and `mesh/layers/`, plus `mesh/mcp` | after the mount filter below |
| Plans | `~/.claude/plans/` | always |
| Project memory | `dirname(transcript_path)/memory/` | only when `transcript_path` is a non-empty absolute path under `~/.claude/projects/`; otherwise a write to `~/.claude/projects/<slug>/memory/…` is an **ask** |
| Scratchpad | the payload's `scratchpad_dir`, exactly | only when the field is present and names an existing real directory. Subagents receive their parent's value. |
| Plain temp | `tempfile.gettempdir()`, `/tmp`, `/private/tmp` | excluding everything under a `claude-*` folder there (task output and other harness state), except the scratchpad above |

**Mount filter.** A mount target is never a root when it is:
- a disk or drive root;
- `$HOME` or a folder containing it;
- the workspace or a folder containing it;
- anything under a hidden folder of `$HOME`, which covers `~/.claude`, `~/.ssh`
  and `~/.aws`.

`projects/`, `mesh/` and `mesh/layers/` must be real directories. If one is a
symlink, nothing under it is trusted: otherwise `ln -s ~ projects` would make
all of `$HOME` writable.

Other mount rules:
- Mounts are discovered from the filesystem, never from `WORKSPACE.md`.
- Dangling links and links to files are ignored.
- Duplicate links to one repo, or one repo that is both a project and a layer,
  are fine.

**Claude Code's working directories.** Claude Code judges a Write or Edit by
where the path resolves. A file under `projects/<name>/` resolves outside the
workspace, so auto mode would prompt for every write and `acceptEdits` would not
approve it. `mai sync` (and `add`, `remove`, `init`) therefore lists the real
path of every mount that lies outside the workspace, after the mount filter
above, in `permissions.additionalDirectories` of `.claude/settings.local.json`.
It keeps the file's other keys and the user's own entries, removes only the
entries it added before (remembered in `.claude/maicelium-additional-dirs.json`),
and leaves a file that is not valid JSON untouched. Claude Code applies that
untracked file without the trust step, and directories listed there grant file
access only. The IDE extensions get the same effect from the folders of
`mAIcelium.code-workspace`. The guard still runs first on every write.

Layer reflections (`mesh/skills/_*/…`, `mesh/rules/_*/…`) are not a special case.
Their real path falls inside the layer's root. A real file there, one that does
not resolve into a layer, is a stale reflection and is denied with the
instruction to edit the layer and run `mai sync`.

### Name rules

These apply inside any root, at any depth, on both identities.

| Pattern | Decision | Notes |
|---|---|---|
| `.env`, `.env.*` | deny | names ending in `.example`, `.sample` or `.template` are allowed |
| any `.git` component (directory or pointer file) | deny | for a commit message, write it to the scratchpad and use `git commit -F <path>` |
| `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `poetry.lock`, `Pipfile.lock` | deny | use the package manager |
| `.claude/settings*.json` (workspace or any project) | ask | an agent's own permissions and hooks |
| `.sops.yaml` | ask | decides who can decrypt the secrets |
| `*.pem`, `*.key`, `*.p12`, `*.pfx`, `kubeconfig`, `*.kubeconfig` | ask | key or credential material; overwriting it is destructive |
| `bin/hooks/**/*.py`, `bin/py.sh`, `bin/py.cmd` (workspace only) | ask | the guards themselves; a mounted repo's own `bin/hooks/` is ordinary code |
| `WORKSPACE.md`, `mAIcelium.code-workspace`, `.claude/projects-context.md`, `.claude/skills/`, `.claude/rules/maicelium/`, `.cursor/`, `.agents/`, `.antigravity/` | deny | workspace root only; auto-generated |

**Matching is case-insensitive on every platform**, Linux included. On macOS and
Windows, `.ENV` and `.Git/` are the same file as their lowercase forms. On
Linux they are different files, but there is no legitimate reason to create
them, so they are treated the same on purpose.

## `guard_bash`

`guard_bash` has three layers.

### 1. Patterns on commands, not data

Before any pattern runs, heredoc bodies are dropped. A heredoc operator inside
quotes is ignored, so `echo "<<X"` cannot hide the next line.

The pattern rules are:
- `rm -rf` on dangerous targets, evaluated per segment and at command position;
  segments are split on `&&`, `||`, `|&`, `;`, `|`, newlines and a lone `&`
  (the background operator), but not on the `&` of a redirection (`2>&1`, `>&`,
  `<&`, `&>`, `&>>`);
- destructive SQL;
- force push to `main`/`master`, evaluated per segment on real words;
- deletion of `main`/`master` on the remote, evaluated the same way;
- `mkfs`/`dd`;
- `chmod 777`.

A push counts as forced with `-f` (also inside a cluster such as `-uf`), any
`--force*` option, or a `+` on a refspec, which forces that refspec only. It is
blocked when a forced refspec's destination (the `dst` of `src:dst`, with
`refs/heads/` dropped) is `main` or `master`. Global options before `push`
(`git -C <dir> push`) are skipped. `git push -f` with no refspec is not judged:
its destination depends on the current branch. A push's arguments run to the
end of its segment, and only the first push of a segment is read: a later
one's arguments are a suffix of the first one's.

A push deletes `main` or `master` on the remote when it carries `--delete` or
`-d` (also inside a cluster such as `-qd`) and names one of them as a
destination, or when a refspec has an empty source (`:main`, `+:main`,
`:refs/heads/main`). That is blocked with its own message. `refs/tags/main` is
a tag and is not blocked. `--prune` deletes branches no refspec names, and is
not judged.

**Commands passed to a shell** (#59): the command string of `sh`, `bash`,
`zsh`, `dash` or `ksh` with `-c` (alone or in a cluster such as `-lc`, after
the wrappers the guard knows, such as `sudo` or `env X=1`) goes through the
whole evaluation as a command of its own: these patterns and the two layers
below, starting in the directory tracked where the shell runs. The strictest
decision wins, so `bash -c 'rm -rf /etc'` and `sh -c 'echo x > .env'` are
denied. A quoted word that spans lines is one word, so a multi-line
`bash -c '…'` is read too; every physical line is also read on its own, as
before, and the strictest decision wins, so a multi-line quote never lowers a
verdict. A string nested more than 3 levels deep is denied as
too deep to analyse. The string is read like any command, so a `$VAR` inside it
is the usual per-word gap; only a string that is nothing but an expansion
(`bash -c "$CMD"`, `"$(cat f)"`) is not read. Neither are `eval`, a script
on stdin (`bash <<'EOF'`, `echo … | sh`, `bash -s`), `xargs sh -c`,
`ssh host '…'`, `su -c`, or a shell started by another program
(`docker run img sh -c …`). With the PowerShell tool, a nested `bash -c` is
read as POSIX.

`chmod 777`, force push and `mkfs`/`dd` match on the command with quoted phrases
blanked. A quoted single word stays a word, so `git push --force origin "main"`
still blocks. The SQL rule keeps quoted text, because SQL is normally passed
quoted to a client (`psql -c "..."`).

This layer is a speed-bump: variable indirection, command substitution and
unlisted wrappers bypass it. The module docstring lists the known gaps.

### 2. Destinations through the write policy

Every redirection target (`>`, `>>`, `>|`, `&>`, `&>>`, `>& file`) and every
`tee` argument is resolved and checked by `_policy.decide`:
- relative targets are resolved against the tracked directory (below);
- `~` and `$HOME` are expanded;
- targets with other variables, globs or command substitution are not resolved.

**The tracked directory** starts at the payload `cwd` and follows the `cd`s of
the command, in order (#62). It applies to this layer and to the next one
(`ln`, guard files, and the PowerShell cmdlets).
- Inside one `&&` chain a `cd` succeeded (or nothing after it runs): one
  directory. When the chain ends at `;`, a line break, `&` or `||`, any `cd` of
  it may have failed, so what follows is judged from every directory the chain
  went through, and the strictest decision wins (`cd X && a; b` judges `b`
  from both). Past 8 candidate directories the directory is unknown.
- Only the shell's own `cd` counts: a whole simple command whose first word is
  exactly `cd` (`env cd`, `sudo cd`, `/usr/bin/cd`, `command cd` run or reach
  something else and move nothing). A `cd` inside a pipeline runs in a
  subshell. `( … )` and `$( … )` scope it.
- A floor: the guard-file checks and the mount-link rule are always also
  judged from the payload `cwd`, whatever the tracker says, so a `cd` never
  lowers their verdict (`cd sub && rm bin/hooks/guard_bash.py` is denied).
- A `cd` operand is chained logically, as `cd` (`-L`) does; `cd -P` resolves
  symlinks. A target with a `..` part is resolved the way the kernel walks
  it, from the real directory: after `cd projects/<repo>`, `../x` lies beside
  the real repo.
- `cd X || exit [n]` is judged from both directories as well, because the
  line may sit in a body that never runs (`if`, a function) or in a subshell;
  it only keeps the directory from becoming unknown. The per-line reading of
  a multi-line quote does not track `cd`.
- After `cd "$D"`, `cd $(…)`, a glob, `cd -`, more than one operand, `pushd`,
  `popd`, or a `cd` joined to its neighbour by any other `||` or followed by
  `&`, the directory is unknown. An absolute `cd` makes it known again.
- With an unknown directory, a plain relative redirection or `tee` target (or
  a PowerShell cmdlet's write target) is denied with a hint to write it as an
  absolute path. `~/x` and `$HOME/x` are absolute and judged as always; a
  target with a variable, glob or substitution stays unjudged, as anywhere.
  Unknown never erases: the directories known before that `cd` stay
  candidates, and a relative `ln` or guard-file operand is judged from each
  of them (`cd /etc || rm bin/hooks/guard_bash.py` is denied: the `rm` runs
  where the shell was).

Not tracked: a `cd` inside `{ …; }`, an `if`/`while` body or a function,
`CDPATH`, `git -C`, `make -C`, `env -C`, and PowerShell's `Set-Location` under
names other than `cd`.

Who produced the bytes decides how a protected name is treated:

| Producer | Protected name | Outside the roots |
|---|---|---|
| agent content: a heredoc (`<<`, `<<-`), a herestring (`<<<`), `echo` or `printf` | the same decision and message as Write (`cat <<EOF > .env` → deny) | deny |
| anything else: program output (`./tool.py > .env`, `sops -d x \| tee .env`) | ask: the secret never passed through the agent, but the destination is sensitive | deny |

For `tee`, the producer is the pipeline stage right before it.

The principle: a secret must not pass through the agent's context. A script the
agent writes and then runs to handle secrets keeps working, and what it does
inside (`open(".env", "w")`) is not visible to the hooks.

**Heredocs to files inside the roots are allowed.** That is the easy path now
that `Write` works on mounted repos, and its use is being measured.

### 3. Mounts and guard files

- **`ln` into `<ws>/projects/` or `<ws>/mesh/` is denied.** That covers the last
  operand, `-t`/`--target-directory`, and a single operand with the cwd inside
  one of those folders. A hand-made link there would become a write root. Use
  `mai add <name> <path>`, `mai add-layer <name> <path>` or
  `mai add-mcp <path>`.
- **Write verbs on guard files are denied.** This applies to a simple command
  (pipeline stage) that names `bin/hooks/**/*.py`, `bin/py.sh`, `bin/py.cmd` or
  the workspace's `.claude/settings*.json` and uses one of these:
  - `sed -i`;
  - `cp`, `mv`, `rm`, `chmod`, `truncate`, `install`, `patch` or `tee`;
  - `git checkout … --` or `git restore`;
  - a `>`/`>>` redirection into it.

  Reading stays allowed: `cat`, `grep`, `rg`, `git diff`, `pytest`. These files
  change only through Write/Edit, where the user confirms each change. Copying
  *from* a guard file is denied too, because the rule only looks at the names.

`Bash(ln:*)` and `Bash(rm:*)` are not pre-approved, so they go through Claude
Code's permission prompt.

### PowerShell

Claude Code also has a `PowerShell` tool. On Windows it is on by default for
claude.ai and Console accounts; on Linux, macOS and WSL it is opt-in
(`CLAUDE_CODE_USE_POWERSHELL_TOOL=1`, with `pwsh` 7 or later on `PATH`). See
Claude Code's tools reference. It sends its command in
`tool_input.command` like Bash, and the matcher `Bash|Shell|PowerShell` sends it
to `guard_bash` (#117). For that tool only, the command is first rewritten by
`bin/hooks/_powershell.py` so the POSIX-shaped rules read it as PowerShell runs it:

- one left-to-right pass reads the quotes as PowerShell does: inside single
  quotes a backtick is literal; elsewhere it escapes the next character
  (`` `.env `` is `.env`, and `` `" `` inside a string does not end it), and at
  the end of a line it joins the next line;
- here-string bodies (`@'…'@`, `@"…"@`) are data, like heredoc bodies;
- a backslash is a path separator, not an escape (`sub\.env` is `sub/.env`);
- command names are read in lower case (`ECHO` is `echo`), and `Write-Output`
  (alias `write`) is read as `echo`;
- a quoted string where a statement starts is a value PowerShell prints, so it
  is read as `echo '…'` (`'K=v' > .env` is agent content, like `echo`); after a
  lone `&` it is a command to run and is left alone;
- `$env:USERPROFILE`, `$env:HOME` and `$home` are read as `$HOME`.

The same rules then apply: redirections, `tee`, force push, `rm -rf` and the
rest. On top of them, `_powershell.stage_reading` reads PowerShell's own
cmdlets, with PowerShell 7's parameter names, positions, aliases and prefixes
(`-Lit`, `-Path:x`), and `guard_bash` decides on what it names:

- **writes**: the targets of `Set-Content`, `Add-Content` (`ac`), `Out-File`,
  `Tee-Object` (`tee`) and `New-Item` of a file go through the write policy
  like a redirection. The content is the agent's when the command carries it
  (`-Value`, `-InputObject`, the value position) or the previous stage is
  agent content; otherwise it is program output, an ask on a protected name;
- **mounts**: `New-Item -ItemType SymbolicLink`, `Junction` or `HardLink` into
  `projects/` or `mesh/` is denied, like `ln`;
- **guard files**: those cmdlets and `Copy-Item`, `Move-Item`, `Rename-Item`,
  `Remove-Item` and `Clear-Content`, with their aliases, are denied on a guard
  file, like the POSIX write verbs;
- **recursive delete**: `Remove-Item -Recurse` (and its aliases) on a drive root,
  `C:\Windows` and below, `C:\Users` or a user folder directly under it, home,
  `.`, `..`, `*` or a POSIX protected root is blocked. Deeper paths under
  `C:\Users` are not, because a Windows workspace lives there.

A cmdlet or alias counts only where a command starts: at the start of a
stage, after `$x =`, `&` or `.`, and right after a `{` (`% { rm -r … }`), so
`rg Remove-Item file` and `git rm -r .` are not `Remove-Item`. Common
parameters that take a value (`-ErrorAction`, `-ea`, `-OutVariable`, …) are
known, so they do not shift the positional ones. `sc` is read as `Set-Content`,
as in Windows PowerShell 5.1; in PowerShell 7 it is `sc.exe`, and reading it as
`Set-Content` there can only be stricter.

Not read:
- other writers: `Export-Csv`, `Invoke-WebRequest -OutFile`, `[IO.File]::WriteAllText`
  and other .NET calls, and `Copy-Item` or `Move-Item` onto a protected name
  such as `.env` (only guard files are checked for them);
- a nested `powershell -c` or `cmd /c`, and wrappers such as `gsudo` or
  `Start-Process` in front of a cmdlet;
- variables other than home in a target, and a list of paths (`a,b`);
- a recursive `Remove-Item` on a folder under home (`~/x`), which Bash's
  `rm -rf ~/x` blocks;
- `Remove-Item` without `-Recurse`: PowerShell asks before it removes a folder
  with content, with `-Force` or `-Confirm:$false` too (checked on
  PowerShell 7.6), and a non-interactive session fails there.

Cursor's `Shell` tool on Windows was not tested.

## Other security models on the same machine

Several guard systems can run on one machine. They meet only through hook
stacking.

| Model | Scope | What it protects |
|---|---|---|
| Machine-wide hooks of the personal mesh layer (`~/.claude/settings.json`) | every session on the machine | tool-specific guards, such as the Terraform binary in use and chat posting |
| mAIcelium guards (this document) | sessions launched in the mAIcelium workspace | perimeter of mounts plus name rules |
| Agent orchestrations launched with their own `--settings` | those runs only | per-role allow/deny lists, escalation to a coordinator; they forbid heredocs and run unattended (`dontAsk`) |
| Unattended runners (`claude -p`) with their own guard | those runs only | an allow-list of roots, failing closed |

mAIcelium's guards and an orchestration's guards never share a session. The
orchestrations' heredoc ban stays where it is: those runs are unattended and
write infrastructure code. In mAIcelium, heredocs inside the roots are allowed
and measured.

## Other agent environments

mAIcelium is meant to work with several agent environments. Its guards are
written as Claude Code hooks, and today neither of the other two environments
has a guard of its own from mAIcelium.

**Cursor** runs Claude Code hooks by import. By default it loads the hooks of
`.claude/settings.json` (Settings > Agents > Third-Party Imports) and maps
`PreToolUse` to its own `preToolUse`. So in a Cursor agent session opened on the
workspace, the mAIcelium guards run with Cursor's tool names and payloads.
The manual test in #49 (macOS, 2026-11-22) confirmed that:
- the write guard gets the target path from Cursor's `Write` payload, so the
  `.env` and outside-the-roots rules deny as in Claude Code;
- the Bash guard runs on Cursor's `Shell` tool (matcher `Bash|Shell|PowerShell`).

Cursor's own limits also apply:
- there is no hook before a file edit, only `preToolUse` and `afterFileEdit`;
- `ask` is not enforced on `preToolUse`: the test edited `.claude/settings.json`
  without a prompt. So when the payload comes from Cursor (it carries
  `cursor_version`, or the event name `preToolUse`), both guards turn every
  `ask` into a deny. In Cursor, the workspace settings, the guards and key
  material are changed by hand or from Claude Code.

**Antigravity** reads `.agents/` (rules, skills, `hooks.json`) but nothing from
`.claude/`, so none of the mAIcelium guards run there.

Native adapters for both environments are planned in #50. They would
put a thin layer over `_policy.decide()`, generated into `.cursor/hooks.json`
and `.agents/hooks.json` by `sync_symlinks.py`.

## Residual risks

Accepted or mitigated, but not closed:

- **Bash can still write anywhere** through what it runs: `cp`, `mv`, `git`,
  `python -c "open('.env','w')"`, `python -c "…" > .env`. Only heredoc,
  herestring, `echo` and `printf` count as agent content, so other producers
  writing to a protected name are an ask, not a deny.
- **`guard_bash` reads the command text only:**
  - it follows a literal `cd` for the write destinations only; the pattern
    rules do not (`cd /etc && rm -rf foo` is not blocked), and the `cd` forms
    listed under [the tracked directory](#2-destinations-through-the-write-policy)
    are not tracked;
  - it does not resolve variables, globs or command substitution in targets;
  - a heredoc fed to an interpreter (`psql <<EOF`) is treated as data.
- **Command strings handed to a shell in other ways are not read:** a `-c`
  string that is only an expansion (`bash -c "$CMD"`), `eval`, a script on stdin, `xargs sh -c`,
  `ssh`, `su -c`, a shell started by another program, and PowerShell's
  `pwsh -c`, `powershell -Command` and `cmd /c`.
- **Segment splitting is quote-blind.** A separator inside a quoted argument
  (`echo "a & rm -rf /"`) splits the command too, which can only block more.
- **Git pushes have gaps** (open issues):
  - a forced push with no refspec, `--mirror` or `--all` is not judged (#57);
    `git push -f` is covered in the force-push paragraph above;
  - `git push --prune` can delete `main` or `master` on the remote without
    naming them, and is not judged.
- **The `mkfs`/`dd` rule can fire on the wrong command.** It matches over the
  whole command, not per segment, so `dd if=a.img of=b.img && ls /dev/` is
  blocked although the second segment is harmless (#58).
- **Symlink detection is mitigated, not closed.** The agent can create symlinks
  in forms the `ln` rule does not recognise (`python -c "os.symlink(…)"`,
  `cp -s`). The mount filter and the real-directory requirement on `projects/`,
  `mesh/` and `mesh/layers/` limit what such a link can open.
- **`ask` relies on the user reading what they confirm.**
- **Failing closed blocks every write and command if a guard has a bug.** The
  CI matrix and the crash tests cover this. `.claude/hook-failures.log` holds
  the details.
- **On Claude Code older than v2.1.295, the guards' own failure to start**
  (missing interpreter, timeout) is non-blocking: those versions do not apply
  `"onFailure": "block"`. Other runners that import these hooks, such as
  Cursor, may not apply it either. See [Decision contract](#decision-contract).
- **Relocated auto-memory is not supported yet.** `autoMemoryDirectory` and
  `CLAUDE_COWORK_MEMORY_PATH_OVERRIDE` are not used today.
- **`scratchpad_dir` has only been verified in cloud sessions.** If a local
  `claude -p` does not send it, the scratchpad is denied, not opened.
- **Duplicate links to one repo, and a repo that is both a layer and a project,**
  work but are untidy. Cleaning them up is out of scope.
- **The machine-wide hooks of the personal mesh layer have no CI.** They live
  outside this repo.

## Measuring

`bin/hook_metrics.py` reads the local Claude Code transcripts and prints, per
month:
- guard denials: `write_denied`, how many of those were perimeter denials
  (`write_denied_outside`), and `bash_denied`;
- the number of Bash commands that use a heredoc.

By default it counts only sessions launched in this workspace; `--all` counts
every session.

Run it before and some weeks after a change to the policy to see whether
denials dropped and whether `Write`/`Edit` replaced heredocs as the way to write
files:

```bash
bin/py.sh bin/hook_metrics.py --since 2026-10
```

## Testing hooks

`tests/test_hooks.py` runs each hook as a subprocess with a JSON payload on
stdin. Two environment overrides keep the tests hermetic:
- `MAICELIUM_ROOT` sets the workspace root;
- `MAICELIUM_TMP_ROOTS` (separated by `os.pathsep`) replaces the plain temp
  roots. pytest's `tmp_path` lives under the system temp dir, which would
  otherwise be a write root.

Symlink tests use `@requires_symlink`. The CI matrix (ubuntu and windows, Python
3.11 and 3.12) fails on any skipped test.
