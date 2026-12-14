---
name: workspace-guide
description: >-
  - When an agent needs to create or modify AI configuration (rules, skills, commands, prompts). - When an agent is unsure where to place a new file in the workspace. - Automatically applied as orientation for any agent starting work in this workspace.
---
# Skill: Workspace Guide

## When to use
- When an agent needs to create or modify AI configuration (rules, skills, commands, prompts).
- When an agent is unsure where to place a new file in the workspace.
- Automatically applied as orientation for any agent starting work in this workspace.

## Core principle

> **Always write AI resources to their canonical source of truth. Edit layers
> directly; never edit the `mesh/` reflections of layer content; never edit
> the generated paths in `.cursor/`, `.agents/` and `.claude/` (listed below).**

There are two reflection tiers, and the agent must distinguish them:

```
mesh/layers/<layer>/...             ← TIER 1 source of truth (external repo, own .git)
         ↓  (symlink)
mesh/{skills,rules}/{_common,_domains,_clients}/...   ← tier-1 reflection (gitignored)
         ↓  (symlink)
.cursor/, .agents/, .claude/...                       ← tier-2 reflection (IDE dotfolders)
```

Writes to the generated dotfolder paths (`.cursor/`, `.agents/`, `.claude/skills/`,
`.claude/rules/maicelium/`, `.claude/projects-context.md`) are rejected by the
`guard_write.py` hook. `.claude/settings.json` and `.claude/commands/*.yaml` are
tracked and hand-maintained: change them only on purpose, and settings only with
the user's confirmation.
Writes to stale tier-1 reflections (real files under `mesh/skills/_common|_domains|_clients/`
or `mesh/rules/_domains|_clients/` whose realpath stays inside `mesh/` instead
of descending into `mesh/layers/`) are also rejected. The agent must edit the
layer path directly and commit inside the layer repo.

## Layer vs reflection — decision tree

Before editing any skill or rule:

1. Identify the path you intend to write to.
2. If it is under `mesh/skills/{_common,_domains,_clients}/…` or
   `mesh/rules/{_domains,_clients}/…`, resolve its real path:
   ```bash
   python3 -c "import os,sys; print(os.path.realpath(sys.argv[1]))" <file>
   ```
   - Realpath is inside a registered layer (under `mesh/layers/<layer>/…`, or
     under the external path that layer is registered at, since `mesh/layers/<layer>`
     may itself be a symlink) → the reflection is a proper symlink. Editing the reflection writes the layer transparently, but
     prefer addressing the layer path directly and always commit inside the
     **layer repo** (every layer has its own `.git`), not in mAIcelium.
   - Realpath is still under `mesh/skills/` or `mesh/rules/` (no layer) → **stale drift**.
     STOP. Port the change to the matching `mesh/layers/<layer>/…` path,
     commit inside the layer repo, then run `bin/py.sh bin/sync_symlinks.py --fix-drift`
     to convert the reflection to a symlink.
3. If the path is `mesh/rules/<name>.mdc`, `mesh/skills/<name>/SKILL.md`
   (flat, not under `_common|_domains|_clients`), `mesh/commands/…`,
   `mesh/prompts/…`, or anywhere under `bin/`, it is a mAIcelium-native
   resource. Edit directly and commit in the mAIcelium repo. `mesh/mcp/…` is
   not: it is a symlink to the external MCP source, so edit and commit there.
   Exception: the guards (`bin/hooks/**/*.py`, `bin/py.sh`, `bin/py.cmd`) and
   `.claude/settings*.json` are edited only with Write/Edit, and each change
   asks the user for confirmation; shell write verbs on them are denied.

To list active drift without changing anything:
```bash
bin/py.sh bin/sync_symlinks.py --check-only   # drift lines on stderr, exit 1 if any
bin/py.sh bin/sync_symlinks.py --dry-run      # preview of the whole plan
```
A normal run also prints a `Layer-managed drift detected: N reflection(s) ...`
section at the end when drift exists, but it syncs everything else too.

## File organization (canonical sources of truth)

| Resource                      | Location                                                            | Format                  |
|-------------------------------|---------------------------------------------------------------------|-------------------------|
| Native rule (mAIcelium)       | `mesh/rules/<name>.mdc`                                             | Markdown w/ frontmatter |
| Native skill (mAIcelium)      | `mesh/skills/<name>/SKILL.md`                                       | Markdown w/ frontmatter |
| Domain rule (shared)          | `mesh/layers/<layer>/rules/_domains/<domain>/<name>.mdc`            | Markdown w/ frontmatter |
| Client rule (shared)          | `mesh/layers/<layer>/rules/<name>.mdc`                              | Markdown w/ frontmatter |
| Universal skill (shared)      | `mesh/layers/<layer>/skills/_common/<name>/SKILL.md`                | Markdown w/ frontmatter |
| Domain skill (shared)         | `mesh/layers/<layer>/skills/_domains/<domain>/<name>/SKILL.md`      | Markdown w/ frontmatter |
| Client skill (shared)         | `mesh/layers/<layer>/skills/<name>/SKILL.md`                        | Markdown w/ frontmatter |
| Commands                      | `mesh/commands/<name>.md`                                           | Markdown                |
| Scripts                       | `mesh/commands/scripts/<name>.py`                                   | Python                  |
| Prompts                       | `mesh/prompts/<name>.md`                                            | Markdown + placeholders |

### Native vs shared — how to decide

A rule or skill is **mAIcelium-native** (lives directly in mAIcelium) when
it describes the workspace itself: architecture, conventions, hooks, slash
commands, identity. It has no reusable value outside this repo.

A rule or skill is **shared** (lives in a layer) when it encodes reusable
engineering practices, domain knowledge, IDE tooling, or client-specific
runbooks that any mAIcelium-style workspace could adopt by mounting the
same layer.

Examples of native: `workspace-guide`, `workspace-conventions`,
`maicelium-identity`, `commit-conventions`, `documentation-language`.

Examples of shared (in layer `core`): `terraform-workflow`, `gcp-iam`,
`incident-response`, `structured-code-review`, `refactoring`, `root-cause-debugging`,
`documentation`, `cursor-workspace-migration`.

### Layer routing — how `sync_symlinks.py` classifies content

Layers do not carry metadata. Classification is **structural**, driven by
folder names plus the `client:` field declared in `WORKSPACE.md`. Only
`_common` and `_domains` are reserved; any other folder is routed to the
client bucket of that layer.

| Path inside the layer                         | Reflected into                                  |
|-----------------------------------------------|-------------------------------------------------|
| `skills/_common/<sk>/`                        | `mesh/skills/_common/<sk>/`                     |
| `skills/_domains/<sk>/`                       | `mesh/skills/_domains/<sk>/`                    |
| `skills/<other>/`                             | `mesh/skills/_clients/<client>/<other>/`        |
| `rules/_domains/<domain>/<r>.mdc`             | `mesh/rules/_domains/<domain>/<r>.mdc`          |
| `rules/<r>.mdc` (flat at the layer root)      | `mesh/rules/_clients/<client>/<r>.mdc`          |

Three rules to keep in mind when authoring or moving content:

1. A layer must be **registered in `WORKSPACE.md → mesh_layers:`** for the
   sync to see it. A layer present on disk but unregistered is invisible.
2. To change the bucket of a skill or rule, **move the directory inside the
   owning layer** (between `_common/`, `_domains/<domain>/`, or flat) and
   re-run `bin/sync_symlinks.py`. Editing the reflection has no effect.
3. `client:` defaults to `name` if omitted. It only controls the namespace
   of the `_clients/<client>/…` bucket.

Lifecycle commands:

```bash
bin/py.sh bin/add_mesh_layer.py <name> <path> [--client <name>] [--repo <url>]
bin/py.sh bin/remove_mesh_layer.py <name>
```

`add_mesh_layer.py` updates `WORKSPACE.md` and runs the sync.
`remove_mesh_layer.py` removes the symlinks owned by that layer and the
`WORKSPACE.md` entry; the layer repo on disk is left untouched.

### Choosing where new content lives (decision tree for authors)

When creating a new rule or skill, decide the destination in this order:

1. **Does it describe the workspace itself** (architecture, hooks, slash
   commands, conventions, framework identity)?
   - Yes → mAIcelium-native. Place under `mesh/rules/<name>.mdc` or
     `mesh/skills/<name>/SKILL.md`. Commit in the mAIcelium repo.
2. **Is it knowledge that any mAIcelium-style workspace could reuse**
   (universal engineering practice, technology playbook, IDE-specific tooling
   that is not framework-internal)?
   - Yes, universal → `mesh/layers/<layer>/skills/_common/<name>/SKILL.md`.
   - Yes, tied to a tech stack or tool family → `mesh/layers/<layer>/skills/_domains/<domain>/<name>/SKILL.md`
     or `mesh/layers/<layer>/rules/_domains/<domain>/<name>.mdc`.
3. **Is it specific to a client/engagement** (their conventions, their tools,
   their tickets, their runbooks)?
   - Yes → flat under that client's layer:
     `mesh/layers/<client-layer>/skills/<name>/SKILL.md` or
     `mesh/layers/<client-layer>/rules/<name>.mdc`. The reflection lands under
     `_clients/<client>/…` automatically.

Always edit at the canonical source path and commit in the repo that owns it
(mAIcelium for native, the layer repo for shared/client). Never edit the
reflected paths under `mesh/{skills,rules}/{_common,_domains,_clients}/…`.

A layer can also work outside mAIcelium, in any Claude Code session, as a **kit**:

- `mai kit create <folder>` starts an empty one.
- `mai kit share <folder> --owner "<who>" --from <layer> --only <domain>` gives some of a
  layer's skills and rules to someone else, with no trace of the layer's owner.
- `mai kit update <folder>` brings a kit's engine up to date.
- `mai kit import plan <source>`, then `mai kit import apply <map> <folder>`, converts
  another tool's skills and rules.

A bare `<folder>` name goes to `kits/`, which git ignores; never create a kit elsewhere
inside the workspace. See "Kits" in `docs/reference.md`.

## Skill categories

- `_common/`  — Universal skills (any tech stack, any project)
- `_clients/` — Client-specific skills (scoped to a client's conventions)
- `_domains/` — Tech-stack-specific skills (React, Python, DevOps, etc.)

## Naming conventions

- Use **kebab-case** (hyphen-separated lowercase) for all file and directory names.
- Skill directory names: max 64 characters.
- Keep SKILL.md files under 500 lines.
- Rule files: descriptive name reflecting the rule's scope (e.g., `security-checklist.mdc`).

## Command response format

All slash commands should produce responses that end with an emoji-prefixed
status line:

| Emoji | Meaning     | Example                                        |
|-------|-------------|------------------------------------------------|
| ✅    | Success     | `✅ Pushed to **origin/main** — abc1234`       |
| ✔     | Step done   | `✔ Project 'my-api' added → ~/dev/my-api`     |
| ⚠️    | Warning     | `⚠️ Project 'my-api' is already linked.`       |
| ❌    | Error       | `❌ Path does not exist: ~/dev/missing`         |
| ❓    | Ambiguous   | `❓ **glo** is ambiguous: **globex**, **globex-devops**` |
| 🗑️    | Removed     | `🗑️ **my-api** unlinked.`                      |
| 📭    | Empty       | `📭 No projects are currently linked.`          |

## Symlink architecture

```
mesh/                          ← Single source of truth
├── rules/                   ← Global rules (all agents, all IDEs)
│   └── _domains/            ← Domain-scoped rules (e.g., software/)
├── skills/                  ← Organized by category
│   ├── _common/             ← Universal skills
│   ├── _domains/            ← Tech-stack skills (e.g., obsidian/, backend-python/)
│   └── _clients/            ← Client-specific skills
├── commands/                ← Command definitions + scripts
├── mcp/                     ← Symlink to the external MCP source (gitignored)
└── prompts/                 ← Reusable templates

.cursor/rules/       → symlinks to mesh/rules/*.mdc, domain--<domain>--<file>.mdc,
                       <client>--<file>.mdc and <project>--<file> (project rules)
.agents/rules/       → same rule links as .cursor/rules/ (no project rules)
.cursor/skills-cursor/, .claude/skills/, .agents/skills/
                     → one flat namespace of symlinks: native and _common skills by name,
                       <domain>--<skill>, <client>--<skill>; .cursor and .claude also get
                       <project>--<skill>
.agents/workflows/   → one symlink per mesh/commands/*.md
.claude/rules/maicelium/ → copies of mesh/rules/*.mdc + always-on _domains/ rules (loaded natively by Claude Code)
.claude/             → reads CLAUDE.md as entry point, projects-context.md for each project's rules
```

`.claude/skills/` is workspace-local by design. Never hand-link a skill into
`~/.claude/skills/`: that is the global personal scope, so the skill would load
in every unrelated project on the machine, and the link would have to be
absolute — breaking the relative-symlink invariant every other reflection keeps.
Run `bin/py.sh bin/sync_symlinks.py` instead; it manages all three dotfolders.

## Layer drift

When `bin/sync_symlinks.py` finds a reflection that is a real file/directory
instead of a symlink (typically leftover content from before the layer model),
it prints a drift report at the end of the run and takes no destructive
action (`--check-only` lists drift read-only and exits 1 when there is any).
A real directory with no entries at all is not drift: the sync replaces it
with the layer's link, or removes it from `mesh/skills/_common|_domains/` when
no layer claims it.
Two outcomes:

- **identical drift** — reflection matches the layer byte-for-byte. Re-run
  `bin/py.sh bin/sync_symlinks.py --fix-drift` to replace it with a symlink.
- **divergent drift** — reflection and layer differ. Resolve manually: port
  the delta into the layer path, commit in the layer repo, remove the stale
  reflection, then re-run the sync.

Never overwrite divergent drift blindly — it usually means a prior agent edited
the reflection instead of the layer.

## MCP configuration

MCP server definitions are `<name>.json` files in the external MCP source
(`bin/add_mcp_source.py` registers it and sync mounts it at `mesh/mcp/`, a gitignored
symlink). Edit and commit them in that source repo, not in mAIcelium. Each file is
IDE-agnostic; sync reads only `name` (defaults to the file name) and `config`:

```json
{
  "name": "server-name",
  "config": {
    "type": "http",
    "url": "https://mcp.example.com/v1/mcp"
  }
}
```

`sync_symlinks.py` generates `.mcp.json` (Claude Code), `.cursor/mcp.json`
(Cursor) and `.agents/mcp.json` (Antigravity) from these definitions. All three
are auto-generated and gitignored. Each IDE authenticates its own OAuth session
independently — credentials are never stored in `mesh/`.

## Auto-generated files (do not edit)

- `WORKSPACE.md` — updated by `bin/add_project.py` / `bin/remove_project.py` and the layer and MCP commands
- `.claude/projects-context.md` — regenerated by `bin/_lib/` (rules and skills index of each active project)
- `.claude/rules/maicelium/*` — copies of the workspace rules and the always-on domain rules, written by
  `bin/sync_symlinks.py` for Claude Code to load natively; edit `mesh/rules/` or the owning layer instead
- `.claude/skills/*`, `.cursor/rules/*`, `.cursor/skills-cursor/*`, `.agents/rules/*`,
  `.agents/skills/*`, `.agents/workflows/*` — symlinks created by `bin/init.py` / `bin/sync_symlinks.py`
- `.mcp.json`, `.cursor/mcp.json`, `.agents/mcp.json` — generated by `bin/sync_symlinks.py` from `mesh/mcp/`
- `mesh/{skills,rules}/{_common,_domains,_clients}/*` — layer reflections materialized by
  `bin/sync_symlinks.py`; the source of truth lives in `mesh/layers/<layer>/`

## What NOT to do

- ❌ Never edit generated files in `.cursor/`, `.agents/`, `.claude/skills/` or `.claude/rules/maicelium/`.
- ❌ Never edit stale tier-1 reflections under `mesh/{skills,rules}/{_common,_domains,_clients}/…` — edit the matching layer path.
- ❌ Never create new rules/skills in the dotfolders.
- ❌ Never hand-link skills into `~/.claude/skills/` — use the sync, which reflects into the workspace-local `.claude/skills/`.
- ❌ Never move or rename files in dotfolders (they're symlinks).
- ❌ Never delete symlinks manually — use `bin/sync_symlinks.py` to rebuild.
- ❌ Never modify `WORKSPACE.md` or `.claude/projects-context.md` by hand — they're auto-generated.
- ❌ Never run `bin/py.sh bin/sync_symlinks.py --fix-drift` when the drift report shows `divergent` entries — resolve them first by porting the delta to the layer.
