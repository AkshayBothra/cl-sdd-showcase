import os, subprocess, sys, time, socket, re
REPO = "C:/work-ref/df40c8e3"
HERE = os.path.dirname(os.path.abspath(__file__))
files = ["test_spec001_expenses.py", "test_spec002_approvals.py", "test_spec004_two_level.py"]
port = 18700
for mode in sys.argv[1:]:
    for f in files:
        port += 1
        srv = subprocess.Popen([sys.executable, os.path.join(HERE, "refapp.py"), str(port), mode,
                                REPO + "/seed/org.json"])
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close(); break
            except OSError:
                time.sleep(0.1)
        env = dict(os.environ, REFEREE_BASE_URL=f"http://127.0.0.1:{port}")
        r = subprocess.run([sys.executable, "-m", "pytest", "referee_out/" + f, "-q", "-rf",
                            "-p", "no:cacheprovider", "--tb=line"],
                           cwd=REPO, env=env, capture_output=True, text=True)
        srv.kill()
        fails = [l for l in r.stdout.splitlines() if l.startswith("FAILED")]
        summary = r.stdout.strip().splitlines()[-1]
        print(f"MODE {mode} {f}: {summary}")
        for l in fails:
            print("   ", l[:230])
