"""End-to-end demo using the CLI and a throwaway state dir. Run: python examples/walkthrough.py"""
import os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp())
shutil.copytree(root / "examples" / "skills", tmp / "skills")  # a fail->pass writes lessons.md into the skill dir
env = {**os.environ, "SKILL_ARCHIVE": str(tmp / "skills"), "SKILL_GATE_STATE": str(tmp / "state")}


def ctl(*args, stdin=None):
    r = subprocess.run([sys.executable, str(root / "skillctl.py"), *args], input=stdin,
                       capture_output=True, text=True, env=env)
    print("$ skillctl", " ".join(args))
    print(r.stdout.strip() or r.stderr.strip(), "\n")
    return r.stdout


ctl("search", "write release notes")
card = ctl("load", "release-notes", "--card", "T1")
rid = re.search(r"run_id:(\w+)", card).group(1)
ctl("gate", "T1")  # loaded but not reported: blocked
ctl("report", "release-notes", "--run", rid, "--card", "T1", "--steps", "reread",
    stdin="some text that is long enough to pass the length check")  # fails: sections missing
ctl("report", "release-notes", "--run", rid, "--card", "T1", "--steps", "reread",
    stdin="## Changes\n- Added the gate\n\n## Breaking\nnone\n")  # passes
ctl("gate", "T1")  # ok
