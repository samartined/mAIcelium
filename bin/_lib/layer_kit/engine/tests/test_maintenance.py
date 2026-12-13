#!/usr/bin/env python3
"""Background maintenance tests. Run: python3 claude/tests/test_maintenance.py

Why this file exists: maintenance runs unattended, in the background, on every machine.
It may move the repo's working tree forward, so it must only ever fast-forward a clean
`main` and leave anything else exactly as it was; it must never wait for a password;
two copies must never run at once; and after an update the links must be ready before
the next session. When Claude Code changes version it re-runs the live checks, once.
"""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import maintenance  # noqa: E402


def _make_writable_and_retry(function, path, _):
    """Git writes its objects read-only, and Windows refuses to delete read-only files."""
    os.chmod(path, stat.S_IWRITE)
    function(path)


def git(cwd, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    ).stdout.strip()


def add_skill(work, name):
    folder = os.path.join(work, "skills", "_common", name)
    os.makedirs(folder)
    with open(os.path.join(folder, "SKILL.md"), "w") as handle:
        handle.write("---\nname: %s\ndescription: d\n---\nbody\n" % name)
    git(work, "add", "-A")
    git(work, "commit", "-qm", "add " + name)


class MaintenanceCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        self.root = os.path.realpath(directory)
        self.remote = os.path.join(self.root, "remote.git")
        self.upstream = os.path.join(self.root, "upstream")
        self.clone = os.path.join(self.root, "clone")
        self.skills_dir = os.path.join(self.root, "home", ".claude", "skills")
        self.state = os.path.join(self.root, "state")
        git(self.root, "init", "-q", "--bare", "-b", "main", self.remote)
        git(self.root, "clone", "-q", self.remote, self.upstream)
        git(self.upstream, "checkout", "-qb", "main")
        add_skill(self.upstream, "alpha")
        git(self.upstream, "push", "-q", "origin", "main")
        git(self.root, "clone", "-q", self.remote, self.clone)
        self.live_runs = []
        self.version = ["2.1.329"]

    def run_maintenance(self):
        return maintenance.run(
            self.clone, self.skills_dir, self.state,
            claude_version=lambda: self.version[0],
            run_live_checks=lambda: self.live_runs.append(self.version[0]) or (True, "ok"),
        )

    def remote_moves_ahead(self):
        add_skill(self.upstream, "beta")
        git(self.upstream, "push", "-q", "origin", "main")

    def head(self, repo):
        return git(repo, "rev-parse", "HEAD")


class FastForward(MaintenanceCase):
    def test_a_clean_main_behind_its_remote_moves_forward(self):
        self.remote_moves_ahead()
        self.assertEqual(self.run_maintenance()["pull"], "updated")
        self.assertEqual(self.head(self.clone), self.head(self.upstream))

    def test_links_are_ready_for_the_next_session(self):
        self.remote_moves_ahead()
        self.run_maintenance()
        self.assertTrue(os.path.islink(os.path.join(self.skills_dir, "beta")))

    def test_an_up_to_date_clone_is_current(self):
        self.assertEqual(self.run_maintenance()["pull"], "current")


class LeavesItAlone(MaintenanceCase):
    def test_local_changes(self):
        self.remote_moves_ahead()
        before = self.head(self.clone)
        with open(os.path.join(self.clone, "skills", "_common", "alpha", "SKILL.md"), "a") as handle:
            handle.write("work in progress\n")
        self.assertEqual(self.run_maintenance()["pull"], "skipped: local changes")
        self.assertEqual(self.head(self.clone), before)

    def test_untracked_files_such_as_caches_do_not_block_it(self):
        self.remote_moves_ahead()
        os.makedirs(os.path.join(self.clone, "claude", "__pycache__"))
        with open(os.path.join(self.clone, "claude", "__pycache__", "x.pyc"), "w") as handle:
            handle.write("cache")
        self.assertEqual(self.run_maintenance()["pull"], "updated")

    def test_another_branch(self):
        self.remote_moves_ahead()
        git(self.clone, "checkout", "-qb", "experiment")
        before = self.head(self.clone)
        self.assertEqual(self.run_maintenance()["pull"], "skipped: not on main")
        self.assertEqual(self.head(self.clone), before)

    def test_diverged_history(self):
        self.remote_moves_ahead()
        add_skill(self.clone, "local-only")
        before = self.head(self.clone)
        self.assertEqual(self.run_maintenance()["pull"], "diverged")
        self.assertEqual(self.head(self.clone), before)

    def test_unreachable_remote(self):
        shutil.rmtree(self.remote, onerror=_make_writable_and_retry)
        self.assertEqual(self.run_maintenance()["pull"], "offline")

    def test_a_failed_fetch_keeps_why_it_failed(self):
        """A refused key and a missing network both read `offline`: git's own words tell them apart."""
        shutil.rmtree(self.remote, onerror=_make_writable_and_retry)
        self.run_maintenance()
        self.assertTrue(maintenance.global_links.load_state(self.state, maintenance.PULL).get("detail"))

    def test_the_detail_names_the_cause_not_a_warning_before_it(self):
        stderr = ("Warning: Permanently added 'example.invalid' to the list of known hosts.\n"
                  "git@example.invalid: Permission denied (publickey).\n"
                  "fatal: Could not read from remote repository.\n")
        failed = subprocess.CompletedProcess([], 128, "", stderr)
        self.assertEqual(maintenance._fetch_failure(lambda *args: failed),
                         "git@example.invalid: Permission denied (publickey).")

    def test_the_detail_is_the_line_that_leads_into_git_s_fatal_message(self):
        """ssh prints banners and notices before the cause and git generic advice after it."""
        samples = {
            "refused key behind notices": (
                "** WARNING: connection is not using a post-quantum key exchange algorithm.\n"
                "** This session may be vulnerable to \"store now, decrypt later\" attacks.\n"
                "git@example.invalid: Permission denied (publickey).\n"
                "fatal: Could not read from remote repository.\n\n"
                "Please make sure you have the correct access rights\nand the repository exists.\n",
                "git@example.invalid: Permission denied (publickey)."),
            "changed host key": (
                "@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@\n"
                "@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @\n"
                "@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@\n"
                "IT IS POSSIBLE THAT SOMEONE IS DOING SOMETHING NASTY!\n"
                "Host key verification failed.\n"
                "fatal: Could not read from remote repository.\n",
                "Host key verification failed."),
            "unresolved ssh host": (
                "ssh: Could not resolve hostname example.invalid: Name or service not known\n"
                "fatal: Could not read from remote repository.\n",
                "ssh: Could not resolve hostname example.invalid: Name or service not known"),
            "https failure": (
                "fatal: unable to access 'https://example.invalid/x.git/': Could not resolve host: example.invalid\n",
                "fatal: unable to access 'https://example.invalid/x.git/': Could not resolve host: example.invalid"),
            "git warning before its fatal line": (
                "warning: redirecting to https://example.invalid/x.git/\n"
                "fatal: unable to access 'https://example.invalid/x.git/': Could not resolve host: example.invalid\n",
                "fatal: unable to access 'https://example.invalid/x.git/': Could not resolve host: example.invalid"),
            "missing local remote": (
                "fatal: '/srv/missing.git' does not appear to be a git repository\n"
                "fatal: Could not read from remote repository.\n",
                "fatal: '/srv/missing.git' does not appear to be a git repository"),
        }
        for case, (stderr, cause) in samples.items():
            failed = subprocess.CompletedProcess([], 128, "", stderr)
            self.assertEqual(maintenance._fetch_failure(lambda *args: failed), cause, case)

    def test_the_detail_survives_a_translated_fatal_prefix(self):
        """Git translates `fatal:`; its generic message then still ends the block before a blank line."""
        samples = {
            "unresolved ssh host": (
                "ssh: Could not resolve hostname example.invalid: Name or service not known\n"
                "fataal: kon niet lezen van remote repository.\n\n"
                "Controleer of je de juiste toegangsrechten hebt\nen of de repository bestaat.\n",
                "ssh: Could not resolve hostname example.invalid: Name or service not known"),
            "missing local remote": (
                "fataal: '/srv/missing.git' lijkt geen git repository te zijn\n"
                "fataal: kon niet lezen van remote repository.\n\n"
                "Controleer of je de juiste toegangsrechten hebt\nen of de repository bestaat.\n",
                "fataal: '/srv/missing.git' lijkt geen git repository te zijn"),
            "https failure": (
                "fataal: geen toegang tot 'https://example.invalid/x.git/': host onbekend\n",
                "fataal: geen toegang tot 'https://example.invalid/x.git/': host onbekend"),
            "server banner with a blank line": (
                "Welcome to example.invalid\n\nAuthorised use only.\n"
                "git@example.invalid: Permission denied (publickey).\n"
                "fataal: kon niet lezen van remote repository.\n\n"
                "Controleer of je de juiste toegangsrechten hebt\nen of de repository bestaat.\n",
                "git@example.invalid: Permission denied (publickey)."),
            "generic message alone": (
                "fataal: kon niet lezen van remote repository.\n\n"
                "Controleer of je de juiste toegangsrechten hebt\nen of de repository bestaat.\n",
                "fataal: kon niet lezen van remote repository."),
        }
        for case, (stderr, cause) in samples.items():
            failed = subprocess.CompletedProcess([], 128, "", stderr)
            self.assertEqual(maintenance._fetch_failure(lambda *args: failed), cause, case)

    def test_the_detail_with_git_s_real_translated_messages(self):
        """Review of #102, on Linux: the German message is git 2.43's real output, with the
        `Schwerwiegend: ` prefix current git source translates `fatal: ` to; the French prefix
        has a no-break space before its colon. ssh's own `Warning:` is not translated."""
        german_generic = ("Schwerwiegend: Konnte nicht vom Remote-Repository lesen.\n\n"
                          "Bitte stellen Sie sicher, dass die korrekten Zugriffsrechte bestehen\n"
                          "und das Repository existiert.\n")
        samples = {
            "ssh warning before the translated message": (
                "Warning: Permanently added 'example.invalid' (ED25519) to the list of known hosts.\n" + german_generic,
                "Schwerwiegend: Konnte nicht vom Remote-Repository lesen."),
            "unresolved ssh host, German": (
                "ssh: Could not resolve hostname example.invalid: Name or service not known\n" + german_generic,
                "ssh: Could not resolve hostname example.invalid: Name or service not known"),
            "unresolved ssh host, French": (
                "ssh: Could not resolve hostname example.invalid: Name or service not known\n"
                "fatal : impossible de lire le dépôt distant.\n\n"
                "Veuillez vérifier que vous avez les droits d'accès\net que le dépôt existe.\n",
                "ssh: Could not resolve hostname example.invalid: Name or service not known"),
        }
        for case, (stderr, cause) in samples.items():
            failed = subprocess.CompletedProcess([], 128, "", stderr)
            self.assertEqual(maintenance._fetch_failure(lambda *args: failed), cause, case)

    def run_at(self, moment):
        return maintenance.run(
            self.clone, self.skills_dir, self.state, claude_version=lambda: None,
            run_live_checks=lambda: (True, "ok"), now=lambda: moment,
        )

    def pull_state(self):
        return maintenance.global_links.load_state(self.state, maintenance.PULL)

    def test_failing_pulls_remember_when_they_started_failing(self):
        address = git(self.clone, "remote", "get-url", "origin")
        git(self.clone, "remote", "set-url", "origin", os.path.join(self.root, "missing.git"))
        self.run_at(1000.0)
        self.run_at(2000.0)
        self.assertEqual(self.pull_state()["failing_since"], 1000.0)
        with open(os.path.join(self.clone, "skills", "_common", "alpha", "SKILL.md"), "a") as handle:
            handle.write("local edit\n")
        self.assertEqual(self.run_at(3000.0)["pull"], "skipped: local changes")
        self.assertEqual(self.pull_state()["failing_since"], 1000.0)
        git(self.clone, "checkout", "--", ".")
        git(self.clone, "remote", "set-url", "origin", address)
        self.assertEqual(self.run_at(4000.0)["pull"], "current")
        self.assertIsNone(self.pull_state().get("failing_since"))

    DAY = 86400.0
    START = 1_000_000.0  # a clock reading; 0.0 would read as "never"

    def remote_gone(self):
        git(self.clone, "remote", "set-url", "origin", os.path.join(self.root, "missing.git"))

    def local_change(self, present):
        path = os.path.join(self.clone, "skills", "_common", "alpha", "SKILL.md")
        if present:
            with open(path, "a") as handle:
                handle.write("local edit\n")
        else:
            git(self.clone, "checkout", "--", ".")

    def test_two_failures_with_weeks_off_between_them_are_not_stale(self):
        """Review of #102: the machine was off between them, so nothing was failing."""
        self.remote_gone()
        self.run_at(self.START)
        self.run_at(self.START + 20 * self.DAY)
        self.assertIsNone(maintenance.stale_days(self.pull_state()))

    def test_two_failures_with_only_skipped_runs_between_them_are_not_stale(self):
        self.remote_gone()
        self.run_at(self.START)
        self.local_change(True)
        for day in (5, 10, 15):
            self.assertEqual(self.run_at(self.START + day * self.DAY)["pull"], "skipped: local changes")
        self.local_change(False)
        self.run_at(self.START + 20 * self.DAY)
        self.assertIsNone(maintenance.stale_days(self.pull_state()))

    def test_failures_every_few_days_for_two_weeks_are_stale(self):
        self.remote_gone()
        for day in (0, 5, 10, 15):
            self.run_at(self.START + day * self.DAY)
        self.assertEqual(maintenance.stale_days(self.pull_state()), 15)

    def test_a_pull_that_works_again_drops_the_old_failure_detail(self):
        address = git(self.clone, "remote", "get-url", "origin")
        git(self.clone, "remote", "set-url", "origin", os.path.join(self.root, "missing.git"))
        self.run_maintenance()
        self.assertTrue(maintenance.global_links.load_state(self.state, maintenance.PULL).get("detail"))
        git(self.clone, "remote", "set-url", "origin", address)
        self.assertEqual(self.run_maintenance()["pull"], "current")
        self.assertIsNone(maintenance.global_links.load_state(self.state, maintenance.PULL).get("detail"))


class Unattended(MaintenanceCase):
    def test_git_never_waits_for_a_password(self):
        environment = maintenance.git_environment({})
        self.assertEqual(environment["GIT_TERMINAL_PROMPT"], "0")
        self.assertIn("BatchMode=yes", environment["GIT_SSH_COMMAND"])

    # GIT_SSH_COMMAND overrides core.sshCommand and GIT_SSH, so forcing one would replace
    # the ssh command a machine reaches its remote with (an agent, a key, another client):
    # git's order is GIT_SSH_COMMAND, core.sshCommand, GIT_SSH, then plain ssh.

    def test_batch_mode_goes_on_the_ssh_command_configured_for_the_repo(self):
        calls = os.path.join(self.root, "calls.log")
        recorder = os.path.join(self.root, "recorder.py")
        with open(recorder, "w") as handle:
            handle.write("import sys\nopen(%r, 'a').write(' '.join(sys.argv[1:]) + '\\n')\nsys.exit(1)\n" % calls)
        command = '"%s" "%s"' % (sys.executable.replace("\\", "/"), recorder.replace("\\", "/"))
        git(self.clone, "config", "core.sshCommand", command)
        git(self.clone, "remote", "set-url", "origin", "ssh://git@example.invalid/layer.git")
        empty = os.path.join(self.root, "empty.gitconfig")
        open(empty, "w").close()
        environ = {key: value for key, value in os.environ.items()
                   if key not in ("GIT_SSH_COMMAND", "GIT_SSH", "GIT_SSH_VARIANT")}
        self.assertEqual(maintenance.pull(self.clone, dict(environ, GIT_CONFIG_GLOBAL=empty)), "offline")
        self.assertTrue(os.path.exists(calls), "git did not use the ssh command configured for the repo")
        with open(calls) as handle:
            self.assertIn("BatchMode=yes", handle.read())

    def test_a_blank_git_ssh_command_counts_as_unset(self):
        environment = maintenance.git_environment({"GIT_SSH_COMMAND": "  "}, ssh_command="ssh")
        self.assertEqual(environment["GIT_SSH_COMMAND"], "ssh -o BatchMode=yes")

    def test_the_configured_command_keeps_its_own_words(self):
        environment = maintenance.git_environment({}, ssh_command="C:/Windows/System32/OpenSSH/ssh.exe")
        self.assertEqual(environment["GIT_SSH_COMMAND"], "C:/Windows/System32/OpenSSH/ssh.exe -o BatchMode=yes")

    def test_git_ssh_command_wins_over_the_configured_command(self):
        environment = maintenance.git_environment({"GIT_SSH_COMMAND": "ssh -i key"}, ssh_command="other-ssh")
        self.assertEqual(environment["GIT_SSH_COMMAND"], "ssh -i key -o BatchMode=yes")

    def test_the_configured_command_wins_over_git_ssh(self):
        environment = maintenance.git_environment({"GIT_SSH": "/opt/wrapper"}, ssh_command="ssh")
        self.assertEqual(environment["GIT_SSH_COMMAND"], "ssh -o BatchMode=yes")

    def test_git_ssh_alone_is_left_as_it_is(self):
        environment = maintenance.git_environment({"GIT_SSH": "/opt/wrapper"})
        self.assertNotIn("GIT_SSH_COMMAND", environment)
        self.assertEqual(environment["GIT_TERMINAL_PROMPT"], "0")

    def test_a_client_that_is_not_openssh_is_left_as_it_is(self):
        for ssh_command, ssh_variant, environ in (
            ('"C:/Program Files/PuTTY/plink.exe" -batch', None, {}),
            ("TortoisePlink", None, {}),
            ("my-wrapper", "simple", {}),
            ("my-wrapper", None, {"GIT_SSH_VARIANT": "plink"}),
        ):
            environment = maintenance.git_environment(environ, ssh_command=ssh_command, ssh_variant=ssh_variant)
            self.assertNotIn("GIT_SSH_COMMAND", environment, ssh_command)

    def test_a_second_copy_steps_aside_while_one_runs(self):
        with maintenance.single_run(self.state) as first:
            with maintenance.single_run(self.state) as second:
                self.assertEqual((first, second), (True, False))


class LiveChecks(MaintenanceCase):
    def test_rerun_once_when_claude_code_changes_version(self):
        self.run_maintenance()
        self.run_maintenance()
        self.version[0] = "2.1.330"
        self.run_maintenance()
        self.assertEqual(self.live_runs, ["2.1.329", "2.1.330"])

    def test_the_result_is_kept_for_the_session_start_hook(self):
        self.run_maintenance()
        self.assertEqual(maintenance.last_live_check(self.state)["version"], "2.1.329")


if __name__ == "__main__":
    unittest.main(verbosity=2)
