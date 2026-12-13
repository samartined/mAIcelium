# Roadmap / Backlog

Tracked follow-up work after the bash → Python migration (Phases 1–6b, completed
2026-06-12). Items here were deferred deliberately by the migration councils, not
forgotten. Severity reflects impact, not effort.

Status legend: **[done]** shipped · **[partly done]** some of it shipped, the rest is described in the item · **[planned]** agreed, not started · **[idea]** worth doing, undecided.

---

## Phase 7 — Hardening (the four big ones)

### 7.1 Installable package  [partly done]
Promote `bin/_lib/` to an installable package (`maicelium/` + `pyproject.toml`,
installed via `uv pip install -e .` or `pip install -e .`) with console entry
points. Removes the per-script `sys.path` bootstrap and the `tests/` path shims,
enables `mypy`, and makes the CLI invokable as `maicelium-sync` etc. regardless of
CWD.

What exists: `pyproject.toml` (setuptools, `requires-python >=3.11`, no
dependencies) with one console script, `mai = maicelium_cli:main`, and the
`mai-install` CI job that checks the editable install. What does not: only the
`maicelium_cli` module is packaged (`py-modules = ["maicelium_cli"]`), so `bin/`
and `bin/_lib/` are not an installable package, the scripts still bootstrap
`sys.path` through `bin/_bootstrap.py`, there is no `mypy` configuration and no
per-script entry points. A non-editable install is unsupported (see KI-002).
`init.py` still adds no install step, to keep Windows-native first runs simple.

### 7.2 Single-orchestrator CLI  [done]
One entry point, `mai <verb>`, implemented in `maicelium_cli.py` (verb registry
`VERBS`, `mai --help` generated from it). The `bin/*.py` scripts stay as the
implementation behind it; the committed `./mai` and `mai.cmd` shims work without
an install. Verbs are listed in `docs/reference.md`.

### 7.3 CI matrix  [done]
`.github/workflows/ci.yml` runs `pytest` on ubuntu and windows with Python 3.11
and 3.12 on every pull request and on pushes to `main` and `dev`, with
`requirements-dev.txt` pinning `pytest`. It asserts symlink privilege on Windows
and fails on any skipped test there, and adds a no-symlink simulation job and a
`mai install` job.

### 7.4 WORKSPACE.md parser → PyYAML/TOML  [idea, conditional]
The current YAML-light parser/writer in `bin/_lib/workspace.py` and
`bin/_lib/workspace_writer.py` is hand-rolled (zero external deps, intentional).
Migrate to PyYAML, or switch the on-disk format to TOML (`tomllib`, stdlib), **only
if** parser fragility produces ≥3 real issues. Until then the hand-rolled parser is
covered by fixtures and stays dependency-free.

---

## Smaller follow-ups (admissible items from the councils)

- **Drift detection ignores mode/ownership** — `bin/sync_symlinks.py` `_deep_equal`
  uses `filecmp.cmp(shallow=False)` (content only). `--fix-drift` can therefore drop
  executable bits / ACLs when collapsing an identical reflection to a symlink.
  Either include `st_mode` in the comparison or document the limitation. [idea]
- **`separate_git` alias quoting** — `bin/separate_git.py` interpolates `git_backup`
  and workspace paths into the shell alias without `shlex.quote`; breaks on paths
  containing quotes/odd spaces. [planned]
- **`_drop_empty_section_marker` on malformed input** — in
  `bin/_lib/workspace_writer.py`, if non-canonical content sits under a bare
  `mesh_layers:` marker (indented comments / stray lines), removing the last layer
  drops the marker and can orphan those lines. Harmless for writer-generated files;
  fix or fail-loud for hand-edited ones. (Adversarial finding T4-e.) [idea]
- **Type hints on the `_lib` public API** — `workspace_writer.py` and the loaders
  lack annotations despite `from __future__ import annotations`. Add signatures
  (enables `mypy`, pairs with 7.1). [planned]
- **Magic constants** — hardcoded YAML indent (`"  "`, `indent = 2`) in the writer
  should be a named module constant. [idea]
- **Test ergonomics** — adopt `pytest.mark.parametrize`, move the repeated
  `_bootstrap_workspace` helpers into shared `conftest.py` fixtures, add golden-file
  snapshots for `sync` output. [idea]
- **Windows quickstart in docs** — `docs/getting-started.md` lists the Windows
  requirements (Developer Mode, `mai.cmd`, `bin\py.cmd`) in its Prerequisites, but
  has no Windows-native section with the flow walked through step by step. [planned]

---

## Test-reliability audit (adversarial, 2026-06-13) — resolved

An adversarial review graded the test batteries partially reliable and produced
ten findings, TR-1 to TR-10, tracked as issues #12 to #21. All ten issues are
closed. Where each one was fixed:

- **TR-1** (#12, ubuntu job had no skip guard): `.github/workflows/ci.yml` fails
  the `test` job when any test is skipped on a privileged runner.
- **TR-2** (#13, `_marks.py` masked failures as skips): `tests/_marks.py` no
  longer catches `Exception` around the import, so an `ImportError` is a loud
  collection error; `tests/test_marks_probe.py` covers it.
- **TR-3** (#14, `test_init` wrote into the real HOME): `tests/test_init.py` has
  an autouse fixture that redirects HOME and XDG, and `init.py` honours
  `MAICELIUM_CONFIG_HOME` for the smug symlink.
- **TR-4** (#15, Windows parity rested on manual QA): the `test` job in `ci.yml`
  runs on `windows-latest` and asserts symlink privilege.
- **TR-5** (#16, `init` unprovable without symlink privilege):
  `tests/test_init_privilege.py` covers the abort path, and the `test-no-symlink`
  job runs the suite with `MAICELIUM_FORCE_NO_SYMLINK=1`.
- **TR-6** (#17, no tests for `mesh/commands/scripts`): `tests/test_command_scripts.py`
  and `tests/test_fuzzy.py`; the scripts honour `MAICELIUM_ROOT`.
- **TR-7** (#18, `guard_bash.py` bypassable): the guard was rewritten and now
  blocks the listed bypasses, and `tests/test_hooks.py` covers them. What it
  cannot catch is documented in `docs/security-model.md`, including the gaps
  still open as issues.
- **TR-8** (#19, no sync idempotency test): `tests/test_sync_idempotency.py`.
- **TR-9** (#20, no `--strict-markers`): `pyproject.toml` sets
  `--strict-markers`, and `tests/test_marker_registration.py` checks it through
  the repo config.
- **TR-10** (#21, nothing verified that the IDE consumes `projects-context.md`):
  the SessionStart hook no longer prints the file (KI-001), and always-on rules
  are delivered as generated `.claude/rules/maicelium/` files (#79).

## Known issues (already tracked)

See `docs/known-issues.md` for KI-001 (SessionStart hook output truncation, resolved
and mitigated), KI-002 (`mai` CLI limitations, by design) and KI-003
(`remove_project` stripping a same-named layer, resolved with an open residual).

---

## Done (for context)

The migration itself — Phases 1–6b — is recorded in `docs/migration-status.md`,
with cross-platform validation in `docs/qa-report-windows-*.md`. Python is now the
sole script surface; bash is fully retired.
