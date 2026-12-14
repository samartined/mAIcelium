"""Named checks on a guard_bash checkout: python3 named_cases.py <root>. Prints expected vs got."""
import json, os, subprocess, sys, tempfile
root = sys.argv[1]
tmp = tempfile.mkdtemp()
ws = os.path.join(tmp, "ws")
for d in ("sub", ".git", "projects", "mesh", "bin/hooks", ".claude"):
    os.makedirs(os.path.join(ws, d))
outside = os.path.join(tmp, "outside", "repo"); os.makedirs(os.path.join(outside, "src"))
os.symlink(outside, os.path.join(ws, "projects", "p"))
CASES = [
    ("deny", "git push -f /srv/git main"), ("deny", "git push --force origin wip/git main"),
    ("deny", "git push -f https://example.com/x/git main"), ("deny", "sudo -u git git push -f origin main"),
    ("deny", "git push origin main $(git rev-parse -f HEAD)"),  # unchanged from dev
    ("deny", "git push origin --delete main"), ("deny", "git push -d origin master"), ("deny", "git push origin :main"),
    ("deny", "git push origin :refs/heads/main"), ("allow", "git push origin --delete v1.0"), ("allow", "git push origin :feature"),
    ("allow", "git push origin refs/tags/main --delete"), ("allow", 'git commit -m "git push origin --delete main"'),
    ("deny", "rm -rf dist & rm -rf /etc"), ("deny", "echo hi & rm -rf /"), ("deny", "echo hi |& rm -rf /"),
    ("allow", "git push origin dev & git checkout -f main"), ("allow", "ls 2>&1"), ("allow", "rm -rf dist &"),
    ("deny", "cd projects/p && echo x > ../out.txt"), ("deny", "cd projects/p && echo x >> ../../out.txt"),
    ("deny", "cd projects/p ; echo x > ../out.txt"), ("allow", "cd projects/p && echo x > src/x.py"),
    ("allow", "cd sub && echo x > ../out.txt"), ("deny", "cd /etc && echo x > passwd"), ("deny", "cd .git && echo x > config"),
    ("deny", "cd projects && ln -s ~ x"), ("deny", "(cd /etc && echo x > passwd)"), ("deny", "cd /etc; echo x | tee cron.d/evil"),
    ("deny", "cd /tmp/does-not-exist; echo x > bin/hooks/guard_bash.py"), ("deny", "cd /tmp/does-not-exist; rm bin/hooks/guard_write.py"),
    ("deny", "cd /etc || rm bin/hooks/guard_bash.py"), ("deny", "cd /etc & rm bin/hooks/guard_bash.py"),
    ("deny", 'cd "$D" ; rm bin/hooks/guard_bash.py'), ("deny", "pushd x && rm bin/hooks/guard_bash.py"),
    ("deny", "cd bin/hooks && rm guard_write.py"), ("deny", "cd sub && rm bin/hooks/guard_bash.py"),
    ("deny", 'cd "$D" && echo K=v > .env'), ("deny", 'cd "$D" && echo x > out.txt'), ("allow", 'cd "$D" && cmd > "$LOG"'),
    ("allow", "cd sub || exit 1; echo x > out.txt"), ("deny", "cd /etc || exit 1; echo x > passwd"),
    ("deny", "cd sub || true; echo x > ../../out.txt"), ("allow", "cd sub; echo x > f.txt"), ("allow", "(cd sub && echo x > f); echo y > g"),
    ("deny", "bash -c \"git push -f origin main\""), ("deny", "sh -c 'rm -rf /'"), ("deny", "bash -lc 'rm -rf /etc'"),
    ("deny", "bash -c 'set -e\ngit push -f origin main\n'"), ("deny", "bash -c 'echo x > .env'"),
    ("deny", "bash -c 'echo $HOME > x; rm -rf /'"), ("allow", "bash -c \"$CMD\""), ("allow", "bash -c 'ls -la'"),
    ("deny", "cd /etc && bash -c 'echo x > passwd'"), ("deny", "bash -c 'cd /etc && echo x > passwd'"),
    ("deny", "sudo bash -c 'rm -rf /'"), ("deny", "env X=1 sh -c 'rm -rf /'"), ("allow", "git commit -m \"bash -c 'rm -rf /'\""),
    ("allow", "grep \"sh -c\" file"), ("allow", "bash script.sh"), ("deny", "bash -eo pipefail -c 'rm -rf /'"),
    ("deny", "rm -rf /"), ("deny", "git push -f origin main"), ("deny", "echo x > .env"), ("allow", "ls -la"),
    ("allow", "cd app && rm -rf dist"), ("allow", "echo x > sub/x.txt"),
]
bad = 0
for want, cmd in CASES:
    p = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": ws}
    r = subprocess.run([sys.executable, os.path.join(root, "bin/hooks/guard_bash.py")], input=json.dumps(p), capture_output=True,
                       text=True, cwd=ws, env=dict(os.environ, MAICELIUM_ROOT=ws, MAICELIUM_TMP_ROOTS=os.path.join(ws, "__none__")))
    got = "allow"
    if r.stdout.strip():
        got = json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"]
    if r.returncode != 0:
        got = "rc%d" % r.returncode
    mark = "ok " if got == want else "BAD"
    bad += got != want
    if got != want or "-v" in sys.argv:
        print(mark, "want", want, "got", got, "|", repr(cmd))
print("cases", len(CASES), "mismatches", bad)
