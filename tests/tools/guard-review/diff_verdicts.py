"""Run a corpus of commands through guard_bash at two checkouts and compare.

Usage: python3 diff_verdicts.py <dev_worktree> <pr_worktree>
The corpus is every string literal of the guard tests at both checkouts, plus a few
hand-written shapes. Each DIFF line must be a verdict change the PR intends.
"""
import ast, json, os, subprocess, sys, glob, tempfile
old, new = sys.argv[1], sys.argv[2]
corpus = set()
for root in (old, new):
    for path in glob.glob(os.path.join(root, "tests", "test_guard*.py")) + [os.path.join(root, "tests", "test_hooks.py")] + glob.glob(os.path.join(root, "tests", "test_*policy*.py")):
        for node in ast.walk(ast.parse(open(path).read())):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and 2 < len(node.value) < 600:
                corpus.add(node.value)
corpus |= {"echo a\\ b > x\\.env", "ECHO hi > .env", "cat <<'EOF'\nrm -rf /\nEOF", "echo `\nrm -rf /",
           "printf '%s' @'\nrm -rf /etc\n'@", "RM -rf /", "echo x > sub\\.env", "git push --force origin main"}
# Reproduction strings of issues #55 #56 #59 #62.
corpus |= {"rm -rf dist & rm -rf /etc", "echo hi & rm -rf /", "bash -c \"git push -f origin main\"", "sh -c 'rm -rf /'",
           "git push origin --delete main", "git push -d origin master", "git push origin :main",
           "cd /etc && echo x > passwd", "cd .git && echo x > config"}
corpus = sorted(corpus)
ws = tempfile.mkdtemp()
def run(root, cmd, tool, shape):
    if shape == "claude":
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": cmd}, "cwd": ws}
    else:  # no tool_name at all
        payload = {"hook_event_name": "PreToolUse", "tool_input": {"command": cmd}, "cwd": ws}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=ws, MAICELIUM_ROOT=ws)
    p = subprocess.run([sys.executable, os.path.join(root, "bin/hooks/guard_bash.py")], input=json.dumps(payload),
                       capture_output=True, text=True, env=env, cwd=ws)
    return (p.returncode, p.stdout.strip(), p.stderr.strip())
diffs = 0; tally = {}
for tool, shape in (("Bash", "claude"), ("Shell", "claude"), (None, "bare")):
    for cmd in corpus:
        a, b = run(old, cmd, tool, shape), run(new, cmd, tool, shape)
        key = "deny" if ("deny" in a[1] or a[0] == 2) else ("ask" if "ask" in a[1] else "pass")
        tally[(tool, key)] = tally.get((tool, key), 0) + 1
        if a != b:
            diffs += 1; print("DIFF", tool, repr(cmd)[:100], a[:2], b[:2])
print("commands", len(corpus), "differences", diffs); print(tally)
