# Getting Started

This guide walks you through setting up a mAIcelium workspace from scratch and using it day-to-day. Each step includes the exact commands to run and an explanation of what happens behind the scenes.

<p align="center">
  <img src="assets/mAIcelium-project-flow.png" alt="Project plug/unplug flow" width="640" />
</p>

## Prerequisites

- **Python 3.11 or newer** (`requires-python` in `pyproject.toml`); every workspace script is a Python script
- **Git**
- **Linux, macOS or Windows.** On Windows, turn on Developer Mode (Settings > System > For developers) because the workspace is built from symbolic links; `init` and `sync` refuse to run without it. Use the `mai.cmd` shim, or `bin\py.cmd` to run a script by hand from `cmd`. Claude Code runs the workspace hooks through Git Bash on Windows, with `bin/py.sh` as the launcher.
- At least one AI-powered IDE: [Cursor](https://cursor.sh), [Claude Code](https://docs.anthropic.com/en/docs/claude-code), or Antigravity

---

## Step 1: Clone the repository

```bash
git clone https://github.com/your-user/mAIcelium.git
cd mAIcelium
```

This gives you the workspace structure with all the scripts, rules, and skills already in place.

---

## Step 1b: Install the `mai` CLI (recommended)

`mai` is the unified shell front-end for all mAIcelium commands. It dispatches to the same
`bin/` and `mesh/commands/scripts/` scripts you would otherwise run with `python3 bin/…`.

```bash
# Editable install — keeps mai on PATH and auto-resolves the workspace root
pipx install -e .

# Verify
mai --version   # prints e.g. "mai 0.5.14"
mai --help      # lists all 13 verbs with aliases

# Check which projects are active
mai list
```

**Why pipx:** recent Debian and Ubuntu releases, among other distributions,
mark the system Python as externally managed (PEP 668), so a plain `pip install -e .`
stops with `error: externally-managed-environment`. pipx installs `mai` into its own
virtual environment and puts the command on your PATH without touching the system Python.
Install it with `sudo apt install pipx && pipx ensurepath` on Debian or Ubuntu, or
`brew install pipx && pipx ensurepath` on macOS, then open a new shell. Inside a virtual
environment you have activated, `pip install -e .` works as well. Do not pass
`--break-system-packages`: it overrides the very protection that error is there for.

**Zero-install alternative:** if you prefer not to install anything, run the committed shims directly
from the checkout — `./mai` on POSIX (already `chmod +x`) or `mai.cmd` on Windows.
Both shims delegate to the same `maicelium_cli.py` entry point; no verb-dispatch logic
lives in the shims themselves.

**Windows note:** the editable install produces `mai.exe` as a console-script entry point.
The `mai.cmd` shim serves as the zero-install equivalent on Windows. It runs the CLI through
`bin\py.cmd`, so it uses the first of `python3`, `python` and `py -3` that actually starts.

**Root resolution:** `mai` finds the workspace root automatically — it checks `--root`,
then the `MAICELIUM_ROOT` environment variable, then walks up the directory tree looking
for a directory that contains `bin/_bootstrap.py` and `mesh/`. For daily use inside the
checkout you rarely need to think about this.

---

## Step 2: Initialize the workspace

```bash
python3 bin/init.py
```

**What happens behind the scenes:**

1. Creates the full directory structure (`mesh/`, `projects/`, `repos/`, `.cursor/`, `.claude/`, `.agents/`).
2. Prepares framework-owned paths in `mesh/` and supports mounted layer paths (for example, `mesh/layers/core` feeding `mesh/rules/_domains` or `mesh/skills/_domains` through symlinks).
3. Creates initial IDE symlinks for all three IDEs: Cursor (`.cursor/rules/`, `.cursor/skills-cursor/`), Claude Code (`.claude/skills/`) and Antigravity (`.agents/rules/`, `.agents/skills/`, `.agents/workflows/`).
4. Creates `.claude/settings.json` with safe default permissions if it doesn't already exist, and keeps it if it does.
5. Creates `WORKSPACE.md` if it doesn't exist.
6. Copies `repos/_registry.yaml.example` → `repos/_registry.yaml` if needed.
7. Creates a smug symlink for tmux session management.
8. Generates `mAIcelium.code-workspace` and `.claude/projects-context.md`.
9. Runs the sync itself (the same work as `sync_symlinks.py`, see Step 8), which also generates the MCP configs and fills `.claude/rules/maicelium/`, the rules Claude Code loads natively.

You do not need to run `sync_symlinks.py` after `init.py`.

**Expected output:**

```
Initializing mAIcelium at: ~/dev/mAIcelium
  -> Creating Cursor symlinks...
  OK Cursor symlinks created
  -> Creating Claude Code (.claude/skills/) symlinks...
  OK Claude Code (.claude/skills/) symlinks created
  -> Creating Antigravity (.agents/) symlinks...
  OK Antigravity (.agents/) symlinks created
  OK .claude/settings.json already exists (kept)
  OK WORKSPACE.md created
  OK repos/_registry.yaml created from template
  -> Creating smug symlink...
  OK smug symlink created
  -> Generating workspace file...
  OK Workspace file created (mAIcelium.code-workspace)
  -> Generating Claude project context...
  OK Claude project context created
Syncing symlinks...
  MCP config generated (no source registered)
  .claude/rules/maicelium/ updated (5 change(s))
  Workspace file regenerated
Symlinks synced.

mAIcelium initialized successfully.
   Next step: open this directory in your IDEs
```

(`.claude/settings.json` is tracked in the repository, so on a fresh clone it is kept. The exact lines vary with what already exists.)

---

## Step 3: Register your repositories

Edit `repos/_registry.yaml` to list all the repos you work with. This registry helps agents discover available projects before plugging them in.

```bash
# The init script already copied the template
# Just edit it with your repos:
nano repos/_registry.yaml
```

**Example:**

```yaml
clients:
  acme-corp:
    description: "Acme Corp project"
    repos:
      api:
        path: ~/dev/acme-api
        tech: [python, fastapi, postgres]
      frontend:
        path: ~/dev/acme-frontend
        tech: [react, typescript, tailwind]

personal:
  my-blog:
    path: ~/dev/my-blog
    tech: [astro, markdown]
  dotfiles:
    path: ~/dotfiles
    tech: [bash, zsh]

development:
  tools:
    path: ~/dev/tools
    tech: [python, bash]
```

> **Note:** This file is `.gitignored` because it contains user-specific local paths. Each person maintains their own copy.

---

## Step 4: Open the workspace in your IDEs

Open the `mAIcelium/` directory in your IDE(s) of choice. Each IDE will automatically discover its configuration:

- **Cursor** reads `.cursor/rules/` and `.cursor/skills-cursor/`.
- **Claude Code** reads `CLAUDE.md` at the root, the rules in `.claude/rules/maicelium/`, and the skills in `.claude/skills/`.
- **Antigravity** reads `.agents/rules/`, `.agents/skills/`, and `.agents/workflows/`.

You can open the workspace in multiple IDEs simultaneously — that's the whole point. Each one has a defined role:

| IDE | You use it for |
|-----|---------------|
| Cursor | Writing and implementing code |
| Claude Code | Planning features, analyzing architecture, reviewing designs |
| Antigravity | Refactoring, code review, scoped tasks |

---

## Step 5: Plug in a project

When you want to work on a specific project, plug it into the workspace.

**From the terminal:**

```bash
python3 bin/add_project.py my-api ~/dev/acme-api
```

**From inside an IDE (with fuzzy matching):**

Use the slash command `/add_project`. You only need to type an approximate name — the system matches it against `repos/_registry.yaml`:

```
/add_project acme       → exact match if "acme" exists
/add_project ac         → fuzzy match, may ask to disambiguate
```

If the input is ambiguous, the agent will show candidates and ask you to pick one.

**What happens behind the scenes:**

1. Creates a symlink: `projects/my-api` → `~/dev/acme-api`
2. If the project has `.cursor/rules/`, each rule is symlinked to `.cursor/rules/my-api--<rule-name>`
3. If the project has `.cursor/skills/` or `.cursor/skills-cursor/`, each skill directory is symlinked to both `.cursor/skills-cursor/my-api--<skill-name>` and `.claude/skills/my-api--<skill-name>`
4. Updates `WORKSPACE.md` with the project name, path, and timestamp
5. Regenerates `.claude/projects-context.md` so Claude Code knows about the project's rules and skills, and `mAIcelium.code-workspace` so the project shows up as a root

**Expected output:**

```
Project 'my-api' added -> ~/dev/my-api
  -> Importing project rules...
    + my-api--api-conventions.mdc
    + my-api--eslint-rules.mdc
  Project rules imported
  -> Importing project skills (skills/)...
    + my-api--database-migrations
  Project skills imported (skills/)
  WORKSPACE.md updated
  Claude project context updated
  Workspace file updated (mAIcelium.code-workspace)

Active projects:
  my-api -> ~/dev/my-api
```

If the path is not listed in `repos/_registry.yaml`, the script first prints a warning suggesting you add it.

Now all three IDEs can see the project and its specific rules.

---

## Step 6: Work inside the project

Once a project is plugged in, all agent work happens inside `projects/<project-name>/`. The agents know this from the rules in `mesh/rules/maicelium-identity.mdc`.

**Example workflow in Cursor:**

1. Open any file under `projects/my-api/`.
2. The agent automatically applies global rules (coding standards, security checklist) plus any project-specific rules (`my-api--eslint-rules.mdc`).
3. When the agent needs a capability (e.g., code review), it reads the relevant skill from `mesh/skills/`.
4. Commits follow the conventions in `mesh/rules/commit-conventions.mdc`.

**Example workflow in Claude Code:**

1. Claude reads `CLAUDE.md` → knows to check `WORKSPACE.md` for active projects.
2. Reads `.claude/projects-context.md` → discovers the project's rules and skills.
3. Plans features, reviews architecture, or analyzes code — all scoped to the active project.

---

## Step 7: Unplug a project

When you're done working on a project:

```bash
python3 bin/remove_project.py my-api
```

**What happens behind the scenes:**

1. Removes all `my-api--*` symlinks under `.cursor/rules/`, `.cursor/skills-cursor/`, `.claude/skills/` and `.agents/`
2. Removes the `projects/my-api` symlink (the original repo is **never touched**) and the `.agents/projects/my-api/` tree of symlinks
3. Updates `WORKSPACE.md` to remove the entry
4. Regenerates `.claude/projects-context.md` and `mAIcelium.code-workspace`

**Expected output:**

```
  - my-api--api-conventions.mdc
  - my-api--eslint-rules.mdc
  2 symlink(s) removed from .cursor/rules/
  - my-api--database-migrations
  1 symlink(s) removed from .cursor/skills-cursor/
  - my-api--database-migrations
  1 symlink(s) removed from .claude/skills/
Project 'my-api' removed from workspace (original repo untouched)
  WORKSPACE.md updated
  Claude project context updated
  Workspace file updated (mAIcelium.code-workspace)
```

---

## Step 8: Sync when needed

If you've added new rules or skills to `mesh/` or `mesh/layers/`, or if symlinks got broken (e.g., after moving the workspace directory), rebuild everything:

```bash
python3 bin/sync_symlinks.py
```

This script:

1. Removes broken symlinks in `.cursor/rules/`, `.cursor/skills-cursor/`, `.claude/skills/`, and `.agents/`, and materializes layer content into `mesh/`
2. Recreates framework, domain, and client rule symlinks for Cursor and `.agents/`
3. Recreates skill symlinks for Cursor, `.claude/skills/` and `.agents/skills/` (including layer-mounted skills)
4. Re-imports rules and skills from all currently plugged-in projects
5. Maps commands to `.agents/workflows/` and project data to `.agents/projects/`
6. Generates MCP configs from `mesh/mcp/*.json` for all three IDEs
7. Regenerates `.claude/projects-context.md` and the workspace rules in `.claude/rules/maicelium/`
8. Regenerates `mAIcelium.code-workspace`
9. Removes legacy `.antigravity/` if present

Useful flags: `--dry-run` previews the plan, `--check-only` only reports drift (exit code 1 if there is any), and `--fix-drift` turns layer reflections that are real copies back into symlinks when their content matches the layer.

---

## Common scenarios

### Adding a new global rule

1. Create an `.mdc` file in `mesh/rules/`, e.g., `mesh/rules/testing-standards.mdc`
2. Run `python3 bin/sync_symlinks.py` to distribute it to all IDEs
3. All agents now follow the new rule

If the rule belongs to reusable domain content managed in a layer, add it in that layer repo (for example `mesh/layers/core/rules/_domains/...`) and keep `mesh/` as mount points.

### Adding a new skill

1. Create a directory in the appropriate category, e.g., `mesh/skills/_domains/go/`
2. Add a `SKILL.md` with instructions for the agent
3. Run `python3 bin/sync_symlinks.py`
4. Agents can now use the skill when working on relevant tasks

If `_common` or `_domains` is mounted from a layer in your setup, create the skill in the layer path (for example `mesh/layers/core/skills/_domains/go/`) rather than inside the mounted symlink.

### Working on multiple projects simultaneously

You can plug in multiple projects at once:

```bash
python3 bin/add_project.py api ~/dev/acme-api
python3 bin/add_project.py frontend ~/dev/acme-frontend
```

Each project's rules and skills are imported with their own prefix, so there are no conflicts. Agents are instructed to ask which project to focus on if it's ambiguous.

### Moving to a new machine

1. Clone the mAIcelium repo
2. Run `python3 bin/init.py` (it syncs as part of the run)
3. Create your `repos/_registry.yaml` with local paths
4. Plug in the projects you need

The workspace is designed to be portable — only the `.gitignored` files contain machine-specific paths.

### Separating `.git` from the workspace (optional)

When multiple projects are linked, the workspace `.git` can conflict with the linked projects' own git contexts. To avoid this:

```bash
python3 bin/separate_git.py
```

This moves `.git` to a sibling directory (`<workspace>-git-backup/`) and creates a shell alias (`maicelium-git`) so you can still run git operations:

```bash
# Add to your shell profile (.bashrc / .zshrc)
source ~/dev/mAIcelium/bin/.git-alias.sh

# Then use it
maicelium-git status
maicelium-git add -A && maicelium-git commit -m "update skills"
maicelium-git push
```

Alternatively, use `/git_backup` from within the IDE to stage, commit, and push in one step.

---

Next: [Architecture](architecture.md) for a deep dive into how the system works, or [Reference](reference.md) for a quick lookup of all scripts and commands.
