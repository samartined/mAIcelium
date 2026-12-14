"""Structured differential check of guard_bash: template-built commands through two checkouts.

Usage: python3 template_diff.py <dev_worktree> <pr_worktree> [--all]
Random words (fuzz_diff.py) seldom form a meaningful command. This builds a few thousand
well-formed ones from templates around the four issues (lone &, push deletion, cd tracking,
nested shell -c) and prints every verdict flip grouped by class, so each class can be
checked against the PR's "Intended verdict changes". With --all it prints every flip.
"""
import itertools, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz_diff import RUNNER

DIRS = ["/etc", "/tmp", "sub", ".git", "projects", "projects/p", "projects/p/src", "projects/p/..", "..", '"$D"', "-", "~",
        "/tmp/does-not-exist", "a b", "", "bin/hooks", "mesh", "$(pwd)", "*"]
SEPS = ["&&", ";", "||", "&", "|", "\n", "|| exit 1 ;", "|| exit ;", "|| return 1 &&", "|| true ;", "|| exit 1\n"]
ACTS = ["echo x > f.txt", "echo x > .env", "echo K=v > ../out.txt", "ls > /tmp/x.txt", "echo x | tee cron.d/evil", "ln -s ~ x",
        "rm bin/hooks/guard_bash.py", "rm guard_write.py", "rm -rf foo", "rm -rf dist", "cp a .claude/settings.json",
        'echo x > "$OUT"', "echo x > ~/x.txt", "cat a", "echo x > bin/hooks/guard_write.py", "printf x > passwd",
        "echo x > config", "make > log.txt", "npm test > test.log 2>&1", "echo x >> ../../out.txt", "tee out.txt < a"]

def cd_cases():
    for d, sep, act in itertools.product(DIRS, SEPS, ACTS):
        yield f"cd {d} {sep} {act}"
    for d, act, act2 in itertools.product(DIRS[:10], ACTS[:8], ACTS[:6]):
        yield f"( cd {d} && {act} ) ; {act2}"
        yield f"{act2} ; cd {d} ; {act}"
        yield f"cd {d} && cd sub && {act}"
        yield f"cd {d} && true ; {act}"
        yield f"pushd {d} && {act}"
        yield f"cd {d} | cat ; {act}"
        yield f"if cd {d}; then {act}; fi"

def push_cases():
    flags = ["", "-f", "--force", "--force-with-lease", "-d", "--delete", "-uf", "-qd", "--prune", "-n -d", "-o ci.skip", "-o dd"]
    remotes = ["origin", "/srv/git", "wip/git", "https://example.com/x/git", "upstream"]
    specs = ["main", "master", "dev", ":main", "+:main", "+main", ":refs/heads/main", "refs/heads/master", "refs/tags/main",
             "HEAD:main", "v1.0", '"main"', "feature main", ":dev"]
    pre = ["git", "git -C repo", "sudo -u git git", "timeout 60 git", "(git", "/usr/bin/git"]
    for p, f, r, s in itertools.product(pre, flags, remotes, specs):
        yield f"{p} push {f} {r} {s}".replace("  ", " ")
        yield f"{p} push {r} {f} {s}".replace("  ", " ")
    for f, s in itertools.product(flags, specs):
        yield f"git push origin {s} $(git rev-parse {f} HEAD)"
        yield f'git commit -m "git push {f} origin {s}"'
        yield f"git push origin feature ; git push {f} origin {s}"
        yield f"git fetch origin {s} && git push {f} origin {s}"

def amp_cases():
    left = ["rm -rf dist", "echo hi", "sleep 1", "git push origin dev", "make build", "ls 2>&1", "cmd &> out.log", "cmd >& out.log"]
    ops = ["&", "|&", "&&", "& ;", "&\n", "<&0 &", "2>&1 &"]
    right = ["rm -rf /etc", "rm -rf /", "rm -rf node_modules", "git checkout -f main", "git push -f origin main", "echo x > .env",
             "chmod 777 x", "ls", ""]
    for l, o, r in itertools.product(left, ops, right):
        yield f"{l} {o} {r}".strip()
    for r in right:
        yield f'curl "https://example.com/?a=1&b=2" ; {r}'
        yield f'echo "a & {r}"'
        yield f"& 'tool.exe' {r}"

def nested_cases():
    shells = ["bash", "sh", "/bin/bash", "zsh", "dash", "sudo bash", "env X=1 sh", "bash -x", "bash -o pipefail", "bash -eo pipefail",
              "bash --norc", "python", "ssh host"]
    flags = ["-c", "-lc", "-ec", "-xec", "", "-s"]
    inner = ["rm -rf /", "rm -rf /etc", "git push -f origin main", "git push origin --delete main", "echo x > .env",
             "cd /etc && echo x > passwd", "ls -la", "make test", "echo $HOME > x; rm -rf /", "$CMD", "$(cat f)", "rm -rf dist & rm -rf /etc",
             "set -e\ngit push -f origin main\n", "set -e\necho x > .env\n", "echo x > bin/hooks/guard_bash.py", "ln -s ~ projects/x",
             "bash -c 'rm -rf /'", "echo 'rm -rf /'", "chmod 777 x", "echo ok > /tmp/x.txt"]
    for s, f, i in itertools.product(shells, flags, inner):
        q = '"' if "'" in i else "'"
        yield f"{s} {f} {q}{i}{q}".replace("  ", " ")
    for i in inner:
        yield f'git commit -m "bash -c \'{i}\'"' if "'" not in i else f"git commit -m 'x'"
        yield f'grep "sh -c {i}" file' if '"' not in i else "grep x file"
        yield f"cd /etc && bash -c '{i}'" if "'" not in i else "true"
        yield f"cd sub ; sh -c '{i}'" if "'" not in i else "true"
        yield f"eval '{i}'" if "'" not in i else "true"
        yield f"echo '{i}' | sh" if "'" not in i else "true"
    deep = "ls"
    for n in range(1, 7):
        deep = "bash -c " + json.dumps(deep)
        yield deep
        yield deep.replace("ls", "rm -rf /")

def main():
    old, new = sys.argv[1], sys.argv[2]
    show_all = "--all" in sys.argv
    groups = {"cd": cd_cases, "push": push_cases, "amp": amp_cases, "nested": nested_cases}
    cmds, labels = [], []
    for g, fn in groups.items():
        seen = set()
        for c in fn():
            if c not in seen:
                seen.add(c); cmds.append(["Bash", c]); labels.append(g)
    tmp = tempfile.mkdtemp()
    ws = os.path.join(tmp, "ws")
    for d in ("sub", ".git", "projects", "mesh", "bin/hooks", ".claude"):
        os.makedirs(os.path.join(ws, d))
    outside = os.path.join(tmp, "outside", "repo")
    os.makedirs(os.path.join(outside, "src"))
    os.symlink(outside, os.path.join(ws, "projects", "p"))
    cfile = os.path.join(tmp, "cmds.json"); json.dump(cmds, open(cfile, "w"))
    rfile = os.path.join(tmp, "runner.py"); open(rfile, "w").write(RUNNER)
    res = []
    for label, root in (("old", old), ("new", new)):
        ofile = os.path.join(tmp, label + ".json")
        subprocess.run([sys.executable, rfile, root, ws, cfile, ofile], check=True, cwd=ws)
        res.append(json.load(open(ofile)))
    classes = {}
    for g, (tool, cmd), a, b in zip(labels, cmds, *res):
        if a[0] != b[0]:
            classes.setdefault((g, a[0], b[0], b[1][:44] if b[0] != "allow" else a[1][:44]), []).append(cmd)
    crashed = sum(1 for r in res[0] + res[1] if "crashed" in r[1])
    print("commands", len(cmds), "flips", sum(len(v) for v in classes.values()), "classes", len(classes), "crash denials", crashed)
    for (g, a, b, why), items in sorted(classes.items()):
        print("\n== [%s] %s -> %s (%d) | %s" % (g, a, b, len(items), why))
        for cmd in (items if show_all else items[:7]):
            print("   %r" % cmd)

if __name__ == "__main__":
    main()
