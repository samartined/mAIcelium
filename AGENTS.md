# Agent Configuration — mAIcelium

## Global rules for all agents
- Always read `./mesh/rules/maicelium-identity.mdc` before any action.
- Never modify generated paths: `.cursor/`, `.agents/`, `.claude/skills/`,
  `.claude/rules/maicelium/`, `.claude/projects-context.md`. The tracked
  `.claude/settings.json` and `.claude/commands/*.yaml` are changed only on purpose.
- New AI resources go in `mesh/` — see `mesh/skills/workspace-guide/SKILL.md`.
- Only work inside the indicated project in `projects/`.
- Never run `rm -rf` on symlink targets in `projects/`.

## Allowed permissions
- Full read access to the workspace.
- Write access only inside `projects/<active-project>/` (the guard allows any repo
  mounted under `projects/`, `mesh/layers/` or `mesh/mcp`, plus the session scratchpad;
  see `docs/security-model.md`).
- Write access inside `mesh/` for new rules, skills, commands, and prompts.
- Changes to `bin/hooks/`, `bin/py.sh`, `bin/py.cmd` and `.claude/settings*.json`
  need the user's confirmation.
- Execution of scripts in `bin/`.
- Execution of scripts in `bin/hooks/` (PreToolUse security checks).
- Execution of Python scripts: `python3 mesh/commands/scripts/*.py`.
- Execution of the `mai` CLI router (`maicelium_cli.py` / the `mai` and `mai.cmd` shims).

## The `mai` CLI
The workspace ships a `mai` command (install with `pip install -e .`, or run the
committed `./mai` / `mai.cmd` shims) that routes verbs to the `bin/` and
`mesh/commands/scripts/` scripts: `mai add`, `mai remove`, `mai sync`, `mai init`,
`mai list`, `mai health`, etc. It is the shell counterpart of the IDE slash
commands. Run `mai --help` for the full verb list. Everything after the verb is
forwarded verbatim to the underlying script.

## Multi-agent coordination
When two agents work on the same project simultaneously,
conflicts are resolved at the git level as if they were two developers.
Each agent must make atomic, descriptive commits.

## Language
Agents respond in Spanish. Code and technical artifacts stay in English.
