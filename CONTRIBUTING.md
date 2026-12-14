# Contributing to mAIcelium

This applies to people and to agents.

## Branch flow: feature → `dev` → `main`

```
<type>/<slug>  ──PR──▶  dev  ──release PR──▶  main
```

1. **Branch from `dev`.** Name the branch `<type>/<slug>`, with `type` one of
   `feat`, `fix`, `chore`, `docs`, `refactor`, `perf`, `test`, `build`, `ci` or
   `revert`. For example: `fix/guard-write-linked-projects`.
2. **Open the PR against `dev`.** CI must be green on every job, with no skipped
   tests, and the change needs a review before it is merged.
3. **Large changes can be stacked.** Create an integration branch from `dev`,
   open each step as a PR against that branch, then open one PR from the
   integration branch to `dev`.
4. **Release `dev` to `main`.** Open a release PR from `dev` to `main`, usually
   titled `chore(release): vX.Y.Z — …`. It is the **only** kind of PR that
   targets `main`; the `Branch flow` CI check fails any other.
5. **Keep `dev` in step after a release.** Merging the release PR creates a
   merge commit on `main`, so fast-forward `dev` to `main` afterwards:

   ```bash
   git fetch origin && git push origin origin/main:dev
   ```

### Closing issues

GitHub applies `Closes #n` only when a PR merges into the default branch,
`main`:
- PRs into `dev` or into an integration branch reference issues with `Refs #n`;
- the release PR `dev` → `main` carries the `Closes #n` lines for everything it
  ships.

### Hotfixes

There is no shortcut to `main`. An urgent fix goes through `dev` like any other
change, followed by an immediate release PR.

## Commits and PR titles

- **Commits and PR titles:** `type(scope): description`, in lowercase. The
  `PR title` check lints PR titles.
- **Language:** code, commits, PRs and docs are in English (see
  `mesh/rules/documentation-language.mdc`).
- **Public repo:** never write personal paths (`/Users/<name>`) or client names
  in commits, PRs, issues or docs. Use neutral names (`acme`, `globex`), `~` or
  `/home/user` for paths, and commit with your GitHub noreply email
  (`git config user.email <id>+<login>@users.noreply.github.com`). No AI
  attribution trailers in commits or PRs.
- **Public text check:** the `Public text` workflow runs
  `bin/check_public_text.py` on every pull request and on pushes to `main` and
  `dev`. Names no pattern can know (clients, employers) come from the
  `PRIVATE_WORDS` repository secret.
  Before pushing, run it locally with your own list:
  `bin/py.sh bin/check_public_text.py --words-from <your-layer>/claude/global.json --commits origin/dev..HEAD`.

## Tests

Changes to mAIcelium's own code (`bin/`, `maicelium_cli.py`,
`mesh/commands/scripts/`) are test-first. Docs, rules and skills are exempt. A
bug fix lands together with the test that reproduces it, and a feature PR lists
its acceptance criteria, each covered by a test.

1. **Scope before code.** List the behaviors the change must have, one line
   each. A bug fix has one item: its reproduction. A feature lists the
   acceptance criteria from its issue or brief; ask when they are missing.
2. **Red.** Turn one item into a test in `tests/`. Run it and confirm it fails
   for the expected reason: an assertion about the behavior, not an import
   error or a typo. A test that already passes, or fails for another reason,
   proves nothing; fix the test first.
3. **Green.** Make the smallest change that passes it. Never edit, weaken or
   skip a test to get there.
4. **Refactor** with the suite green, then take the next item.
5. **Done** means the full suite is green and the report (the PR's
   Verification section) shows both the red run and the green run.

Code written before its test is deleted, not set aside: write the test, watch
it fail, then write the code again from the test.

**Stop instead of looping.** If the same failure survives two fix attempts,
stop editing. Reproduce it again, find the root cause, and report what you
know before a third attempt.

```bash
python -m pytest -q -m "not install"
```

The `CI` workflow runs on every pull request and on pushes to `main` and `dev`,
with three jobs:
- `test`: the suite (`-m "not install"`) on ubuntu and windows with Python 3.11
  and 3.12. It fails on any skipped test, and on Windows it first asserts that
  symlinks can be created;
- `test-no-symlink`: the same suite on ubuntu with `MAICELIUM_FORCE_NO_SYMLINK=1`.
  It fails if no test was skipped, which proves the simulation works;
- `mai-install`: on ubuntu and windows, `pip install -e .`, the tests marked
  `install`, `mai --version` and `mai --help` from the real launcher, and a check
  that the install left the tree clean.

Two more workflows check every pull request: `PR title` (the title format above)
and `Branch flow` (a PR into `main` must come from `dev`).

Tests that need symlinks use `@requires_symlink`; never skip a test by platform.

A change to the guards (`bin/hooks/guard_bash.py`, `bin/hooks/guard_write.py`) also
gets the review in `docs/guard-review.md`, which compares the new verdicts with
the previous release.

## Adding a `bin/` command script

Register a new command script in the `VERBS` dict in `maicelium_cli.py` so it is
reachable via `mai <verb>`. Each entry needs:

- a canonical verb name (kebab-case, e.g. `my-command`);
- `rel_path` pointing at the script relative to the repo root (e.g. `bin/my_command.py`);
- an `aliases` list (may be empty);
- a one-line `summary` describing what the command does.

Then update the verb table in `docs/reference.md`, so the CLI is not shipped
undocumented. `mai --help` is generated from the registry.
