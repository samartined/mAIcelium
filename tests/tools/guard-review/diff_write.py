"""Compare guard_write verdicts and the WORKSPACE.md path parser at two checkouts.

Usage: python3 diff_write.py <dev_worktree> <pr_worktree>
A guard_bash change must not move these: expect 0 diffs.
"""
import json, os, subprocess, sys, tempfile
old, new = sys.argv[1], sys.argv[2]
ws = tempfile.mkdtemp(); os.makedirs(os.path.join(ws, "sub")); os.makedirs(os.path.join(ws, "bin/hooks"))
paths = ["/etc/passwd", "/x", "\\x", "C:/x", "C:\\x", "C:x", "x", "", "//srv/share", "./a", "../a", "~/a", ws + "/a.txt", ws + "/.env",
         ws + "/sub/.env", ws + "/bin/hooks/guard_bash.py", ws + "/bin/py.cmd", ws + "/.claude/settings.json", ws + "/../out.txt",
         "/tmp/x", "/root/.ssh/id_rsa", ws + "/.git/config", ws + "/a\\b", "\\\\srv\\share\\f", "/", ws, ws + "/projects/p/f.py", "sub/.env"]
def guard(root, tool, path):
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"file_path": path, "content": "x", "notebook_path": path}, "cwd": ws}
    p = subprocess.run([sys.executable, os.path.join(root, "bin/hooks/guard_write.py")], input=json.dumps(payload), capture_output=True, text=True,
                       env=dict(os.environ, CLAUDE_PROJECT_DIR=ws, MAICELIUM_ROOT=ws), cwd=ws)
    return p.returncode, p.stdout.strip()
def parse(root, raw):
    code = "import sys; sys.path.insert(0, sys.argv[1] + '/bin'); from _lib import workspace as w\ntry:\n print(repr(w._parse_path_value(sys.argv[2], sys.argv[3])))\nexcept BaseException as e:\n print(type(e).__name__, e)"
    return subprocess.run([sys.executable, "-c", code, root, raw, ws], capture_output=True, text=True).stdout.strip()
d = n = 0; tally = {}
for tool in ("Write", "Edit", "NotebookEdit"):
    for p in paths:
        a, b = guard(old, tool, p), guard(new, tool, p); n += 1
        k = "deny" if "deny" in a[1] else "ask" if '"ask"' in a[1] else "pass"; tally[k] = tally.get(k, 0) + 1
        if a != b: d += 1; print("DIFF guard", tool, repr(p), a, b)
for p in paths:
    a, b = parse(old, p), parse(new, p); n += 1
    if a != b: d += 1; print("DIFF parse", repr(p), a, b)
print("cases", n, "differences", d, tally)
