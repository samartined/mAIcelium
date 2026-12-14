"""Real-command corpus: every Bash command of Claude Code transcripts through two guard checkouts.

Usage: python3 transcript_diff.py <dev_worktree> <pr_worktree> <transcript.jsonl> [more.jsonl ...]
A corpus nobody wrote for the change under review: each flip is an intended class
or a false positive on a real idiom.
"""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_diff import RUNNER

def commands(path):
    for line in open(path, errors="replace"):
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        msg = ev.get("message") or {}
        for part in msg.get("content") or [] if isinstance(msg.get("content"), list) else []:
            if isinstance(part, dict) and part.get("type") == "tool_use" and part.get("name") == "Bash":
                cmd = (part.get("input") or {}).get("command")
                if isinstance(cmd, str) and cmd.strip():
                    yield cmd

old, new, files = sys.argv[1], sys.argv[2], sys.argv[3:]
cmds = sorted({c for f in files for c in commands(f)})
tmp = tempfile.mkdtemp(); ws = os.path.join(tmp, "ws")
for d in ("sub", ".git", "projects", "mesh", "bin/hooks", ".claude"):
    os.makedirs(os.path.join(ws, d))
cfile = os.path.join(tmp, "c.json"); json.dump([["Bash", c] for c in cmds], open(cfile, "w"))
rfile = os.path.join(tmp, "r.py"); open(rfile, "w").write(RUNNER)
res = []
for label, root in (("old", old), ("new", new)):
    o = os.path.join(tmp, label + ".json")
    subprocess.run([sys.executable, rfile, root, ws, cfile, o], check=True, cwd=ws)
    res.append(json.load(open(o)))
flips = [(c, a, b) for c, a, b in zip(cmds, *res) if a[0] != b[0]]
tally = {}
for r in res[0]:
    tally[r[0]] = tally.get(r[0], 0) + 1
print("commands", len(cmds), "old verdicts", tally, "flips", len(flips))
for c, a, b in flips:
    print("\n%s -> %s | %s\n   %r" % (a[0], b[0], (b[1] or a[1]), c[:300]))
