"""Differential fuzz of guard_bash: the same seeded random commands through two checkouts.

Usage: python3 fuzz_diff.py <dev_worktree> <pr_worktree> [count]
Why: the test-derived corpus of diff_verdicts.py only holds what the tests' authors
thought of. This lists every verdict flip on commands nobody wrote down; each flip is
either an intended change (in the PR body) or a defect.
Each checkout is run in its own process through guard_bash.main(), the real entry point,
so a changed internal signature does not matter.
"""
import json, os, random, subprocess, sys, tempfile

RUNNER = r'''
import io, json, os, sys
root, ws = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(root, "bin", "hooks"))
os.environ["MAICELIUM_ROOT"] = ws
os.environ["MAICELIUM_TMP_ROOTS"] = os.path.join(ws, "__no_tmp_root__")
import guard_bash as g
cmds = json.load(open(sys.argv[3]))
out = []
real_stdin, real_stdout = sys.stdin, sys.stdout
for tool, cmd in cmds:
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": cmd}, "cwd": ws}
    sys.stdin, sys.stdout = io.StringIO(json.dumps(payload)), io.StringIO()
    try:
        g.main()
    except SystemExit:
        pass
    text = sys.stdout.getvalue().strip()
    sys.stdin, sys.stdout = real_stdin, real_stdout
    if not text:
        out.append(["allow", ""])
    else:
        d = json.loads(text.splitlines()[-1])["hookSpecificOutput"]
        out.append([d["permissionDecision"], d["permissionDecisionReason"][:60]])
json.dump(out, open(sys.argv[4], "w"))
'''

WORDS = ["rm", "-rf", "-r", "/", "/etc", "/etc/x", "dist", "./build", "node_modules", "~", "~/x", "$HOME/x", ".", "..", "*",
         "&", "&&", "||", "|&", "|", ";", "\n", "(", ")", "$(", "`", "{", "}",
         "cd", "cd -", "cd ..", "cd projects/p", "cd projects/p/src", "cd projects/p/..", "../out.txt", "../../out.txt", "src/x.py", "cd /tmp", "cd /etc", "cd sub", "cd .git", "cd projects", "cd \"$D\"", "pushd x", "popd",
         "|| exit", "|| exit 1", "|| return", "|| true",
         "bash", "sh", "/bin/bash", "zsh", "-c", "-lc", "-ec", "-o", "pipefail", "eval",
         "'rm -rf /'", "'echo x > .env'", "\"git push -f origin main\"", "'cd /etc && echo x > passwd'", "\"$CMD\"",
         "git", "-C", "repo", "push", "-f", "-uf", "--force", "--force-with-lease", "-d", "--delete", "--prune", "origin",
         "/srv/git", "wip/git", "sudo -u git git", "https://example.com/x/git", "main", "master", "dev", ":main", "+:main", "+main",
         "refs/heads/main", ":refs/heads/master", "refs/tags/main", "HEAD:main", "v1.0",
         ">", ">>", "2>&1", "&>", ">&", "2>", "<", "<<<", "tee", "tee -a",
         ".env", ".env.example", "x.txt", "sub/x.txt", "../x.txt", "/tmp/x.txt", "\"$F\"", "$TMP/x", ".git/config", "passwd",
         "bin/hooks/guard_bash.py", ".claude/settings.json", "WORKSPACE.md",
         "ln", "-s", "ln -s ~ x", "projects/x", "mesh/x", "cp", "mv", "chmod", "777", "sed -i", "truncate",
         "echo", "echo x", "printf x", "cat", "ls", "make", "sudo", "sudo -i", "env", "A=1", "time", "nice", "timeout 5",
         "psql -c", "\"DROP TABLE t\"", "dd", "if=/dev/zero", "mkfs.ext4"]

def main():
    old, new = sys.argv[1], sys.argv[2]
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 6000
    random.seed(11)
    cmds = []
    for i in range(count):
        cmd = " ".join(random.choice(WORDS) for _ in range(random.randint(2, 9)))
        cmds.append(["PowerShell" if i % 10 == 9 else "Bash", cmd])
    tmp = tempfile.mkdtemp()
    ws = os.path.join(tmp, "ws")
    for d in ("sub", ".git", "projects", "mesh", "bin/hooks", ".claude"):
        os.makedirs(os.path.join(ws, d))
    # A mounted project: projects/p is a link to a repo outside the workspace, so
    # `cd projects/p && ... > ../out.txt` writes beside the real repo, outside every root.
    outside = os.path.join(tmp, "outside", "repo")
    os.makedirs(os.path.join(outside, "src"))
    os.symlink(outside, os.path.join(ws, "projects", "p"))
    cfile = os.path.join(tmp, "cmds.json"); json.dump(cmds, open(cfile, "w"))
    rfile = os.path.join(tmp, "runner.py"); open(rfile, "w").write(RUNNER)
    results = []
    for label, root in (("old", old), ("new", new)):
        ofile = os.path.join(tmp, label + ".json")
        subprocess.run([sys.executable, rfile, root, ws, cfile, ofile], check=True, cwd=ws)
        results.append(json.load(open(ofile)))
    flips = {}
    for (tool, cmd), a, b in zip(cmds, *results):
        if a[0] != b[0]:
            flips.setdefault((a[0], b[0]), []).append((tool, cmd, a[1], b[1]))
    print("commands", len(cmds), "flips", sum(len(v) for v in flips.values()))
    tally = {}
    for r in results[0]:
        tally[r[0]] = tally.get(r[0], 0) + 1
    crashed = sum(1 for r in results[0] + results[1] if "crashed" in r[1])
    print("old verdicts", tally, "crash denials (both sides)", crashed)
    for (a, b), items in sorted(flips.items()):
        print("\n== %s -> %s: %d" % (a, b, len(items)))
        for tool, cmd, ra, rb in items[:40]:
            print("  [%s] %r\n      old: %s\n      new: %s" % (tool, cmd, ra, rb))

if __name__ == "__main__":
    main()
