# mAIcelium

A centralized, multi-IDE workspace that connects AI coding agents to shared knowledge — like a fungal network feeding nutrients to every organism in the forest.

<p align="center">
  <img src="docs/assets/mAIcelium-architecture.png" alt="mAIcelium architecture overview" width="720" />
</p>

## The problem

When you work with multiple AI-powered IDEs (Cursor, Claude Code, Antigravity), each one maintains its own rules, skills, and context in isolation. You end up duplicating configurations, losing consistency, and manually keeping things in sync.

## The solution

mAIcelium provides a single workspace directory where:

- **One source of truth** (`mesh/`) orchestrates all rules, skills, prompts, and commands, including optional layer repos mounted under `mesh/layers/`.
- **Symlinks** distribute that knowledge to each IDE in the format it expects.
- **Projects plug in and out** without copying files — just symlinks to your real repos.
- **Scripts automate everything** — no manual symlink management.

```mermaid
graph LR
    Mesh["mesh/"] -->|symlinks| Cursor[".cursor/"]
    Mesh -->|"symlinks + CLAUDE.md"| Claude[".claude/"]
    Mesh -->|symlinks| Agents[".agents/"]
    Projects["projects/"] -->|symlinks| Repos["Your repos"]
```

## Quick start

```bash
# 1. Clone the repository
git clone https://github.com/your-user/mAIcelium.git
cd mAIcelium

# 2. (Recommended) Install the `mai` CLI — puts `mai` on your PATH
pipx install -e .
# or, inside a virtual environment: pip install -e .

# 3. Initialize the workspace
mai init
# zero-install alternative (no pip required): python3 bin/init.py

# 4. Register your repos (edit with your actual paths)
cp repos/_registry.yaml.example repos/_registry.yaml
# edit repos/_registry.yaml

# 5. Plug in a project
mai add my-api ~/dev/my-api
# zero-install alternative: python3 bin/add_project.py my-api ~/dev/my-api
# or from inside an IDE with fuzzy matching:
#   /add_project my-api

# 6. Sync the workspace
mai sync

# 7. Open this directory in your IDEs and start working
```

## Workspace structure

```
mAIcelium/
├── mesh/                        # Source-of-truth orchestrator for AI assets
│   ├── layers/                # Optional standalone layer repos (for reusable/client context)
│   │   └── core/              # Example: reusable domain rules + common/domain skills
│   ├── rules/                 # Framework rules + mounted domain rules
│   ├── skills/                # Framework skills + mounted reusable/domain skills
│   │   ├── _common/           # Universal skills (some may be symlink-mounted from layers)
│   │   ├── _clients/          # Client-specific skills
│   │   └── _domains/          # Tech stack skills (often symlink-mounted from layers)
│   ├── commands/              # Agent command definitions
│   │   └── scripts/           # Python scripts for fuzzy-matched commands
│   ├── prompts/               # Reusable prompt templates
│   └── mcp/                   # External MCP source (git-ignored symlink, see `mai add-mcp`)
├── bin/                       # Automation scripts (one Python file per `mai` verb, plus helpers)
│   ├── init.py                # Initialize the workspace
│   ├── add_project.py         # Plug in a project
│   ├── remove_project.py      # Unplug a project
│   ├── sync_symlinks.py       # Rebuild all symlinks
│   ├── separate_git.py        # Separate .git from workspace (optional)
│   ├── add_mcp_source.py, remove_mcp_source.py
│   ├── add_mesh_layer.py, remove_mesh_layer.py
│   ├── set_project_flag.py, kit.py
│   ├── check_public_text.py, hook_metrics.py
│   ├── py.sh, py.cmd          # Launchers that pick a working Python interpreter
│   ├── hooks/                 # PreToolUse guards (guard_bash.py, guard_write.py)
│   └── _lib/                  # Shared package used by the scripts
├── projects/                  # Symlinks to active repos
├── repos/                     # Repository registry
├── .cursor/                   # Auto-generated Cursor config (symlinks)
├── .claude/                   # Claude Code config + generated context
│   ├── settings.json          # Permissions and hooks (tracked)
│   ├── commands/              # Slash command bindings (tracked)
│   ├── rules/maicelium/       # Generated copies of the workspace rules, loaded natively (git-ignored)
│   └── skills/                # Auto-generated skill symlinks (git-ignored)
├── .agents/                   # Auto-generated Antigravity config (symlinks)
├── CLAUDE.md                  # Entry point for Claude Code agents
├── AGENTS.md                  # Agent permissions and coordination rules
├── maicelium_cli.py           # Entry point of the `mai` CLI
├── mai, mai.cmd               # Zero-install shims (POSIX, Windows) that call maicelium_cli.py
├── pyproject.toml             # Packaging (`pipx install -e .` installs `mai`)
├── WORKSPACE.md               # Dynamic state — active projects list
└── mAIcelium.code-workspace   # Auto-generated multi-root workspace (git-ignored)
```

## IDE responsibilities

| IDE | Role | How it connects |
|-----|------|----------------|
| **Cursor** | Code implementation | Symlinks in `.cursor/rules/` and `.cursor/skills-cursor/` |
| **Claude Code** | Planning, architecture, analysis | Symlinks in `.claude/skills/` (native skill discovery) + generated `.claude/rules/maicelium/` for rules, `.claude/projects-context.md` for project rules |
| **Antigravity** | Refactoring, review, scoped tasks | Symlinks in `.agents/` (rules, skills, workflows, MCP) |

<p align="center">
  <img src="docs/assets/mAIcelium-ide-discovery.png" alt="IDE discovery mechanisms" width="720" />
</p>

## Documentation

- **[Architecture](docs/architecture.md)** — How the system works, with diagrams
- **[Getting Started](docs/getting-started.md)** — Step-by-step walkthrough with examples
- **[Reference](docs/reference.md)** — Scripts, commands, rules, and skills reference

> Note: `mesh/` can include direct framework-owned content and symlink-mounted content from `mesh/layers/*`. If a path appears as a symlink in your IDE, that is expected behavior.

## Multi-root workspace (Source Control for injected projects)

By default, opening mAIcelium as a folder only shows its own git changes. To see **each injected project's Source Control** separately, use the auto-generated multi-root workspace:

1. Plug in your projects as usual (`python3 bin/add_project.py`)
2. Open Cursor/VSCode via **File → Open Workspace from File…** → select `mAIcelium.code-workspace`
3. Each project appears as a separate root with its own Source Control panel

The `.code-workspace` file is regenerated automatically by `add_project.py`, `remove_project.py`, and `sync_symlinks.py`. It is git-ignored since its content depends on which projects each user has active.

## Key commands

<p align="center">
  <img src="docs/assets/mAIcelium-project-flow.png" alt="Project plug/unplug flow" width="720" />
</p>

### The `mai` CLI

Install once with `pipx install -e .` (editable; recommended) to get `mai` on your PATH; inside a virtual environment, `pip install -e .` does the same. Alternatively, run the committed `./mai` shim (POSIX) or `mai.cmd` (Windows) directly from the checkout without any install step.

```bash
mai --help          # show all verbs
mai --version       # print version
mai <verb> --help   # forwarded to the target script (shows its own help if it supports --help)
```

| Verb | Aliases | What it does |
|------|---------|--------------|
| `init` | — | Scaffold a new mAIcelium workspace |
| `add` | `add-project` | Add a project symlink |
| `remove` | `rm`, `remove-project` | Remove a project symlink |
| `sync` | `sync-symlinks` | Sync workspace symlinks (check/fix drift) |
| `separate-git` | `git-separate` | Move the workspace's .git to a sibling backup directory |
| `add-mcp` | `add-mcp-source` | Mount an external MCP definitions directory |
| `remove-mcp` | `remove-mcp-source` | Unmount the current MCP source |
| `add-layer` | `add-mesh-layer` | Add a mesh layer |
| `remove-layer` | `remove-mesh-layer` | Remove a mesh layer |
| `set-flag` | `set-project-flag` | Set a project flag |
| `list` | `ls`, `list-projects` | List all linked projects |
| `health` | `project-health` | Run health checks across all linked projects |
| `kit` | — | Create a kit of skills and rules, share yours with someone, update its engine, or import another tool's skills and rules |

Global flags (must appear **before** the verb): `--root <path>`, `--version` / `-V`, `--help` / `-h`.

### Scripts (direct invocation, no install required)

Each script is a Python file; run it as `python3 bin/<script>.py` (on Windows, `bin\py.cmd bin\<script>.py`). The table lists the main ones; `docs/reference.md` has the full list.

| Command | Description |
|---------|-------------|
| `bin/init.py` | Initialize a fresh workspace (it runs a sync at the end) |
| `bin/add_project.py <path> <name>` | Plug in a project (positionals in either order; `--path`/`--name` to force) |
| `bin/remove_project.py <name>` | Unplug a project (original repo untouched) |
| `bin/sync_symlinks.py` | Rebuild all symlinks after changes (`--dry-run`, `--check-only`, `--fix-drift`) |
| `bin/separate_git.py` | Move `.git` outside the workspace (avoids IDE git conflicts) |
| `bin/add_mcp_source.py`, `bin/remove_mcp_source.py` | Mount or unmount an external MCP definitions directory at `mesh/mcp` |
| `bin/add_mesh_layer.py`, `bin/remove_mesh_layer.py` | Add or remove a mesh layer |
| `bin/set_project_flag.py` | Set a flag on a project entry in `WORKSPACE.md` |
| `bin/kit.py` | Create, share, update or import a kit of skills and rules |

### IDE slash commands (with fuzzy matching)

| Command | Description |
|---------|-------------|
| `/add_project <name>` | Fuzzy-match a project from the registry and plug it in |
| `/remove_project <name>` | Fuzzy-match a linked project and unplug it |
| `/list_projects` | Show all currently linked projects |
| `/workspace_status` | Full workspace status (projects, rules, skills, symlinks) |
| `/project_health` | Diagnostic health check across all linked projects |
| `/git_backup [message]` | Stage, commit, and push workspace changes |

Slash commands use Python scripts with **fuzzy matching** — you can type approximate names and the system will resolve them or ask for clarification.

## License

MIT

---

<sub>Cursor, Claude, and Antigravity are trademarks of their respective owners. This project is not affiliated with or endorsed by Anysphere, Anthropic, or Google.</sub>
 