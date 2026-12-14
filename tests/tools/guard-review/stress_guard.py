"""Fuzz guard_bash._evaluate (PowerShell dialect and plain Bash): no exception, no slow input.

Usage: python3 stress_guard.py <pr_worktree>
The word list and the long inputs cover `&`, `bash -c`, `cd` and `git push`.
Why: in an earlier PR a quoting regex was quadratic (40 KB took 5.3 s). Inputs of
15-600 KB should stay well under 1 s; the hook has a 10 s timeout.
"""
import sys, time, random, os, tempfile
root = sys.argv[1]
sys.path.insert(0, os.path.join(root, "bin/hooks"))
import guard_bash as g, _policy, _powershell as p
ws = tempfile.mkdtemp()
def run(cmd, dialect):
    payload = {"tool_name": "PowerShell" if dialect else "Bash", "tool_input": {"command": cmd}, "cwd": ws}
    try:
        g._evaluate(p.normalise(cmd) if dialect else cmd, payload, ws, _policy, dialect)
    except SystemExit:
        pass
random.seed(3)
ps_words = ["Remove-Item", "rm", "-Recurse", "-r", "-fo", "Set-Content", "sc", "Out-File", "New-Item", "-ItemType", "sym", "ni",
            "Tee-Object", "-Path:", "-Value", "'K=v'", ".env", "C:\\", "C:\\Users\\x", "|", ";", "{", "}", "&", ".", "$x =", "%",
            "@'\n", "'@", "`", "\"", "'", "\n", ">", "$env:HOME", "${a}", "(", ")", "-ea", "0", "bin\\hooks\\guard_bash.py", "*", "~", "-Destination:", "mesh/x", "Copy-Item"]
sh_words = ["rm", "-rf", "/", "/etc", "dist", "&", "&&", "||", "|&", "|", ";", "\n", "(", ")", "cd", "cd -", "..", "/tmp", "$D", "~", "pushd", "popd",
            "bash", "sh", "-c", "-lc", "-o", "pipefail", "'", "\"", "\\", "git", "push", "-f", "-d", "--delete", "origin", "main", ":main", "+:main",
            "refs/heads/master", ">", ">>", "2>&1", "&>", ">&", "tee", ".env", "x.txt", "ln", "-s", "projects/x", "echo", "sudo", "env", "A=1", "bin/hooks/guard_bash.py"]
for label, words, dialect in (("fuzz-ps", ps_words, p), ("fuzz-sh", sh_words, None)):
    t = time.time(); n = 0
    for i in range(4000):
        cmd = " ".join(random.choice(words) for _ in range(random.randint(1, 14)))
        run(cmd, dialect); n += 1
    print(label, n, "no exception", round(time.time() - t, 2), "s")
long_inputs = (("many-stages", "Remove-Item x | " * 3000), ("braces", "% { " * 3000 + "}" * 3000), ("args", "Set-Content " + "a " * 20000),
               ("semis", "sc a b; " * 3000), ("quotes", "'" * 20001), ("links", "ni -ItemType sym a -Value b\n" * 2000),
               ("amps", "echo a & " * 5000), ("cds", "cd a && " * 5000 + "echo x > f"), ("parens", "(" * 5000 + "cd a" + ")" * 5000),
               ("nested-c", "bash -c " * 3000 + "'ls'"), ("nested-quoted", "bash -c '" * 40 + "ls" + "'" * 40),
               ("pushes", "git push origin :x " * 5000), ("big-c", "bash -c '" + "echo a; " * 20000 + "'"))
for name, s in long_inputs:
    t1 = time.time(); run(s, p); a = time.time() - t1
    t1 = time.time(); run(s, None); b = time.time() - t1
    print(name, len(s), "ps", round(a, 3), "bash", round(b, 3))
