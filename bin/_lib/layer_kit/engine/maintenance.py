#!/usr/bin/env python3
"""Background maintenance of this repo on each machine.

The SessionStart hook starts it at most once every 30 minutes, detached from the
session. It:
1. fast-forwards the working tree when it is `main`, has no changes to tracked files
   and is behind its remote; anything else (local changes, another branch, diverged
   history, no network) is left exactly as it is;
2. syncs the personal skill links, so skills that just arrived are ready for the next
   session;
3. re-runs the live checks once each time Claude Code changes version, and keeps the
   result for the SessionStart hook to report.

Git never waits for a password, and a second copy steps aside while one runs.
"""

import contextlib
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import filelock  # noqa: E402
import global_links  # noqa: E402
import identity  # noqa: E402

DEFAULT_BRANCH = "main"
GIT_TIMEOUT_SECONDS = 60
LIVE_TIMEOUT_SECONDS = 900
LOCK = "maintenance.lock"
PULL = "pull.json"
LIVE = "live_check.json"
DETAIL_LIMIT = 200
# `offline` is also a laptop without a network, so only a failure this old is worth saying:
# by then a refused key or a moved remote is the likelier cause.
STALE_AFTER_SECONDS = 14 * 86400
# Failures further apart than this belong to different runs: a machine used less than weekly
# never alarms, though doctor still shows why its last pull failed.
FAILURE_GAP_SECONDS = 7 * 86400
# Results reached only after a fetch worked; they end a run of failures.
FETCHED = {"current", "ahead", "diverged", "updated", "skipped: merge refused"}
# ssh clients git does not drive with OpenSSH options (ssh.variant in git-config), plus
# `simple`, the variant that takes no options at all.
NOT_OPENSSH = {"plink", "putty", "tortoiseplink", "simple"}


def git_environment(environ, ssh_command=None, ssh_variant=None):
    """The environment for unattended git. BatchMode goes on the ssh command git would use
    anyway, picked in git's own order: GIT_SSH_COMMAND, core.sshCommand (`ssh_command`),
    GIT_SSH, plain ssh; setting GIT_SSH_COMMAND overrides the other two. A command set by
    GIT_SSH, or a client that is not OpenSSH, is left as it is: no prompt, no stdin and the
    timeout still keep git from waiting."""
    environment = dict(environ)
    environment["GIT_TERMINAL_PROMPT"] = "0"
    command = environment.get("GIT_SSH_COMMAND", "").strip() or ssh_command
    if not command and environment.get("GIT_SSH"):
        return environment
    command = command or "ssh"
    variant = environment.get("GIT_SSH_VARIANT") or ssh_variant
    if "BatchMode" not in command and _speaks_openssh(command, variant):
        environment["GIT_SSH_COMMAND"] = command + " -o BatchMode=yes"
    return environment


def _speaks_openssh(command, variant):
    """As git decides it: the ssh variant when set, else the program's name. Any variant other
    than these, `auto` aside, is OpenSSH to git."""
    if variant and variant != "auto":
        return variant not in NOT_OPENSSH
    return _program_name(command) not in NOT_OPENSSH


def _program_name(command):
    text = command.strip()
    program = text[1:].split(text[0], 1)[0] if text[0] in "\"'" else text.split()[0]
    name = program.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-len(".exe")] if name.endswith(".exe") else name


def _ssh_settings(repo_root, environ):
    """core.sshCommand and ssh.variant as git reads them for this repo; None when unset."""
    return [_git_config(repo_root, key, environ) for key in ("core.sshCommand", "ssh.variant")]


def _git_config(repo_root, key, environ):
    completed = subprocess.run(
        ["git", "-C", repo_root, "config", "--get", key], capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=dict(environ), stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS,
    )
    return completed.stdout.strip() or None


@contextlib.contextmanager
def single_run(state_dir):
    os.makedirs(state_dir, exist_ok=True)
    with open(os.path.join(state_dir, LOCK), "a") as handle:
        if not filelock.try_lock(handle):
            yield False
            return
        try:
            yield True
        finally:
            filelock.unlock(handle)


def last_live_check(state_dir):
    return global_links.load_state(state_dir, LIVE)


def pull(repo_root, environ):
    """Fast-forward a clean main; return what happened in a few words."""
    return pull_with_detail(repo_root, environ)[0]


def pull_with_detail(repo_root, environ):
    """As `pull`, with git's own words on why the fetch failed, or None."""
    environment = git_environment(environ, *_ssh_settings(repo_root, environ))

    def git(*args):
        return subprocess.run(
            ["git", "-C", repo_root, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=environment, stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS,
        )

    if git("symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip() != DEFAULT_BRANCH:
        return "skipped: not on main", None
    if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        return "skipped: local changes", None
    failure = _fetch_failure(git)
    if failure:
        return "offline", failure
    return _fast_forward(git), None


def _fetch_failure(git):
    """None when the fetch worked. Else the line that names the cause: the one just before git's
    first `fatal:` (ssh's own verdict, after any banner or notice it printed), or that fatal line
    when git speaks first (https, a local path) or only warned or hinted before it. What follows
    the first fatal line is generic advice. Without a `fatal:` line (git translates it), see
    `_untranslated_cause`."""
    try:
        completed = git("fetch", "--quiet", "origin", DEFAULT_BRANCH)
    except subprocess.TimeoutExpired:
        return "timed out"
    if completed.returncode == 0:
        return None
    lines = [line.strip() for line in completed.stderr.splitlines() if line.strip()]
    if not lines:
        return "git fetch exited with %d" % completed.returncode
    first_fatal = next((index for index, line in enumerate(lines) if line.startswith("fatal:")), None)
    if first_fatal is None:
        return _untranslated_cause(completed.stderr, lines)[:DETAIL_LIMIT]
    cause = lines[max(first_fatal - 1, 0)]
    if _is_notice(cause):
        cause = lines[first_fatal]
    return cause[:DETAIL_LIMIT]


def _untranslated_cause(stderr, lines):
    """Git's generic failure ("Could not read from remote repository", a blank line, then advice)
    is the last thing before the last blank line (a server banner may hold blank lines of its
    own earlier on), so the cause is the line before it, or that message when nothing precedes
    it. With no blank line, the last line is git's own message."""
    raw = stderr.rstrip().splitlines()
    blanks = [index for index, line in enumerate(raw) if not line.strip()]
    if not blanks:
        return lines[-1]
    block = [line.strip() for line in raw[:blanks[-1]] if line.strip()]
    if len(block) >= 2 and not _is_notice(block[-2]):
        return block[-2]
    return block[-1] if block else lines[-1]


def _is_notice(line):
    """A warning or hint (git's, or ssh's own `Warning:`), which never names the cause."""
    return line.lower().startswith(("warning:", "hint:"))


def _fast_forward(git):
    remote = "origin/" + DEFAULT_BRANCH
    if git("rev-parse", "HEAD").stdout == git("rev-parse", remote).stdout:
        return "current"
    if git("merge-base", "--is-ancestor", remote, "HEAD").returncode == 0:
        return "ahead"
    if git("merge-base", "--is-ancestor", "HEAD", remote).returncode != 0:
        return "diverged"
    if git("merge", "--ff-only", "--quiet", remote).returncode != 0:
        return "skipped: merge refused"
    return "updated"


def run(repo_root, skills_dir, state_dir, claude_version, run_live_checks, now=time.time, environ=None):
    environ = os.environ if environ is None else environ
    summary = {"pull": None, "live_check": None}
    with single_run(state_dir) as acquired:
        if not acquired:
            summary["pull"] = "busy"
            return summary
        try:
            summary["pull"], detail = pull_with_detail(repo_root, environ)
        except Exception as error:
            summary["pull"], detail = "error: %s" % error, None
        moment = now()
        failure_run = _failure_run(summary["pull"], global_links.load_state(state_dir, PULL), moment)
        global_links.save_state(state_dir, PULL, dict(
            {"status": summary["pull"], "detail": detail, "at": moment}, **failure_run))
        global_links.sync(repo_root, skills_dir, state_dir, exclude=global_links.load_exclusions(repo_root))
        summary["live_check"] = _live_check(state_dir, claude_version, run_live_checks, now)
    return summary


def _failure_run(status, previous, moment):
    """The current run of failed fetches: `failing_since` when it began and `last_failure` its
    latest failed fetch. A fetch that worked ends it; runs that did not fetch (skipped, an
    error) keep it; a failure more than FAILURE_GAP_SECONDS after the previous one starts a new
    one, since nothing was failing in between (the machine was off, or never reached a fetch)."""
    since, last = previous.get("failing_since"), previous.get("last_failure")
    if status in FETCHED:
        return {"failing_since": None, "last_failure": None}
    if status != "offline":
        return {"failing_since": since, "last_failure": last}
    if since is None or last is None or moment - last > FAILURE_GAP_SECONDS:
        since = moment
    return {"failing_since": since, "last_failure": moment}


def stale_days(pull_state):
    """Whole days between the first and the latest failed fetch of the current run of failures,
    when past STALE_AFTER_SECONDS; else None. Measured between failed fetches, not to now or to
    the latest run: a machine left off, or only skipping, has not been failing."""
    since, last = pull_state.get("failing_since"), pull_state.get("last_failure")
    if pull_state.get("status") != "offline" or since is None or last is None or last - since <= STALE_AFTER_SECONDS:
        return None
    return int((last - since) // 86400)


def _live_check(state_dir, claude_version, run_live_checks, now):
    version = claude_version()
    if not version or last_live_check(state_dir).get("version") == version:
        return None
    passed, details = run_live_checks()
    record = {"version": version, "passed": passed, "details": details[-2000:], "at": now()}
    global_links.save_state(state_dir, LIVE, record)
    return record


def _installed_claude_version():
    try:
        completed = subprocess.run(
            ["claude", "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    words = completed.stdout.split()
    return words[0] if completed.returncode == 0 and words else None


def _run_live_checks():
    try:
        completed = subprocess.run(
            [sys.executable, os.path.join(HERE, "tests", "test_live_platform.py")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=LIVE_TIMEOUT_SECONDS,
            env=dict(os.environ, **{identity.NESTED_ENV: "1"}),
        )
    except subprocess.TimeoutExpired:
        return False, "live checks timed out"
    return completed.returncode == 0, completed.stdout + completed.stderr


def main():
    run(
        REPO,
        identity.skills_dir(os.environ),
        identity.state_dir(HERE, os.environ),
        claude_version=_installed_claude_version,
        run_live_checks=_run_live_checks,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
