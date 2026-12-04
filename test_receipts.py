"""Run: python test_receipts.py  (temp archive/state, no side effects)"""
import json, os, re, sys, tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["SKILL_ARCHIVE"] = str(tmp / "arch")
os.environ["SKILL_GATE_STATE"] = str(tmp / "state")
sys.path.insert(0, str(Path(__file__).parent))
import skill_archive as sa

A = tmp / "arch"
(A / "demo").mkdir(parents=True)
(A / "demo" / "SKILL.md").write_text("# demo\nDo the thing.", encoding="utf-8")
(A / "demo" / "verify.json").write_text(json.dumps({
    "checks": [{"type": "contains", "text": "DONE"}],
    "steps": [{"id": "s1", "text": "wrote result", "check": {"type": "regex", "pattern": r"result=\d+"}},
              {"id": "s2", "text": "reviewed own work"}]}), encoding="utf-8")

# 1. gate blocks a loaded-but-unreported run
card = sa.load("demo", "C1")
rid = re.search(r"run_id:(\w+)", card).group(1)
assert "s1: wrote result" in card
g = sa.gate("C1"); assert not g["ok"] and "never reported" in g["reasons"][0], g

# 2. missing attested step -> fail, step reason surfaced
r = sa.report("demo", "DONE result=5", run_id=rid, card_id="C1", steps_done=[])
assert r["verdict"] == "fail" and any("s2" in f for f in r["fix"]), r
assert not sa.gate("C1")["ok"]

# 3. all steps + stored new skill -> pass, gate opens
(A / "_proposed" / "newskill").mkdir(parents=True)
for f in ("SKILL.md", "verify.json"):
    (A / "_proposed" / "newskill" / f).write_text("{}" if f.endswith("json") else "x", encoding="utf-8")
r = sa.report("demo", "DONE result=5", run_id=rid, card_id="C1", steps_done=["s2"], created_skills=["newskill"])
assert r["verdict"] == "pass", r
g = sa.gate("C1"); assert g["ok"], g

# 4. claiming a new skill that was never stored fails; no load proof fails the gate
r = sa.report("demo", "DONE result=5", run_id="", card_id="C2", steps_done=["s2"], created_skills=["ghost"])
assert r["verdict"] == "fail"
r = sa.report("demo", "DONE result=5", run_id="", card_id="C3", steps_done=["s2"])
assert r["verdict"] == "pass" and not sa.gate("C3")["ok"] and "load not proven" in sa.gate("C3")["reasons"][0]
# 5. skill with no verify.json: lenient = gate ok but flagged; SKILL_GATE_UNVERIFIED=block = blocked
(A / "nov").mkdir()
(A / "nov" / "SKILL.md").write_text("# no checklist", encoding="utf-8")
rid = re.search(r"run_id:(\w+)", sa.load("nov", "C4")).group(1)
assert sa.report("nov", "did it", run_id=rid, card_id="C4")["verdict"] == "needs_judge"
g = sa.gate("C4"); assert g["ok"] and "unverified" in g["flags"][0], g
os.environ["SKILL_GATE_UNVERIFIED"] = "block"
assert not sa.gate("C4")["ok"]
del os.environ["SKILL_GATE_UNVERIFIED"]
# 6. run_id cannot escape the state dir
r = sa.report("demo", "DONE result=5", run_id="../../evil", card_id="C5", steps_done=["s2"])
assert not any(tmp.rglob("evil*")) or all(str(p).startswith(str(tmp / "state")) for p in tmp.rglob("evil*"))
print("ok")
