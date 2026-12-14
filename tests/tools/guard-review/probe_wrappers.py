import json, os, subprocess, sys, tempfile
tmp=tempfile.mkdtemp(); ws=os.path.join(tmp,"ws")
for d in ("sub",".git","projects","mesh","bin/hooks",".claude"): os.makedirs(os.path.join(ws,d))
CASES=["cd /nonexistent || return 1; rm bin/hooks/guard_write.py", "cd /nonexistent || return; echo x > bin/hooks/guard_bash.py",
 "cd /etc || exit 1 & rm bin/hooks/guard_bash.py", "cd sub || exit 1 & echo x > ../../out.txt",
 "timeout 60 bash -c '\necho K=v > .env\n'", "sudo -u x sh -c '\necho K=v > .env\n'", "timeout 60 bash -c '\ngit push -f origin main\n'",
 "nohup bash -c '\necho K=v > .env\n' &", "xargs sh -c '\necho K=v > .env\n'", "time bash -c '\necho K=v > .env\n'",
 "bash -c '\necho K=v > .env\n'", "cd /nonexistent || exit 1; rm bin/hooks/guard_write.py"]
for root in sys.argv[1:]:
    print("==", os.path.basename(root))
    for c in CASES:
        p={"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":c},"cwd":ws}
        r=subprocess.run([sys.executable,os.path.join(root,"bin/hooks/guard_bash.py")],input=json.dumps(p),capture_output=True,text=True,cwd=ws,env=dict(os.environ,MAICELIUM_ROOT=ws,MAICELIUM_TMP_ROOTS=os.path.join(ws,"__none__")))
        d="allow"
        if r.stdout.strip(): d=json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"]
        print("  %-5s | %r" % (d,c))
