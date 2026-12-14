# Reviewing a guard change and releasing it

How to review a pull request that changes `bin/hooks/guard_bash.py` or
`bin/hooks/guard_write.py`, and how to ship it. It adds to `CONTRIBUTING.md`
(branch flow, tests, public text), it does not replace it. The tools named here
live in `tests/tools/guard-review/`; none of them is collected by pytest.

These steps were used for the 0.5.10 and 0.5.11 releases (PRs #129 to #134).

## The rule

**No command may get a weaker verdict than in the previous release unless the
real shell justifies it.** A guard change usually blocks more; every place where it
blocks less (deny to ask or allow, ask to allow) must be explained by what bash
would actually do, and listed in the PR body. The tests only hold commands their
authors thought of, so the review also runs the guard on commands nobody wrote
for the change.

## Set up

Two checkouts side by side: the base (`origin/dev`, or the last release) and the PR
head.

```bash
git worktree add ../base origin/dev
git worktree add ../head <pr-head-sha>
```

The tools take the two roots as arguments and run each guard in its own process
through its real entry point, so internal signatures may differ between them.

## Checks

| Check | Command | Pass |
|---|---|---|
| Full suite | `python -m pytest -q -m "not install"`, then again with `MAICELIUM_FORCE_NO_SYMLINK=1` | green |
| Test-derived corpus | `diff_verdicts.py <base> <head>` | every `DIFF` line is a change the PR body lists |
| Write guard untouched | `diff_write.py <base> <head>` | 0 differences (for a `guard_bash` change) |
| Template corpus | `template_diff.py <base> <head>` | every weaker verdict is justified by the shell |
| Random commands | `fuzz_diff.py <base> <head> 8000` | every flip is intended or a defect to fix |
| Real commands | `transcript_diff.py <base> <head> <transcript.jsonl>...` | same as above |
| Named cases | `named_cases.py <head>` | 0 mismatches |
| Wrappers | `probe_wrappers.py <base> <head>` | read the verdicts side by side |
| Speed | `stress_guard.py <head>` | no exception; inputs of 15 to 600 KB well under 1 s (the hook times out at 10 s) |
| Public text | `bin/py.sh bin/check_public_text.py --words-from <list> --commits origin/dev..HEAD`, and on the PR body file | nothing found |
| CI | `waitci.sh <sha>` in the background | every check run success; list them by name before merging |

`transcript_diff.py` reads the Bash commands of Claude Code transcripts
(`~/.claude/projects/*/*.jsonl`). Its output quotes those commands: keep it out of
the PR.

### Shapes to try by hand

Each of these broke a candidate during review: a remote named like git
(`git push -f /srv/git main`), `sudo -u git git push -f origin main`, a symlinked
mount (`cd projects/p && echo x > ../out.txt`), a `cd` that fails before `;`,
`cd X || rm <guard file>`, `cd X & rm <guard file>`, `cd X || return 1; ...`,
`cd X || exit 1 & ...`, `env cd`, `/usr/bin/cd`, `timeout 60 bash -c '<newline>...'`,
`bash -c '$(true) ... $(true)'`, `cd X || exit` inside an `if` or a function body
that does not run, and a commit message whose lines look like commands.

### Live deny check

When the change touches `guard_bash.main`, the matcher or how a command is split
into segments, check once that Claude Code really blocks through the new hook. Run
it from a **standalone clone** of the PR head, never from a git worktree: a nested
session in a worktree loads the guard of the main checkout. Pick a command on which
the base and the head disagree, so the result proves which guard ran.

```bash
git clone --branch <pr-branch> <repo-url> ../live && cd ../live && mkdir -p probe-live
timeout 170 claude -p "Run exactly this one Bash command and report its literal result, nothing else: <command>" \
  --model haiku --allowedTools Bash --output-format json
```

Pass: the result reports the hook's deny, and `probe-live` is empty. Remove the
clone afterwards.

## Release

1. Merge the PR into `dev` once CI is green and the review is done.
2. **Bump PR.** Branch `chore/bump-version-X.Y.Z` from `dev`. Change `__version__`
   in `maicelium_cli.py` and the example output line in `docs/getting-started.md`
   (grep for the old version). Check `python3 maicelium_cli.py --version`. Commit
   `chore(release): bump version to X.Y.Z`, open it against `dev`, merge after CI.
3. **Release PR** `dev` to `main`, titled `chore(release): vX.Y.Z — <summary>`. Body:
   the shipped PRs, `Closes #n` for each issue fully fixed (`Refs #n` for a partial
   one), how, verification. The release head carries more check runs than a PR
   into `dev` (22 against 12 to 14 for 0.5.10 and 0.5.11): wait for all of them.
4. While the release PR is open, `dev` is frozen: whatever merges into it before
   the release merges is shipped with it.
5. Merge with a merge commit, then fast-forward `dev` to `main` (`CONTRIBUTING.md`,
   step 5) and check that `main`'s own CI run is green.

The repository has no tags or GitHub releases: a release is the merged release PR
plus `dev` aligned with `main`.
