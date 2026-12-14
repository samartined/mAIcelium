# Architecture

<p align="center">
  <img src="assets/mAIcelium-architecture.png" alt="mAIcelium architecture" width="720" />
</p>

## Overview

mAIcelium is a centralized workspace that lets multiple AI-powered IDEs share a single source of truth for rules, skills, prompts, and commands. Instead of duplicating configuration across `.cursor/`, `.claude/`, and `.agents/`, everything lives in one place — `mesh/` — and gets distributed to each IDE through the mechanism it understands.

The name is a play on "mycelium" — the underground fungal mesh that connects trees in a forest, allowing them to share nutrients and signals — with "AI" embedded in the word. Similarly, this workspace connects IDEs and projects through a shared AI knowledge layer.

## Core principles

1. **Single source of truth** — All AI agent knowledge lives in `mesh/` (or mesh layer repos). No IDE-specific folder is the canonical source.
2. **Plug and unplug** — Projects connect via symlinks. The original repos are never modified or moved.
3. **IDE-agnostic knowledge** — Rules and skills are written once, consumed by all IDEs.
4. **Zero manual sync** — Scripts handle all symlink creation, cleanup, and context generation.
5. **Safe by design** — Scripts never run `rm -rf` on symlink targets. Only the symlink itself is removed.
6. **Composable mesh** — Context-specific rules and skills live in isolated mesh layer repos. Each layer is a standalone git repo that the workspace assembles at sync time.

## Directory structure

```mermaid
graph TD
    Root["mAIcelium/"] --> Mesh["mesh/"]
    Root --> Bin["bin/"]
    Root --> Projects["projects/"]
    Root --> Repos["repos/"]
    Root --> CursorDir[".cursor/"]
    Root --> ClaudeDir[".claude/"]
    Root --> AgentsDir[".agents/"]
    Root --> ConfigFiles["CLAUDE.md / AGENTS.md / WORKSPACE.md"]

    Mesh --> Rules["rules/"]
    Mesh --> Skills["skills/"]
    Mesh --> Commands["commands/"]
    Mesh --> Prompts["prompts/"]
    Mesh --> MCP["mcp/"]

    Skills --> Common["_common/"]
    Skills --> Clients["_clients/"]
    Skills --> Domains["_domains/"]
    Skills --> WorkspaceGuide["workspace-guide/ (native)"]

    Common --> CodeReview["structured-code-review/"]
    Common --> Planning["planning/"]
    Common --> GitWorkflow["git-workflow/"]
    Common --> Testing["testing/"]
    Common --> Documentation["documentation/"]

    Domains --> FrontendReact["frontend-react/"]
    Domains --> BackendPython["backend-python/"]
    Domains --> DevOps["devops/"]
```

The tree is an example. The workspace-native rules and the `workspace-guide` skill live directly in `mesh/rules/` and `mesh/skills/`; the content under `_common/`, `_domains/` and `_clients/` comes from the mesh layers registered in `WORKSPACE.md` (see [Mesh layers](#mesh-layers)), so its names depend on them.

### What each directory does

| Directory | Purpose |
|-----------|---------|
| `mesh/rules/` | Rules (`.mdc` files with frontmatter) that agents must follow. The workspace-native rules (identity, conventions, commit format, documentation language, claims and evidence) sit directly in `mesh/rules/`; domain and client rules provided by layers are materialized into `_domains/` and `_clients/`. |
| `mesh/skills/` | Reusable capabilities. Each skill has a `SKILL.md` with instructions the agent reads before performing a task. Workspace-native skills (such as `workspace-guide`) sit directly in `mesh/skills/`; layer skills are materialized into `_common/`, `_domains/` and `_clients/`. |
| `mesh/commands/` | Agent command definitions (e.g., what happens when a user types `/add_project`). Includes `scripts/` with Python implementations for fuzzy matching. |
| `mesh/prompts/` | Reusable prompt templates with `{{placeholders}}` for common tasks (PR review, debugging, feature planning). |
| `mesh/mcp/` | **Symlink** to an external MCP definitions directory registered in `WORKSPACE.md` under `mcp_source:`. Its `*.json` files are IDE-agnostic MCP server definitions. `sync_symlinks.py` merges them into `.mcp.json`, `.cursor/mcp.json`, and `.agents/mcp.json`. The external directory is pluggable via `bin/add_mcp_source.py` / `bin/remove_mcp_source.py` and is never tracked by this workspace's git. |
| `bin/` | Python scripts that automate workspace operations. |
| `projects/` | Symlinks to active repos. This is where agents work — they never touch files outside their project. |
| `repos/` | YAML registry of all available repos with paths, tech stacks, and metadata. |

## How each IDE discovers knowledge

<p align="center">
  <img src="assets/mAIcelium-ide-discovery.png" alt="IDE discovery mechanisms" width="720" />
</p>

Each IDE has a different mechanism for discovering rules and skills. mAIcelium adapts to each one:

### Cursor

Cursor scans `.cursor/rules/` for rule files and `.cursor/skills-cursor/` for skill directories. mAIcelium creates **individual symlinks** for each rule and skill:

```
.cursor/rules/maicelium-identity.mdc → ../../mesh/rules/maicelium-identity.mdc
.cursor/rules/domain--software--coding-standards.mdc → ../../mesh/rules/_domains/software/coding-standards.mdc
.cursor/rules/acme--style-guide.mdc  → ../../mesh/rules/_clients/acme/style-guide.mdc
.cursor/skills-cursor/structured-code-review → ../../mesh/skills/_common/structured-code-review
.cursor/skills-cursor/planning       → ../../mesh/skills/_common/planning
```

Domain rules are named `domain--<domain>--<file>.mdc` and client rules `<client>--<file>.mdc`; skills use one flat namespace (see below). When a project is plugged in, its rules and skills are also symlinked with a prefix:

```
.cursor/rules/my-api--eslint-rules.mdc  → /home/user/dev/my-api/.cursor/rules/eslint-rules.mdc
.cursor/skills-cursor/my-api--testing   → /home/user/dev/my-api/.cursor/skills/testing/
```

### Claude Code

Claude Code consumes the mesh through three channels: skills, rules and the generated project context.

**Skills — native discovery via symlinks.** Claude Code scans `.claude/skills/` for skill directories, exactly as Cursor scans `.cursor/skills-cursor/`. mAIcelium reflects the same flat namespace there:

```
.claude/skills/structured-code-review → ../../mesh/skills/_common/structured-code-review
.claude/skills/devops--terraform-workflow → ../../mesh/skills/_domains/devops/terraform-workflow
.claude/skills/acme--jira-workflow → ../../mesh/skills/_clients/acme/jira-workflow
.claude/skills/my-api--testing      → /home/user/dev/my-api/.cursor/skills/testing/
```

The same flat names are used in `.cursor/skills-cursor/` and `.agents/skills/`: a native skill and a `_common` skill keep their folder name, a nested domain (a folder under `_domains/` without a `SKILL.md`) gives `<domain>--<child folder>`, a flat domain (the folder has a `SKILL.md`) is linked as `<domain>` plus `<domain>--<child>` for each child that has its own `SKILL.md`, and a client skill gives `<client>--<skill>`.

This is what makes a mesh skill *discoverable by description* in Claude Code — the agent gets the skill listed without having to browse `mesh/` by hand. The reflection is deliberately **workspace-local**: never `~/.claude/skills/`, which is the global personal scope and would leak workspace skills into every unrelated project on the machine, with absolute links that break the "all symlinks are relative" invariant.

**Rules — generated as native Claude Code rules.** Every sync copies the always tier into `.claude/rules/maicelium/`: each `mesh/rules/*.mdc` as `<rule>.md`, and each `mesh/rules/_domains/<d>/<r>.mdc` whose frontmatter does not say `alwaysApply: false` as `domain--<d>--<r>.md`, with the frontmatter dropped. Claude Code loads unscoped `.claude/rules/*.md` at launch and reloads them after compaction, so these rules no longer depend on the agent reading a file. They are real copies, not symlinks: a link resolving outside the workspace (a layer) is an external import that needs approval. The folder is gitignored and owned by the generator (`regenerate_claude_rules` in `bin/_lib/context.py`): files are rewritten only when their content changes, anything else in the folder is removed, and nothing outside it is touched. Client rules are not copied; they stay in the project's on-demand section.

**Project rules and skills — a generated context file.** Claude Code reads `CLAUDE.md` at the workspace root, which tells it:

1. Where the rules are: `./mesh/rules/`
2. Where the skills are: `./mesh/skills/` (canonical source; `.claude/skills/` is its reflection)
3. Where to find project-specific context: `.claude/projects-context.md`

The `projects-context.md` file is **auto-generated** by the scripts and read per project, on demand. It inlines every active project's rules in full, and lists its skills as an index rather than inlining their bodies — the skills are already loadable on demand through `.claude/skills/`, so inlining them too is the duplication that caused KI-001. A skill whose `SKILL.md` lacks the frontmatter Claude Code needs (`name` + `description`) cannot register natively, so those keep being inlined in full instead of silently disappearing.

### Antigravity

Antigravity uses `.agents/` with per-file symlinks for rules, flattened skills, workflows mapped from commands, and project data:

```
.agents/rules/maicelium-identity.mdc → ../../mesh/rules/maicelium-identity.mdc
.agents/skills/planning            → ../../mesh/skills/_common/planning
.agents/skills/devops--terraform-workflow → ../../mesh/skills/_domains/devops/terraform-workflow
.agents/workflows/add_project.md   → ../../mesh/commands/add_project.md
.agents/projects/<name>/plans      → <repo>/.cursor/plans
.agents/mcp.json                   (generated from mesh/mcp/*.json)
```

Legacy `.antigravity/` directories are automatically removed by `sync_symlinks.py`.

## Project lifecycle

<p align="center">
  <img src="assets/mAIcelium-project-flow.png" alt="Project plug/unplug flow" width="720" />
</p>

### Plugging in a project

When you run `python3 bin/add_project.py my-api ~/dev/my-api`:

```mermaid
sequenceDiagram
    actor User
    participant Script as add_project.py
    participant FS as File System
    participant WS as WORKSPACE.md
    participant Claude as projects-context.md

    User->>Script: add_project.py my-api ~/dev/my-api
    Script->>FS: Create symlink projects/my-api → ~/dev/my-api
    Script->>FS: Create .cursor/rules, .cursor/skills-cursor, .claude/skills, .agents/rules and .agents/skills if missing
    Script->>FS: Symlink project rules to .cursor/rules/my-api--*
    Script->>FS: Symlink project skills to .cursor/skills-cursor/my-api--* and .claude/skills/my-api--*
    Script->>WS: Add entry with name, path, timestamp
    Script->>Claude: Regenerate .claude/projects-context.md
    Script->>FS: Regenerate mAIcelium.code-workspace
    Script->>FS: Update permissions.additionalDirectories in .claude/settings.local.json
    Script->>User: Done — project connected
```

The project's data folders under `.agents/projects/my-api/` are linked by `sync_symlinks.py`, not by `add_project.py`.

### Unplugging a project

When you run `python3 bin/remove_project.py my-api`:

```mermaid
sequenceDiagram
    actor User
    participant Script as remove_project.py
    participant FS as File System
    participant WS as WORKSPACE.md
    participant Claude as projects-context.md

    User->>Script: remove_project.py my-api
    Script->>FS: Remove my-api--* symlinks from .cursor/rules, .cursor/skills, .cursor/skills-cursor, .claude/skills, .agents/rules and .agents/skills (links into mesh/ stay)
    Script->>FS: Remove projects/my-api symlink only
    Note over FS: Original repo at ~/dev/my-api is untouched
    Script->>FS: Remove .agents/projects/my-api/
    Script->>WS: Remove entry from project list
    Script->>Claude: Regenerate .claude/projects-context.md
    Script->>FS: Regenerate mAIcelium.code-workspace
    Script->>FS: Update permissions.additionalDirectories in .claude/settings.local.json
    Script->>User: Done — project disconnected
```

### Syncing symlinks

`bin/sync_symlinks.py` is the "rebuild everything" command. Use it when:

- You've manually edited `mesh/` (added rules or skills)
- Symlinks are broken (e.g., after moving the workspace)
- You want to ensure everything is consistent

It first checks that symlinks can be created (if not, it exits with code 2 and a message about enabling Developer Mode on Windows). It then runs in two phases, because the second one reads what the first one writes into `mesh/`. Only dangling symlinks are removed; every link is recreated.

Phase 1 writes into `mesh/`:

1. Removes dangling symlinks in `.cursor/rules/` and `.cursor/skills-cursor/`, and (up to three levels deep) in `mesh/layers/`, `mesh/skills/{_common,_domains,_clients}/` and `mesh/rules/{_domains,_clients}/`
2. Materializes each layer registered under `mesh_layers:` (see [Mesh layers](#mesh-layers)): links `mesh/layers/<name>` to the registered path, then links the layer's skills and rules into `mesh/skills/{_common,_domains,_clients}/` and `mesh/rules/{_domains,_clients}/`. A real file or folder already in the way is reported as drift, except a folder with no entries at all, which is replaced by the layer's link in the same run; when two layers ship the same path the first registered wins with a `Layer collision` warning. An empty real folder directly under `mesh/skills/_common/` or `mesh/skills/_domains/` that no layer claims (a placeholder left by an older `init`) is removed

Phase 2 reflects `mesh/` outward:

3. Recreates the rule symlinks (global, `domain--<domain>--<file>.mdc` and `<client>--<file>.mdc`) in `.cursor/rules/` and `.agents/rules/`, after removing dangling links from the latter
4. Recreates the skill symlinks in `.cursor/skills-cursor/` and in `.claude/skills/` (dangling links removed first); both use the same flat names
5. Re-imports rules, skills and data folders from all currently plugged-in projects: rules into `.cursor/rules/`, skills into `.cursor/skills-cursor/` and `.claude/skills/`, data folders into `.agents/projects/<name>/`
6. Removes legacy `.antigravity/` if present, then recreates the flat skill symlinks in `.agents/skills/` (dangling links removed first)
7. Maps `mesh/commands/*.md` to `.agents/workflows/`
8. Mounts `mesh/mcp/` as a symlink to the directory registered under `mcp_source:` in `WORKSPACE.md` (or unmounts it when no source is registered)

Finally it regenerates the files that are not part of the link plan:

9. Writes `.mcp.json`, `.cursor/mcp.json` and `.agents/mcp.json` from `mesh/mcp/*.json`
10. Regenerates `.claude/projects-context.md` and the always-tier rule copies in `.claude/rules/maicelium/`
11. Appends a "Project-specific context" section to `CLAUDE.md` if it does not mention `projects-context.md` yet
12. Regenerates `mAIcelium.code-workspace`
13. Lists the real paths of mounted repos outside the workspace in `permissions.additionalDirectories` of `.claude/settings.local.json`, and records what it added in `.claude/maicelium-additional-dirs.json`

Flags:

| Flag | Effect |
|------|--------|
| `--fix-drift` | Converts layer-managed real files or folders into symlinks when their content matches the layer. Divergent ones are reported and left untouched |
| `--dry-run` | Prints the action plan without changing anything. It cannot preview the reflections of a layer that is not materialized yet, because `mesh/` is read before phase 1 runs |
| `--check-only` | Computes drift only: prints each drifted path to stderr and exits 1, or exits 0 when there is none |

After a complete run it exits 3 if `WORKSPACE.md` has a `mesh_layers:` line but no layer could be read from it.

## The `mai` CLI (command router)

`maicelium_cli.py` (repo root) is a thin router exposed as the `mai` console
script (`pip install -e .`) plus committed `mai` / `mai.cmd` shims for zero-install
use. It maps friendly verbs to the real scripts and dispatches via **subprocess**
(`sys.executable <script>`), never importing them — so each script keeps its own
argument parsing, encoding handling and exit code, which `mai` passes through
verbatim. Everything after the verb is forwarded untouched; only `--root`,
`--version` and `--help` are consumed before the verb.

The workspace root is resolved in order: `--root` → `MAICELIUM_ROOT` → upward
search for a directory containing `bin/_bootstrap.py` + `mesh/` (nearest ancestor)
→ the `maicelium_cli.py` directory. The resolved root is exported as
`MAICELIUM_ROOT` to the child so every downstream resolver agrees. If no workspace
can be located, `mai` exits 2 with an actionable message. See `docs/reference.md`
for the full verb table.

## Rules and skills taxonomy

The tree below is an example. The names under `_domains/` and `_clients/`, and the skills under `_common/`, depend on the layers registered in `WORKSPACE.md`; the rules directly under `mesh/rules/` and the `workspace-guide` skill are workspace-native.

```mermaid
graph TD
    Mesh["mesh/"] --> RulesDir["rules/"]
    Mesh --> SkillsDir["skills/"]

    RulesDir --> Identity["maicelium-identity.mdc — Framework identity, safety and language"]
    RulesDir --> WsConventions["workspace-conventions.mdc — Source of truth and naming"]
    RulesDir --> Commits["commit-conventions.mdc — Conventional Commits"]
    RulesDir --> DocLang["documentation-language.mdc — AI config and technical docs in English"]
    RulesDir --> Claims["claims-and-evidence.mdc — Claims and evidence"]
    RulesDir --> RulesDomains["_domains/ — Tech-stack rules (from a layer)"]
    RulesDir --> RulesClients["_clients/ — Client rules (from a layer)"]

    RulesDomains --> Coding["software/coding-standards.mdc"]
    RulesClients --> AcmeRule["acme/style-guide.mdc"]

    SkillsDir --> WG["workspace-guide — Native"]
    SkillsDir --> CommonDir["_common/ — Universal (from a layer)"]
    SkillsDir --> ClientsDir["_clients/ — Per-client (from a layer)"]
    SkillsDir --> DomainsDir["_domains/ — Tech stacks (from a layer)"]

    CommonDir --> PL["planning"]
    CommonDir --> CR["structured-code-review"]
    ClientsDir --> AcmeSkill["acme/jira-workflow"]
    DomainsDir --> BP["backend-python"]
    DomainsDir --> DV["devops/terraform-workflow"]
```

### How rules work

Rules are `.mdc` files (markdown with frontmatter) in `mesh/rules/`. Rules with `alwaysApply: true` in their frontmatter are injected automatically into every agent context. Domain-specific rules provided by a layer live in `mesh/rules/_domains/` (e.g., `software/coding-standards.mdc`).

Rules are **prescriptive** — they tell the agent what it must do or avoid.

### How skills work

Skills are directories with a `SKILL.md` that the agent reads before performing a specific type of task. Skills are **instructional** — they teach the agent how to do something.

A skill directory can also contain reference files, templates, and examples:

```
mesh/skills/_common/structured-code-review/
└── SKILL.md         # Instructions for performing code reviews
```

### Skill categories

- **Directly under `mesh/skills/`** — Skills native to the workspace itself (e.g., `workspace-guide`).
- **`_common/`** — Skills that apply to any project regardless of tech stack.
- **`_clients/`** — Skills specific to a particular client or engagement.
- **`_domains/`** — Skills tied to a technology (React, Python, DevOps, etc.).

## Mesh layers

The built-in `mesh/` directory contains the workspace-native rules and the `workspace-guide` skill. Everything else (universal and tech-stack skills, domain rules, and context-specific knowledge tied to a particular engagement or organizational scope) comes from **mesh layers**: external git repos that `sync_symlinks.py` materializes into `mesh/`.

### Layer structure and routing convention

A mesh layer is a plain git repo with `rules/` and/or `skills/` directories. Inside each, two folder names are **reserved** and trigger shared routing; everything else is treated as client-scoped content.

```
mesh-<name>/
├── skills/
│   ├── _common/                      # ← reserved: universal skills
│   │   └── <skill>/SKILL.md
│   ├── _domains/                     # ← reserved: tech-stack skills
│   │   ├── <domain>/SKILL.md         #    flat domain (the folder is the skill)
│   │   └── <domain>/<sub>/SKILL.md   #    nested domain (each child is a skill)
│   └── <skill>/                      # ← anything else: client-scoped
│       └── SKILL.md
└── rules/
    ├── _domains/                     # ← reserved: tech-stack rules
    │   └── <domain>/<rule>.mdc
    └── <rule>.mdc                    # ← anything else: client-scoped
```

`sync_symlinks.py` walks each registered layer and reflects its content into `mesh/` using this exact mapping:

| Path inside the layer                          | Reflected into                                            |
|------------------------------------------------|-----------------------------------------------------------|
| `skills/_common/<sk>/`                         | `mesh/skills/_common/<sk>/`                               |
| `skills/_domains/<sk>/`                        | `mesh/skills/_domains/<sk>/`                              |
| `skills/<other>/` (any folder name not above)  | `mesh/skills/_clients/<client>/<other>/`                  |
| `rules/_domains/<domain>/<r>.mdc`              | `mesh/rules/_domains/<domain>/<r>.mdc`                    |
| `rules/<r>.mdc` (flat at the layer root)       | `mesh/rules/_clients/<client>/<r>.mdc`                    |

The only "magic" tokens are `_common` and `_domains`. Anything that does not match those falls back to the client bucket. There is no metadata inside the layer to declare a different intent — classification is purely structural.

When two layers ship the same reflected path (the same `_common` skill, skill domain, domain rule, or client entry under a shared `client`), the layer listed first in `mesh_layers:` wins and every sync prints a `Layer collision` warning naming both layers. A skill domain (`skills/_domains/<sk>/`) is linked as one folder, so the losing layer contributes none of that domain's skills. To change the winner, reorder `mesh_layers:` or rename the entry in one layer.

A single layer can mix all three buckets or carry just one (for example, only `_common` and `_domains`, or only flat client content).

### WORKSPACE.md

Layers are declared in the `mesh_layers:` section of `WORKSPACE.md`. **A layer must be registered here. Without an entry, `sync_symlinks.py` ignores the layer entirely.** On every sync, `mesh/layers/<name>` is created as a symlink to the registered `path`; a real directory already at `mesh/layers/<name>` is used as is when it is that path, and left untouched with a warning otherwise. A layer whose path does not exist is skipped with a warning.

```yaml
mesh_layers:
- name: my-layer
  path: ~/Dev/mesh-my-layer
  client: my-layer        # bucket name for flat content (defaults to <name>)
  repo: https://github.com/org/mesh-my-layer  # optional, for documentation
```

`name` identifies the layer. `client` is the namespace used for `_clients/<client>/` reflections; if omitted, it defaults to `name`. `path` may be absolute, start with `~`, or be relative to the workspace root.

### Adding a layer

```bash
python3 bin/add_mesh_layer.py <name> <path> [--client <prefix>] [--repo <url>]
```

`<name>` and `<path>` may come in either order (or be given as `--name` and `--path`). The script registers the layer in `WORKSPACE.md` (an entry already there is not added twice) and runs `sync_symlinks.py`, which materializes the layer into `mesh/` and reflects it into `.cursor/`, `.claude/` and `.agents/`.

### Removing a layer

```bash
python3 bin/remove_mesh_layer.py <name>
```

Removes the layer's `<client>--*` symlinks from `.cursor/rules/`, `.cursor/skills-cursor/`, `.agents/rules/` and `.agents/skills/`, the symlinks under `mesh/skills/{_common,_domains,_clients}/` and `mesh/rules/{_domains,_clients}/` that point into the layer (and `_clients/<client>/` once empty), the `mesh/layers/<name>` symlink and the `WORKSPACE.md` entry. It then runs `sync_symlinks.py`, which drops the now-dangling links in `.claude/skills/` and regenerates `.claude/projects-context.md` and `.claude/rules/maicelium/`. The layer repo on disk is left untouched.

### Setting up on a new machine

Clone the workspace, then clone each layer repo into `mesh/layers/` and register it:

```bash
git clone git@github.com:your-org/maicelium ~/Dev/mAIcelium
cd ~/Dev/mAIcelium

# Clone each layer into mesh/layers/
git clone git@github.com:your-org/mesh-acme mesh/layers/acme

# Register and sync
python3 bin/add_mesh_layer.py acme mesh/layers/acme --client acme
```

`mesh/layers/` is gitignored — each layer is a standalone repo cloned independently.

### How layers are assembled

At sync time, `sync_symlinks.py` works in two steps:

- **Materialization into `mesh/`:** `mesh/layers/<name>` points at the layer, and the layer's skills and rules are linked into `mesh/skills/{_common,_domains,_clients}/` and `mesh/rules/{_domains,_clients}/` following the routing table above. The links go through `mesh/layers/<name>`, so they stay valid if the layer's path changes.
- **Reflection into the IDE folders**, the same as for native content: rules into `.cursor/rules/` and `.agents/rules/` (`domain--<domain>--<file>.mdc` and `<client>--<file>.mdc`), and skills into `.cursor/skills-cursor/`, `.claude/skills/` and `.agents/skills/` (`<skill>`, `<domain>--<skill>` and `<client>--<skill>`). Always-on domain rules are also copied into `.claude/rules/maicelium/`; client rules are not.

`.claude/projects-context.md` includes the layer's rules and skills in the section of the project whose name matches the layer's `client`.

### Core layer — externalizing common and domain content

The `_common` skills and `_domains` rules and skills can live in a standalone layer repo, so they are independently versionable and swappable. Such a layer is registered like any other: it carries `skills/_common/`, `skills/_domains/` and `rules/_domains/`, and sync links its entries one by one into the matching `mesh/` folders (it creates those folders itself).

What stays in `mesh/` regardless:

| Content | Why |
|---------|-----|
| `maicelium-identity.mdc`, `workspace-conventions.mdc` | Framework identity and workspace mechanics |
| `documentation-language.mdc`, `commit-conventions.mdc`, `claims-and-evidence.mdc` | Universal engineering conventions |
| `skills/workspace-guide` | Framework-specific onboarding |

### Separation of concerns

| Scope | Where it lives | Visibility |
|-------|---------------|------------|
| Framework identity and workspace mechanics | `mesh/` (this repo) | Public |
| Domain rules and common/domain skills | `mesh/layers/core/` (standalone repo) | Swappable |
| Context-specific rules/skills | `mesh/layers/<name>/` (separate repo) | As needed |

This keeps the workspace composable at every level: swap the core layer to change the baseline knowledge, add client layers for engagement-specific context.

## MCP source

MCP server definitions follow the same pluggable pattern as layers, but as a single singleton mount. The workspace does not ship any MCP `.json` files of its own — `mesh/mcp/` is a symlink to an external directory registered in `WORKSPACE.md`:

```yaml
mcp_source:
  path: /absolute/path/to/mcp-repo
  repo: git@github.com:org/mcp-repo.git   # optional, documentation only
```

### Lifecycle

```bash
# Mount an external MCP directory
python3 bin/add_mcp_source.py /path/to/external-mcp-repo [--repo <url>]

# Unmount (external directory is never touched)
python3 bin/remove_mcp_source.py
```

`sync_symlinks.py` reads `mcp_source:` and ensures `mesh/mcp/` points to the registered directory. If no source is registered, `mesh/mcp/` is left unmounted and the generated `.mcp.json`, `.cursor/mcp.json`, and `.agents/mcp.json` emit an empty `mcpServers` object.

### Why this shape

Unlike skills/rules — which are multi-source (many layers contribute) — MCP definitions are typically workspace-wide and benefit from a single source. Keeping the source external and pluggable means:

- The same external repo can be mounted simultaneously in multiple workspaces (e.g., both `mAIcelium` and `private-layer`) without duplication.
- Organization-specific endpoints and config stay in your own private repo.
- The framework repo stays free of any per-user or per-org MCP data.

### Gitignore

`mesh/mcp` is listed in `.gitignore` so the symlink is never accidentally committed. The external directory has its own git (or none) — that is the user's choice.

## Auto-generated files

Several files and directories in the workspace are generated by scripts and should not be edited by hand (`.claude/settings.local.json` is the exception: sync manages only its `additionalDirectories` entries):

| File / Directory | Generated by | Purpose |
|-----------------|-------------|---------|
| `WORKSPACE.md` | `add_project.py`, `remove_project.py`, `add_mesh_layer.py`, `remove_mesh_layer.py`, `add_mcp_source.py`, `remove_mcp_source.py` | Lists active projects, registered layers, and the current MCP source |
| `mesh/mcp` | `sync_symlinks.py` (driven by `mcp_source:` in WORKSPACE.md) | Symlink to the external MCP definitions directory |
| `mesh/layers/<name>`, and the layer entries in `mesh/skills/{_common,_domains,_clients}/` and `mesh/rules/{_domains,_clients}/` | `sync_symlinks.py` (driven by `mesh_layers:` in WORKSPACE.md) | Symlinks that materialize registered layers into `mesh/` |
| `.claude/projects-context.md` | `_lib/context.py` → `regenerate_claude_context()` | Rules of active projects (inlined) and an index of their skills, for Claude Code |
| `.claude/rules/maicelium/*.md` | `_lib/context.py` → `regenerate_claude_rules()` | Workspace and always-on domain rules, loaded natively by Claude Code |
| `.claude/skills/` | `sync_symlinks.py`, `add_project.py` | Flat skill symlinks from `mesh/` and plugged-in projects, discovered natively by Claude Code |
| `.claude/settings.local.json`, `.claude/maicelium-additional-dirs.json` | `_lib/context.py` → `regenerate_claude_local_settings()` (called by `sync_symlinks.py`, `add_project.py`, `remove_project.py`) | Real paths of mounted repos in `permissions.additionalDirectories`, and the list of entries the generator added so a later run removes only those. Other keys and your own entries are kept |
| `.claude/hook-failures.log` | the guard hooks | Log of hook failures (the hooks fail closed) |
| `.cursor/rules/`, `.cursor/skills-cursor/` | `sync_symlinks.py` | Per-file symlinks from `mesh/` for Cursor |
| `.agents/` | `sync_symlinks.py` | Rules, skills, workflows, project data, and MCP for Antigravity |
| `.mcp.json`, `.cursor/mcp.json`, `.agents/mcp.json` | `sync_symlinks.py` | MCP server configs generated from `mesh/mcp/*.json` |
| `mAIcelium.code-workspace` | `_lib/context.py` → `regenerate_workspace_file()` | Multi-root VS Code workspace file |

## Fuzzy matching

Slash commands (`/add_project`, `/remove_project`) use Python scripts in `mesh/commands/scripts/` with a fuzzy matching module (`fuzzy.py`). The matching strategy works in priority order:

1. **Exact normalized match** — ignores case, hyphens, underscores, spaces.
2. **Substring containment** — if one candidate contains the input (or vice versa) and it's unambiguous.
3. **Bigram similarity** — Jaccard index over character bigrams, with a 0.4 threshold and 0.15 disambiguation margin.

When the input is ambiguous, the command returns candidates and asks the agent (who then asks the user) to clarify.

## Git separation

By default, the workspace has its own `.git` directory. When multiple projects are linked, this can cause IDE confusion — some IDEs detect git context from the workspace root instead of the linked project's repository.

`bin/separate_git.py` moves `.git` to a sibling directory (`<workspace>-git-backup/.git`) and creates a shell alias:

```bash
alias maicelium-git='git --git-dir=.../mAIcelium-git-backup/.git --work-tree=.../mAIcelium'
```

The `/git_backup` agent command supports both modes (normal and separated) automatically.

## Security model

- **PreToolUse hooks:** two hooks are wired in `.claude/settings.json`, each for the tools its matcher names, and both delegate file decisions to the shared, stdlib-only `bin/hooks/_policy.py`. Claude Code runs them natively. Cursor runs them too, through its import of Claude Code hooks, and there every `ask` becomes a deny because Cursor does not enforce confirmation on that hook; Antigravity runs none. The full model is in [`security-model.md`](security-model.md).
  - `bin/hooks/guard_write.py` (matcher `Write|Edit|MultiEdit|NotebookEdit`) is the write-scope boundary. A write is allowed only when its **resolved** path falls under a write root: the workspace, the repos mounted under `projects/`, `mesh/layers/` and `mesh/mcp`, `~/.claude/plans/`, the project's auto-memory, the session scratchpad and plain temp directories. Inside the roots, name rules deny `.env*`, `.git` internals, lockfiles and auto-generated workspace files, and **ask** for agent settings, key material and the guard files themselves.
  - `bin/hooks/guard_bash.py` (matcher `Bash|Shell|PowerShell`) is a **best-effort speed-bump** for destructive shell commands (e.g., `rm -rf /`, `git push --force` to `main`). It skips heredoc bodies and quoted phrases, which are data, and routes every redirection and `tee` target through the same write policy. It is **not a security boundary**: a program the agent runs can still write anywhere the user can.
  - Both hooks **fail closed**: invalid input or any unexpected exception is a deny, logged to `.claude/hook-failures.log`.
- Agents write inside the workspace and the repos it mounts. This write-scope constraint, enforced by `guard_write.py` and human review of `ask` decisions, is the actual security boundary, not `guard_bash.py`.
- Agents must **never write** to the generated paths: `.cursor/`, `.agents/`, `.claude/skills/`, `.claude/rules/maicelium/`, `.claude/projects-context.md`, `WORKSPACE.md` and `mAIcelium.code-workspace`. `guard_write.py` denies them. `.claude/settings.json` and `.claude/commands/` are tracked and maintained by hand; a change to a `.claude/settings*.json` file asks for confirmation.
- Scripts **never run** `rm -rf` on symlink targets — only the symlink is removed.
- `.claude/settings.json` defines allowed bash operations including `python3 mesh/commands/scripts/*` and wires the protection hooks.
- The `.gitignore` excludes `projects/` (contains user-specific symlinks), `WORKSPACE.md` (dynamic state), `repos/_registry.yaml` (contains local paths), `.claude/projects-context.md` (auto-generated), and `bin/.git-alias.sh` (contains local paths).

## Multi-agent coordination

When multiple agents (from different IDEs) work on the same project simultaneously, conflicts are resolved at the git level — as if they were two human developers. Each agent makes atomic, descriptive commits following the [commit conventions](reference.md#commit-conventions).
