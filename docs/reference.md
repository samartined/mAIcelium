# Reference

Quick-reference for all scripts, agent commands, rules, skills, and configuration files in the mAIcelium workspace.

---

## The `mai` CLI

`mai` is the unified shell front-end that dispatches to the same `bin/` and
`mesh/commands/scripts/` scripts you would otherwise run with `python3 bin/…`.

### Installation

```bash
# Recommended — editable install; puts mai on PATH as a console-script entry point
pipx install -e .
# inside an activated virtual environment, pip works too
pip install -e .

# Zero-install alternative — run the committed shims from the checkout directly
./mai          # POSIX (already chmod +x)
mai.cmd        # Windows
```

**Editable-only limitation:** a non-editable wheel (`pip install .` without `-e`) copies
`maicelium_cli.py` to site-packages and severs its link to the `bin/` directory next to it.
A detached install requires `MAICELIUM_ROOT` to be set explicitly, or `--root` to be passed.
For normal workspace use, always install editable (`pipx install -e .`, or `pip install -e .` inside a virtual environment). A plain `pip install` into the system Python fails on distributions that mark it externally managed (PEP 668); see `docs/getting-started.md`.

### Usage

```
mai [--root <path>] [--version | -V] [--help | -h]
mai <verb> [args...]
```

Global flags must appear **before** the verb. Everything after the verb is forwarded
verbatim to the target script — `mai sync --check-only`, `mai sync --help`, and
`mai set-flag my-api key val` all reach the real script unmodified.

### Global flags

| Flag | Description |
|------|-------------|
| `--root <path>` | Override workspace root (validated: must be an existing directory) |
| `--version`, `-V` | Print version and exit 0 |
| `--help`, `-h` | Print help listing all verbs and exit 0 |

### Verb table

| Canonical verb | Aliases | Target script | Summary |
|----------------|---------|---------------|---------|
| `init` | — | `bin/init.py` | Scaffold a new mAIcelium workspace |
| `add` | `add-project`, `add_project` | `bin/add_project.py` | Add a project symlink (exact-name bin/ writer, not fuzzy) |
| `remove` | `rm`, `remove-project`, `remove_project` | `bin/remove_project.py` | Remove a project symlink |
| `sync` | `sync-symlinks`, `sync_symlinks` | `bin/sync_symlinks.py` | Sync workspace symlinks (check/fix drift) |
| `separate-git` | `git-separate`, `separate_git` | `bin/separate_git.py` | Move the workspace's .git to a sibling backup directory |
| `add-mcp` | `add-mcp-source`, `add_mcp_source` | `bin/add_mcp_source.py` | Mount an external MCP definitions directory |
| `remove-mcp` | `remove-mcp-source`, `remove_mcp_source` | `bin/remove_mcp_source.py` | Unmount the current MCP source |
| `add-layer` | `add-mesh-layer`, `add_mesh_layer` | `bin/add_mesh_layer.py` | Add a mesh layer |
| `remove-layer` | `remove-mesh-layer`, `remove_mesh_layer` | `bin/remove_mesh_layer.py` | Remove a mesh layer |
| `set-flag` | `set-project-flag`, `set_project_flag` | `bin/set_project_flag.py` | Set a project flag |
| `list` | `ls`, `list-projects`, `list_projects` | `mesh/commands/scripts/list_projects.py` | List all linked projects |
| `health` | `project-health`, `project_health` | `mesh/commands/scripts/project_health.py` | Run health checks across all linked projects |
| `kit` | — | `bin/kit.py` | Create, share, update or import a kit of skills and rules |

**Note on `add` / `remove`:** these target the deterministic `bin/` writers, not the
`mesh/commands/scripts/` fuzzy-matching variants used by IDE slash commands.
The shell CLI is always exact; fuzzy matching stays a slash-command affordance.

### Workspace root resolution

`mai` resolves the workspace root in this order (first match wins):

1. `--root <path>` on the command line (validated: must be an existing directory; exits 2 if not).
2. `MAICELIUM_ROOT` environment variable, if set and non-empty (passed through verbatim — not existence-validated, unlike `--root`).
3. Upward walk from the current working directory, looking for a directory that contains both `bin/_bootstrap.py` and `mesh/`. The nearest matching ancestor wins (first-match-wins is deterministic on nested workspaces).
4. The directory of `maicelium_cli.py` itself — works for editable installs where the module lives next to `bin/`.

The resolved root is exported to every child script as `MAICELIUM_ROOT`, so all downstream resolvers agree.

### Exit-code policy

| Code | Meaning |
|------|---------|
| `0` | Success (also: `mai`, `mai --help`, `mai --version`) |
| `1` | Child script reported an error (e.g. `remove` with no args prints Usage and exits 1) |
| `2` | Router-level error (unknown verb, unknown global flag, bad/missing `--root`) **or** child exit 2 passed through verbatim |
| `130` | Interrupted (Ctrl-C / SIGINT) |

**Important — exit 2 is overloaded.** The router uses 2 for its own usage errors, but child
scripts can also legitimately return 2 (e.g. `sync` returns 2 on certain error conditions and 3
on others; `init` returns 2 when symlink privilege is unavailable). Do not use `exit 2` as a
reliable signal that the invocation was malformed — inspect stderr for the router's own error
messages if you need to distinguish the cases.

**`mai health`** exits 0 when the workspace is healthy and non-zero (2) when a project symlink
is broken. Broken-symlink details are always printed in the report text regardless of exit code.

---

### Kits: `kit`

A **kit** is a repo of skills and rules that works in every Claude Code session on a
machine, with or without mAIcelium, and that a workspace can mount as a layer
(`skills/_common`, `skills/_domains/<domain>`, `rules/_domains/<domain>`). What makes it
work everywhere is the engine in its `claude/` folder, which comes from the layer kit in
`bin/_lib/layer_kit/`.

```bash
mai kit create <folder> [--name <name>] [--owner "<name>"]
mai kit share <folder> --owner "<name>" --from <your-repo> [--only <name>]... [--except <name>]...
mai kit update <folder> [--force]
mai kit import plan <source> [--out <map.json>]
mai kit import apply <map.json> <folder> [--name <name>] [--owner "<name>"]
```

| Action | What it does |
|--------|--------------|
| `create` | An empty kit: the layout above, the engine, a `README.md` and an `AGENTS.md` |
| `share` | A kit with your skills and rules, in the same layout, for someone else |
| `update` | Brings a kit's engine up to this mAIcelium |
| `import plan` / `import apply` | Converts another tool's skills and rules into a kit, through a map you review |

Example: give someone your devops skills and rules, except one personal rule.

```bash
mai kit share devops-for-alex --owner "Alex" --from mesh/layers/core --only devops --except personal-notes
```

**Options shared by every action**

| Option | Meaning | Default |
|--------|---------|---------|
| `<folder>` | Where the kit goes. A bare name means `<workspace>/kits/<name>`; a path is read from the directory `mai` was called from and, inside the workspace, must be under `kits/` | — |
| `--owner` | The person the kit belongs to. It names the `README.md`, `AGENTS.md`, `claude/hard-rules.md` and the plugin's author | git's `user.name`; **required by `share`**, since a shared kit is for someone else |
| `--name` | The kit's plugin name (lowercase letters, digits, dashes): its link under `~/.claude/skills`, its state folder and the prefix of its messages | the folder name |
| `--allow <word>` | A word the trace check may let through (`share`, `import apply`) | none |

**Where kits go.** `/kits/` is in `.gitignore`, so a kit made with a bare name never ends
up in the workspace's own repo; a path inside the workspace but outside `kits/` is
refused. The import map follows the same rule (`layer-map.json` lands in `kits/`).

**After the kit is made.** It is a git repo with no commit. Its owner pushes it (for
example to a private GitHub repo) and, on each machine, clones it and runs
`python3 <kit>/claude/doctor.py --fix` once (on Windows, `python` or `py -3`, with
Developer Mode on). From then on every Claude Code session sees
its skills and runs its hooks, and the kit keeps itself up to date from its remote. In a
mAIcelium workspace, `mai add-layer` mounts it as well; each skill still loads once.

**A kit's own settings**

| File | What it holds |
|------|---------------|
| `claude/global.json` | `exclude`: skills never linked into every session. `state_dir`: the state folder's name, when it must differ from `--name`. `private_words`: words `share` refuses to copy out of this kit (clients, employers, organizations) |
| `claude/hard-rules.md` | Rules for every session of its owner; `doctor.py --fix` imports it from `~/.claude/CLAUDE.md`. It starts empty |
| `claude/hooks/registry.json` | Each hook: its script, its test, the skills it serves, the rules it reads, the hooks it needs, and whether it is the engine's or the kit's |
| `claude/engine.json` | The engine files and their hashes, written by the kit; `update` uses it |

**`share` in detail**

- It copies skills and rules from `--from` in the same layout, only files git tracks.
  Without `--only` it copies everything; each `--only` names `_common`, a domain (its
  skills and its rules), a skill or a rule, and each `--except` leaves one out the same way.
- Skills bring, from the source's `claude/hooks/registry.json`, the hooks that serve them,
  the hooks those need, the skills they serve and the rules they read.
- **The trace check** refuses the copy, and leaves nothing behind, when the content
  copied from the source carries the builder's git name or email, their home path, the
  source repo's name or remote owner (its folder name only when it has no remote), its
  plugin name or author, a word under `private_words`, or the name of a skill or rule of
  the source that was not copied. It reports each file and line. Only `--allow` lets a
  word through; the files the kit writes for the new owner are not checked.

**`update` in detail.** It replaces only the engine files recorded in
`claude/engine.json` and the engine's own hook wiring, and never the kit's skills, rules
or settings; the kit's own hooks are kept, apart from the command rewrite described
below. It stops when an engine file was edited in the kit (or the record is
missing) unless `--force` is given, and refuses to leave a wired hook the registry does
not declare. Line endings do not count as edits, so a clone checked out with CRLF updates
like any other. It also rewrites the kit's own hook commands of the form
`python3 "${CLAUDE_PLUGIN_ROOT}/hooks/run.py" <hook>` to start Python through
`claude/hooks/py.sh`, which skips an interpreter that does not start (such as the
Windows Store `python3` stub), and lists any other hook command that starts a bare
Python, leaving it as it is. See "Hook commands" and "What `update` reports" below.

**`import` in detail.** `plan` reads the source, never changes it, and writes a map of
what each file is and where it goes. It recognises skill folders (`SKILL.md`), Cursor
rules (`.mdc`), Claude Code commands, Windsurf rules, Cline rules, Copilot instructions
and single instruction files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`),
which it splits by `## ` section, proposing to skip the sections that read as project
context. Copilot instructions are `.github/copilot-instructions.md` and
`.github/instructions/*.instructions.md` (the `applyTo` glob is kept). Everything else is listed as unknown and skipped. Edit any target, action or
domain in the map, then `apply` builds the kit from it, never from a guess, and runs the
same trace check as `share`.

**Hook commands.** A kit author wires the kit's own hooks in `claude/hooks/hooks.json`
and declares them in `claude/hooks/registry.json` (`"origin": "repo"`). The command form
the engine itself uses, and the one a kit hook must use, is:

```
sh "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" "${CLAUDE_PLUGIN_ROOT}/hooks/run.py" <hook-name>
```

`run.py <hook-name>` is the dispatcher: it runs the script the registry names for that
hook, and steps aside when the same script is also registered by hand in a settings file.
`py.sh` runs the first of `python3`, `python` and `py -3` that starts. A bare `python3 ...`
command is rewritten by `kit update` (below). Source: `generator.py` (`LAUNCHER_COMMAND`),
`engine/hooks/py.sh`.

**What `update` reports.** `mai kit update` prints one line per non-empty section, then
`The engine is up to date with this mAIcelium.` (`bin/kit.py`, `_update`).

| Section | Meaning |
|---------|---------|
| `Updated` / `Added` / `Removed` | Engine files (relative to `claude/`) that were replaced, added or deleted |
| `Hooks now started through hooks/py.sh` (`rewritten`) | Hooks of the kit whose command was exactly `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/run.py" <hook>`; now in the launcher form above |
| `Left as they are; they start a bare Python, so check them on Windows` (`unrecognised`) | Hook commands that begin with `python`, `python3`, `python.exe`, `python3.exe` or `py` in any other form; not changed |

**Platforms.** `mai kit` runs anywhere. The engine runs on Linux, macOS and Windows (the
lock in `engine/filelock.py` uses `fcntl` on POSIX and `msvcrt` on Windows). On Windows:

- Skills and the plugin are linked as symlinks, so Developer Mode must be on. Without it
  `doctor.py --fix` links nothing and prints: `nothing linked: Windows refused to create a
  symbolic link, and the plugin and the skills are symbolic links. Turn on Developer Mode
  (Settings > System > For developers), open a new terminal and run doctor.py --fix again.`
- Run `doctor.py` with `python` or `py -3`, since `python3` is often the Microsoft Store stub.
- The hooks need `sh`: the hook command starts with `sh`, and `engine/hooks/py.sh` notes
  that Claude Code runs command hooks through Git Bash on Windows.

**`doctor.py` on each machine.** `python3 <kit>/claude/doctor.py` reports and exits 0 when
healthy, 1 when something needs attention. `--fix` repairs, `--uninstall` removes what the
engine added (plugin link, skill links, hard rules import, state folder). Anything the
engine did not create is reported, never changed.

| Report line | Healthy when |
|-------------|--------------|
| `plugin link` | `ok` (`missing` is linked by `--fix`; `foreign`, another target under that name, is left alone) |
| `live tree branch` | `main` |
| `skill links` | all in place |
| `conflicts` | none (a name in `~/.claude/skills` that is not this kit's link; move it away or list it in `claude/global.json`) |
| `manual registrations of delivered hooks` | none (`--fix` removes them from `~/.claude/settings.json` and `settings.local.json`, backup kept) |
| `hard rules import` | `ok` |
| `last pull` | not `diverged` and not failing for more than 14 days |
| `last live check` | passed, or never run |

The `hard rules import` is the `@` line in `~/.claude/CLAUDE.md` that points at
`claude/hard-rules.md`. The line is written from `~` with `/` separators and each space as
`\ `.

| State | Meaning | `--fix` |
|-------|---------|---------|
| `ok` | One line, and Claude Code can load it | nothing |
| `missing` | No such line | appends it |
| `unloadable` | Every such line has a `\` other than `\ `, or a raw space, which Claude Code does not load | rewrites the first in the canonical form |
| `duplicated` | More than one such line | keeps one (the first that loads) and removes the others |

Every change to `CLAUDE.md` first copies it to `CLAUDE.md.bak-<timestamp>`.

**State folder.** Per machine, outside the repo: `$SKILLS_REPO_STATE_DIR` if set; else
`$XDG_STATE_HOME/<name>` (default `~/.local/state/<name>`), where `<name>` is `state_dir`
from `claude/global.json` or the plugin name. `SKILLS_REPO_SKILLS_DIR` moves the skills
folder (default `~/.claude/skills`). `SKILLS_REPO_NESTED=1` keeps the engine quiet; the
live checks set it. Source: `engine/identity.py`.

| File | What it holds |
|------|---------------|
| `manifest.json`, `aliases.json`, `links.lock` | The skill links the engine created, the names a workspace gives the kit's skills, and the link lock |
| `last_sync.json`, `warned.json` | The last link sync (conflicts, errors) and the warnings already shown, so each is said once |
| `maintenance.json`, `maintenance.lock` | When the background pull last started, and the lock that keeps a second copy from running |
| `pull.json` | `status`, `detail`, `at`, `failing_since`, `last_failure` of the last pull |
| `live_check.json` | Claude Code `version`, `passed`, `details`, `at` of the last live check |
| `last_error.txt` | The traceback of an error in the SessionStart hook, which never fails a session start |

**Background pull.** At session start the hook syncs the skill links and starts
`claude/maintenance.py`, detached, at most once every 30 minutes. Source:
`engine/hooks/session_start.py`, `engine/maintenance.py`.

- It pulls only when the copy is on `main` and has no changes to tracked files (untracked
  files do not count): `git fetch origin main`, then a fast-forward. Otherwise `pull.json`
  gets `skipped: not on main` or `skipped: local changes`. Other results: `current`,
  `ahead`, `diverged`, `updated`, `skipped: merge refused`, `offline` (the fetch failed).
- Git never waits: `GIT_TERMINAL_PROMPT=0`, no stdin, a 60 second timeout. `BatchMode=yes`
  is added to the ssh command git would use, picked in git's order: `GIT_SSH_COMMAND`,
  `core.sshCommand`, `GIT_SSH`, plain `ssh`. A `GIT_SSH` command is left as it is, as is a
  client that is not OpenSSH (`ssh.variant` or `GIT_SSH_VARIANT`, else the program name:
  `plink`, `putty`, `tortoiseplink`, `simple`).
- On a failed fetch, `detail` is the line that names the cause: normally the one before
  git's first `fatal:` (ssh's own verdict), or that `fatal:` line when git speaks first; when
  git translates its prefix, the line before its generic message. It is `timed out`, or
  `git fetch exited with <n>` when there is no output. At most 200 characters. `doctor.py`
  prints it after `last pull`.
- `failing_since` and `last_failure` bound the current run of failed fetches. A fetch that
  worked ends the run; skipped runs keep it; a failure more than 7 days after the previous
  one starts a new run. When `last_failure - failing_since` exceeds 14 days, `doctor.py`
  prints `failing for N days` and reports `needs attention`, and the SessionStart hook says
  so once.
- After each Claude Code version change it runs `tests/test_live_platform.py` once (15
  minute limit) and stores the result in `live_check.json`.

**When the session start speaks.** Only when the owner has to act, each once: a link
conflict that survived two session starts; skill linking that keeps failing; a personal
skill that hides a project's skill of the same name; a failed live check after a Claude
Code update; a pull failing for more than 14 days; a copy that has `diverged` from its
remote.

## Scripts

All scripts live in `bin/` and are executed from the workspace root.

| Script | Purpose | Usage |
|--------|---------|-------|
| `init.py` | Initialize a fresh workspace — creates directories, symlinks, and config files | `python3 bin/init.py` |
| `add_project.py` | Plug in a project by creating symlinks and importing its rules/skills | `python3 bin/add_project.py <path> <name>` |
| `remove_project.py` | Unplug a project — removes symlinks, original repo untouched | `python3 bin/remove_project.py <name>` |
| `sync_symlinks.py` | Rebuild all symlinks — cleans broken ones, recreates from `mesh/`, mounted layers, and active projects | `python3 bin/sync_symlinks.py` |
| `separate_git.py` | Move `.git` outside workspace to avoid IDE conflicts with linked projects | `python3 bin/separate_git.py` |
| `hooks/guard_bash.py` | Best-effort PreToolUse guard for destructive shell commands; checks redirection and `tee` targets with the write policy (defense-in-depth, not a security barrier; fails closed). See [security-model.md](security-model.md) | — |
| `hooks/guard_write.py` | PreToolUse write-scope boundary for Write, Edit, MultiEdit and NotebookEdit: write roots plus name rules (fails closed). See [security-model.md](security-model.md) | — |
| `hooks/_policy.py` | Shared, stdlib-only write policy used by both hooks (`decide()`) | — |
| `hooks/_powershell.py` | Rewrites a command from Claude Code's PowerShell tool so `guard_bash`'s rules read it (quotes, escapes, here-strings, backslash paths, command-name case), and names what its cmdlets write, link or remove | — |
| `add_mesh_layer.py` | Register a mesh layer in `WORKSPACE.md` and sync | `python3 bin/add_mesh_layer.py <path> <name> [--client CLIENT] [--repo URL]` |
| `remove_mesh_layer.py` | Remove a mesh layer from `WORKSPACE.md` and clean up its materializations | `python3 bin/remove_mesh_layer.py <name>` |
| `add_mcp_source.py` | Register an external MCP source in `WORKSPACE.md` and sync | `python3 bin/add_mcp_source.py <path> [--repo URL]` |
| `remove_mcp_source.py` | Remove the registered MCP source and sync | `python3 bin/remove_mcp_source.py` |
| `set_project_flag.py` | Set or update a flag on a project entry in `WORKSPACE.md` (`context_inline`, `code_only`) | `python3 bin/set_project_flag.py <project> <flag> <value>` |
| `kit.py` | Create, share, update or import a kit (see Kits above) | `python3 bin/kit.py <action> ...` |
| `check_public_text.py` | Fail when tracked text or commit metadata carries personal or client traces | `python3 bin/check_public_text.py [--words-from FILE] [--commits RANGE] [PATH ...]` |
| `hook_metrics.py` | Count guard denials and heredoc use in Claude Code transcripts, per month | `bin/py.sh bin/hook_metrics.py [--since YYYY-MM] [--all] [--projects-dir DIR]` |
| `py.sh`, `py.cmd` | Launchers that run the first of `python3`, `python`, `py -3` that actually starts (Windows Store stubs do not); `py.sh` is the hook launcher, `py.cmd` is for `cmd` and is what `mai.cmd` runs the CLI with; batch-file interpreters (pyenv-win) are probed too | `bin/py.sh <script> [args]` |
| `_lib/` | Shared package (imported by the scripts, not run directly) | — |

### `add_project.py` details

```bash
# path first (canonical) — or name first; both work
python3 bin/add_project.py ~/dev/my-api my-api
python3 bin/add_project.py --code-only ~/dev/my-api my-api
```

- **Either order**: the positional that is an existing directory (resolved relative to
  the current directory, so a bare folder name with no slash also counts) is taken as
  the path, the other as the name. Pass `--path <path>` / `--name <name>` to be explicit.
- **Relative paths** are read from the directory you run the command in, whether you
  call the script directly or through `mai` (which runs it from the workspace root but
  passes your directory along); `~` is expanded. The same holds for `add_mesh_layer.py`
  and `add_mcp_source.py`. `WORKSPACE.md` stores the resolved absolute path.
- **Ambiguity is a hard error**: if both positionals are existing directories, the
  command refuses to guess and asks you to use `--path`/`--name`.
  (`add_mesh_layer.py` accepts its `<path>`/`<name>` the same either-order way.)
- Validates project name (alphanumeric, hyphens, underscores only)
- Warns if the path is not in `repos/_registry.yaml`
- Fails if the project name already exists (use `remove_project.py` first)
- Imports project rules as `.cursor/rules/<name>--<rule>`
- Imports project skills as `.cursor/skills-cursor/<name>--<skill>` and `.claude/skills/<name>--<skill>`
- `--code-only` links the project without importing its rules and skills, and records
  `code_only: true` in its `WORKSPACE.md` entry, so the sync does not import them either
  and `.claude/projects-context.md` carries a one-line note instead of them (a same-named
  layer's rules and skills still appear). The project link, its entry and its
  `.agents/projects/<name>/` data links are kept. To change it later, run
  `mai set-flag <name> code_only true|false` and then `mai sync` (or start a new session):
  `true` removes the import links, `false` brings them back.
- Checks both `.cursor/skills/` and `.cursor/skills-cursor/` in the project repo

### `remove_project.py` details

```bash
python3 bin/remove_project.py my-api
```

- Shows active projects if no name is provided
- Removes all `<name>--*` symlinks from `.cursor/rules/`, `.cursor/skills/`, `.cursor/skills-cursor/`, `.claude/skills/`, `.agents/rules/` and `.agents/skills/`, except mesh reflections (links into `mesh/rules/` or `mesh/skills/`): a layer or skill domain with the same name is reflected under the same prefix, and its links stay
- Removes the `projects/<name>` symlink only — **never the target directory**
- Updates `WORKSPACE.md` and `.claude/projects-context.md`

### `sync_symlinks.py` details

```bash
python3 bin/sync_symlinks.py
```

Run this after:
- Adding new files to `mesh/rules/`, `mesh/skills/`, or `mesh/layers/`
- Adding or changing MCP definitions in `mesh/mcp/`
- Moving the workspace to a different path
- Recovering from broken symlinks
- Any manual changes to the `mesh/` directory

The script rebuilds `.cursor/`, `.agents/`, MCP configs, `.claude/projects-context.md`, `mAIcelium.code-workspace`, and the `permissions.additionalDirectories` entries it manages in `.claude/settings.local.json` (the real paths of the mounted repos, so Claude Code does not prompt for writes through `projects/<name>`). It also resolves mounted layer content and removes legacy `.antigravity/` directories.

---

## Agent commands

These commands can be used in IDEs that support agent commands (e.g., Claude Code's `/command` syntax). Commands with fuzzy matching use Python scripts in `mesh/commands/scripts/`.

| Command | Description | Fuzzy | Defined in |
|---------|-------------|-------|------------|
| `/add_project <name>` | Fuzzy-match a project from the registry and plug it in | ✔ | `mesh/commands/add_project.md` |
| `/remove_project <name>` | Fuzzy-match a linked project and unplug it | ✔ | `mesh/commands/remove_project.md` |
| `/list_projects` | Show all currently linked projects | — | `mesh/commands/list_projects.md` |
| `/workspace_status` | Show active projects, skills, rules, and symlink status | — | `mesh/commands/workspace_status.md` |
| `/project_health` | Diagnostic health check across all linked projects | — | `mesh/commands/project_health.md` |
| `/git_backup [message]` | Stage, commit, and push workspace changes | — | `mesh/commands/git_backup.md` |
| `/add_mcp_source <path>` | Register an external directory as the MCP definitions source | — | `mesh/commands/add_mcp_source.md` |
| `/remove_mcp_source` | Unmount the registered MCP source (the external directory is untouched) | — | `mesh/commands/remove_mcp_source.md` |

For Claude Code, these commands are wired through `.claude/commands/*.yaml` files that point to the definitions in `mesh/commands/`.

### Fuzzy matching

The `/add_project` and `/remove_project` commands support fuzzy matching via Python scripts (`mesh/commands/scripts/`). The matching resolves approximate names in this order:

1. Exact match (case-insensitive, ignoring hyphens/underscores)
2. Substring containment (if unambiguous)
3. Bigram similarity scoring (Jaccard index ≥ 0.4)

When ambiguous, the command returns candidates prefixed with ❓ and the agent asks the user to clarify.

---

## Rules

Rules are consumed from `mesh/rules/`. Depending on the workspace setup, some rule paths can be direct files and others can be symlink-mounted from `mesh/layers/*`.

| Rule | File | Purpose |
|------|------|---------|
| **mAIcelium Identity** | `maicelium-identity.mdc` | Framework identity, the mandatory workflow (read WORKSPACE.md first), how rules and skills reach agents, how to change mAIcelium itself, what agents must never do, language policy |
| **Documentation Language** | `documentation-language.mdc` | AI configuration files and technical documentation are written in English; a project rule wins for its user-facing content |
| **Claims and Evidence** | `claims-and-evidence.mdc` | Look facts up instead of reasoning them, label claims verified or inferred, hold blockers to a higher bar |
| **Commit Conventions** | `commit-conventions.mdc` | Conventional Commits format: `<type>(<scope>): <description>`. Types: feat, fix, docs, refactor, test, chore, perf, build, ci, revert |
| **Workspace Conventions** | `workspace-conventions.mdc` | Edit the canonical source (mAIcelium or the owning layer), never a reflection; naming; command output format. Details in `mesh/skills/workspace-guide/SKILL.md` |
| **Coding Standards** | `_domains/software/coding-standards.mdc` | Strict TypeScript, composition over inheritance, pure functions, max 20 lines, descriptive names, DRY, early returns |
| **Security Checklist** | `_domains/software/security-checklist.mdc` | Pre-commit checks (no credentials), auth best practices, input/output validation, infrastructure, Docker security |
| **Architecture Principles** | `_domains/software/architecture-principles.mdc` | Clean Architecture, SRP, domain-organized structure, RESTful APIs, versioned migrations, stateless design |

### Commit conventions

| Type | When to use |
|------|-------------|
| `feat` | New feature |
| `fix` | Bug fix |
| `docs` | Documentation only |
| `refactor` | No functional change |
| `test` | Add or fix tests |
| `chore` | Maintenance, dependencies |

**Format:** `<type>(<scope>): <description>`

**Examples:**
```
feat(auth): add Google OAuth login
fix(api): handle timeout on /users endpoint
docs(readme): update setup instructions
```

---

## Skills

Skills are consumed from `mesh/skills/` organized by category. Depending on the setup, `_common` and `_domains` paths may be direct directories or symlink-mounted from `mesh/layers/*`. Each skill has a `SKILL.md` with instructions.

### Universal skills (`_common/`)

| Skill | Directory | Purpose |
|-------|-----------|---------|
| **Structured Code Review** | `_common/structured-code-review/` | Hunt real defects from several angles, verify each candidate, sweep for what the first pass missed, rank findings as important / pre-existing / nit. |
| **Planning** | `_common/planning/` | Decompose features into atomic tasks, estimate complexity (S/M/L), identify dependencies and risks. |
| **Workspace Guide** | `_common/workspace-guide/` | Auto-orientation for agents: always write to `mesh/`, naming conventions, command output format, symlink architecture. |
| **Git Workflow** | `_common/git-workflow/` | Git operations, branching strategy, PR workflow. |
| **Testing** | `_common/testing/` | Test strategy, coverage, edge cases. |
| **Documentation** | `_common/documentation/` | Writing and maintaining docs. |
| **Root-Cause Debugging** | `_common/root-cause-debugging/` | Root cause before any fix, the reproduction as a failing test, and a hard stop after two failed attempts. |
| **Refactoring** | `_common/refactoring/` | Safe refactoring workflows: identify scope, plan changes, validate behavior preservation. |
| **Secure Code Review** | `_common/secure-code-review/` | Security review of a change (default) or a whole service (audit mode): only high-confidence vulnerabilities with an exploit scenario and a fix. |
| **Cursor Workspace Migration** | `_domains/cursor/cursor-workspace-migration/` | Migrate Cursor chat history and workspace data between machines. |

### Tech stack skills (`_domains/`)

| Skill | Directory | Purpose |
|-------|-----------|---------|
| **Frontend React** | `_domains/frontend-react/` | React patterns, component architecture, state management. |
| **Backend Python** | `_domains/backend-python/` | Python best practices, FastAPI, Django patterns. |
| **DevOps** | `_domains/devops/` | CI/CD, Docker, Kubernetes, cloud infrastructure. |

### Client skills (`_clients/`)

Reserved for client-specific knowledge and workflows. Add directories as needed.

---

## Prompt templates

Reusable prompt templates live in `mesh/prompts/`. They use `{{PLACEHOLDER}}` syntax for variable substitution.

| Template | File | Use case |
|----------|------|----------|
| **Debug an issue** | `debug-issue.md` | Systematic debugging: reproduce flow, identify components, rank hypotheses, propose fix |
| **Review a PR** | `review-pr.md` | Code review using the structured-code-review skill, classify findings, provide examples |
| **Plan a feature** | `plan-feature.md` | Feature breakdown, dependency ordering, effort estimation, risk identification |

---

## Configuration files

| File | Purpose | Managed by |
|------|---------|------------|
| `CLAUDE.md` | Entry point for Claude Code agents — points to `mesh/`, `WORKSPACE.md`, and `.claude/projects-context.md` | Manual (version-controlled) |
| `AGENTS.md` | Agent permissions, coordination rules, safety constraints | Manual (version-controlled) |
| `WORKSPACE.md` | Lists active projects with paths and timestamps | Auto-generated by `add/remove_project.py` |
| `.claude/settings.json` | Claude Code permissions (allowed bash commands, PreToolUse hooks for write/bash protection) | Version-controlled; initial version generated by `init.py` |
| `.claude/commands/*.yaml` | Claude Code slash command bindings | Version-controlled |
| `.claude/projects-context.md` | Rules of active projects inlined, and an index of their skills (skills are loaded from `.claude/skills/`), for Claude Code | Auto-generated by scripts |
| `.claude/rules/maicelium/` | Workspace and always-on domain rules, copied for Claude Code to load natively | Auto-generated by `sync_symlinks.py` |
| `mAIcelium.code-workspace` | Multi-root VS Code/Cursor workspace with each project as a root | Auto-generated by scripts |
| `.smug.yml` | Tmux session layout for the workspace (optional) | Manual |
| `repos/_registry.yaml` | YAML registry of all available repos with paths and tech stacks | Manual (`.gitignored`) |

---

## Repository registry format

`repos/_registry.yaml` organizes repos by category:

```yaml
clients:
  client-name:
    description: "Client description"
    repos:
      repo-name:
        path: ~/dev/path/to/repo
        tech: [language, framework, database]

personal:
  project-name:
    path: ~/dev/path
    tech: [language]

development:
  tool-name:
    path: ~/dev/tools
    tech: [bash]
```

---

## Gitignored files

These files are excluded from version control because they contain machine-specific or dynamic content:

| Pattern | Reason |
|---------|--------|
| `/projects/*` | Symlinks to user-specific local paths |
| `/mesh/layers/*` | Standalone layer repos mounted into `mesh/` via symlinks |
| `WORKSPACE.md` | Dynamic state, regenerated by scripts |
| `.cursor/` | Auto-generated IDE symlinks (recreated by `sync_symlinks.py`) |
| `.agents/` | Auto-generated Antigravity config (recreated by `sync_symlinks.py`) |
| `.mcp.json` | Auto-generated MCP config |
| `*.code-workspace` | Auto-generated multi-root workspace file |
| `.claude/projects-context.md` | Auto-generated project context for Claude Code |
| `.claude/rules/maicelium/` | Auto-generated always-tier rules for Claude Code |
| `.claude/settings.local.json` | Local overrides for Claude Code settings; `mai sync` manages its `permissions.additionalDirectories` entries for mounted repos |
| `.claude/maicelium-additional-dirs.json` | The entries `mai sync` added to `additionalDirectories`, so it removes only its own |
| `/repos/_registry.yaml` | Contains user-specific local paths |
| `bin/.git-alias.sh` | Generated by `separate_git.py`, contains local paths |
| `.env` | Environment variables with secrets |
| `docs/assets/backup/` | Image backup files |

---

## IDE connection summary

| IDE | Config location | Connection mechanism | Project-specific |
|-----|----------------|---------------------|-----------------|
| **Cursor** | `.cursor/rules/`, `.cursor/skills-cursor/` | Per-file symlinks from `mesh/` | `<project>--<rule>` prefixed symlinks |
| **Claude Code** | `CLAUDE.md`, `.claude/` | Direct file access, reads `mesh/` paths from `CLAUDE.md` | `.claude/projects-context.md` (auto-generated) |
| **Antigravity** | `.agents/rules/`, `.agents/skills/`, `.agents/workflows/` | Per-file symlinks from `mesh/`, flattened skills, commands as workflows | `.agents/projects/<name>/` with project data symlinks |
