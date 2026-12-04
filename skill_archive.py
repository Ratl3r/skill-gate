"""Skill archive core: search, load (card), report+verify, trust log. Stdlib only.

Archive layout (per skill dir under ARCHIVE):
  SKILL.md      full skill (the skill itself)
  card.md       optional short card for small models (<=~1.5K tokens). Falls back to a trimmed SKILL.md.
  verify.json   optional deterministic checks, see CHECK TYPES below.

CHECK TYPES (all evaluated against the model's reported output text / files):
  {"type":"regex","pattern":"..."}        output must match
  {"type":"not_regex","pattern":"..."}    output must NOT match
  {"type":"contains","text":"..."}        output must contain text
  {"type":"min_length","n":200}           output length >= n
  {"type":"json_keys","keys":["a","b"]}   output (or first {...} in it) is JSON with these keys
  {"type":"json_len","key":"k","min":1,"max":9}  JSON list under key has min..max items
  {"type":"file_exists","path":"..."}     file exists and is non-empty
  {"type":"file_regex","path":"...","pattern":"..."}  file content matches
"""
import hashlib, json, os, re, time, uuid
from pathlib import Path

ARCHIVE = Path(os.environ.get("SKILL_ARCHIVE", Path.home() / ".claude" / "skills-library"))
STATE = Path(os.environ.get("SKILL_GATE_STATE") or os.environ.get("SKILL_TEACHER_STATE") or Path(__file__).parent / "state")
CARD_CHARS = 5000
PROMOTE_AFTER = 3  # consecutive passes -> trusted


def _log(name, rec):
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / name, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), **rec}) + "\n")


def _trust():
    p = STATE / "trust.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_trust(t):
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "trust.json").write_text(json.dumps(t, indent=1), encoding="utf-8")


def _index():
    out = []
    idx = ARCHIVE / "INDEX.md"
    if idx.exists():
        for line in idx.read_text(encoding="utf-8").splitlines():
            m = re.match(r"- ([\w.-]+): (.*)", line)
            if m:
                out.append((m.group(1), m.group(2)))
    else:
        out = [(d.name, "") for d in ARCHIVE.iterdir() if (d / "SKILL.md").exists()]
    # enrich with each skill's frontmatter triggers: so routing matches how people phrase tasks
    enriched = []
    for name, desc in out:
        try:
            head = (ARCHIVE / name / "SKILL.md").read_text(encoding="utf-8")[:1200]
            m = re.search(r"triggers:\s*(.+)", head)
            enriched.append((name, desc + " " + (m.group(1) if m else "")))
        except Exception:
            enriched.append((name, desc))
    return enriched


def _tok(s):
    return set(re.findall(r"[a-z0-9]{3,}", s.lower()))


def search(query, limit=5):
    q = _tok(query)
    scored = []
    for name, desc in _index():
        s = len(q & _tok(desc)) + 2 * len(q & _tok(name.replace("-", " ")))
        if s:
            scored.append((s, name, desc))
    scored.sort(reverse=True)
    t = _trust()
    return [{"name": n, "about": d[:140], "trust": t.get(n, {}).get("level", "unverified")}
            for _, n, d in scored[:limit]]


def _safe(name):
    if not re.fullmatch(r"[\w.-]+", name or ""):
        raise ValueError("bad skill name")
    d = ARCHIVE / name
    if not (d / "SKILL.md").exists():
        raise FileNotFoundError(f"no skill '{name}'")
    return d


def _ver(d):
    p = d / "SKILL.md"
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else ""


def _steps_of(d):
    try:
        return json.loads((d / "verify.json").read_text(encoding="utf-8")).get("steps", [])
    except Exception:
        return []


def load(name, card_id=""):
    d = _safe(name)
    run_id = uuid.uuid4().hex[:8]
    (STATE / "runs").mkdir(parents=True, exist_ok=True)
    (STATE / "runs" / f"{run_id}.json").write_text(json.dumps(
        {"run_id": run_id, "skill": name, "card_id": card_id, "ver": _ver(d), "ts": time.time()}), encoding="utf-8")
    if (d / "card.md").exists():
        card = (d / "card.md").read_text(encoding="utf-8")
        kind = "card"
    else:  # fallback: trimmed SKILL.md. write a real card.md for small models.
        card = (d / "SKILL.md").read_text(encoding="utf-8")[:CARD_CHARS]
        kind = "trimmed"
    if (d / "lessons.md").exists():
        card += "\nLessons from past mistakes (do not repeat):\n" + (d / "lessons.md").read_text(encoding="utf-8")
    v = d / "verify.json"
    has_verify = v.exists()
    steps = _steps_of(d)
    if steps:
        card += "\nChecklist (every step is required; report the ids you completed):\n" + \
            "".join(f"- {s['id']}: {s['text']}\n" for s in steps)
    _log("uses.jsonl", {"event": "load", "skill": name, "card": kind, "run_id": run_id})
    return (f"[skill:{name} | run_id:{run_id} | card:{kind} | verifier:{'yes' if has_verify else 'none'}]\n{card}\n\n"
            f"When finished, call skill_report(name='{name}', run_id='{run_id}', output=<final output>, "
            f"steps_done=[ids], created_skills=[names of any NEW skill you wrote to _proposed/]) so it can be checked.")


def _run_check(c, output):
    t = c.get("type")
    try:
        if t == "regex":
            return bool(re.search(c["pattern"], output, re.S)), f"output must match /{c['pattern']}/"
        if t == "not_regex":
            return not re.search(c["pattern"], output, re.S), f"output must not match /{c['pattern']}/"
        if t == "contains":
            return c["text"] in output, f"output must contain '{c['text']}'"
        if t == "min_length":
            return len(output) >= c["n"], f"output must be >= {c['n']} chars"
        if t == "json_keys":
            m = re.search(r"\{.*\}", output, re.S)
            obj = json.loads(m.group(0)) if m else {}
            miss = [k for k in c["keys"] if k not in obj]
            return not miss, f"JSON missing keys: {miss}"
        if t == "json_len":  # {"key":"palette","min":2,"max":16}
            m = re.search(r"\{.*\}", output, re.S)
            n = len(json.loads(m.group(0)).get(c["key"], [])) if m else -1
            return c.get("min", 0) <= n <= c.get("max", 10**9), f"'{c['key']}' must have {c.get('min',0)}-{c.get('max','any')} items (has {n})"
        if t == "file_exists":
            p = Path(c["path"])
            return p.is_file() and p.stat().st_size > 0, f"file missing/empty: {c['path']}"
        if t == "file_regex":
            p = Path(c["path"])
            return p.is_file() and bool(re.search(c["pattern"], p.read_text(errors="replace"), re.S)), \
                f"file {c['path']} must match /{c['pattern']}/"
    except Exception as e:  # malformed check or bad output = fail, not crash
        return False, f"check {t} errored: {e}"
    return False, f"unknown check type {t}"


def _report_core(name, output, task, model, extra_fails):
    d = _safe(name)
    t = _trust()
    rec = t.setdefault(name, {"level": "probation", "streak": 0, "passes": 0, "fails": 0, "models": {}})
    mr = rec.setdefault("models", {}).setdefault(model, {"streak": 0, "known": False})
    vf = d / "verify.json"
    if not vf.exists():
        _log("pending-judge.jsonl", {"skill": name, "task": task, "output": output[:4000]})
        _log("uses.jsonl", {"event": "report", "skill": name, "verdict": "needs_judge"})
        return {"verdict": "needs_judge", "note": "No verifier. Queued for review."}
    checks = json.loads(vf.read_text(encoding="utf-8")).get("checks", [])
    fails = list(extra_fails)
    for c in checks:
        ok, why = _run_check(c, output)
        if not ok:
            fails.append(why)
    if fails:
        rec["streak"] = 0
        rec["fails"] += 1
        rec["level"] = "probation"
        mr["streak"] = 0
        mr["known"] = False
        mr["pending_fail"] = fails
        _log("uses.jsonl", {"event": "report", "skill": name, "verdict": "fail", "fails": fails})
        _log("failures.jsonl", {"skill": name, "task": task, "output": output[:4000], "fails": fails})
        _save_trust(t)
        return {"verdict": "fail", "fix": fails, "note": "Fix these and call skill_report again. 2nd fail: stop and escalate to a human or reviewer."}
    if mr.pop("pending_fail", None):  # fail then pass = a lesson worth keeping for every model
        add_lesson(name, _last_fail(name))
    mr["streak"] += 1
    mr["known"] = mr["streak"] >= PROMOTE_AFTER
    rec["streak"] += 1
    rec["passes"] += 1
    if rec["streak"] >= PROMOTE_AFTER:
        rec["level"] = "trusted"
    _log("uses.jsonl", {"event": "report", "skill": name, "model": model, "verdict": "pass"})
    _save_trust(t)
    known_digest(model)
    return {"verdict": "pass", "trust": rec["level"], "streak": mr["streak"], "known_by_model": mr["known"]}


def _eval_steps(d, output, claimed):
    """Checklist from verify.json 'steps'. A step with a 'check' is PROVEN by the archive itself;
    one without is only ATTESTED (worker claims its id). Unproven + unclaimed = failed."""
    out, fails = [], []
    for s in _steps_of(d):
        if "check" in s:
            ok, why = _run_check(s["check"], output)
            st = "proven" if ok else "failed"
        else:
            ok, why = s["id"] in claimed, "not claimed done"
            st = "attested" if ok else "failed"
        out.append({"id": s["id"], "text": s["text"], "status": st})
        if not ok:
            fails.append(f"step {s['id']} ({s['text']}): {why}")
    return out, fails


def _eval_created(names):
    """A new/improved skill must be stored in ARCHIVE/_proposed/<name>/ with SKILL.md + verify.json.
    Stated-but-not-stored is a failure. Promotion out of _proposed is a separate, gated step."""
    out, fails = [], []
    for n in names:
        p = ARCHIVE / "_proposed" / n
        miss = [f for f in ("SKILL.md", "verify.json") if not re.fullmatch(r"[\w.-]+", n) or not (p / f).is_file()]
        out.append({"name": n, "status": "stored" if not miss else "invalid", "missing": miss})
        if miss:
            fails.append(f"created skill '{n}' not stored in _proposed/ (missing {miss})")
        else:
            _log("proposed.jsonl", {"skill": n, "ver": _ver(p)})
    return out, fails


def report(name, output, task="", model="any", run_id="", card_id="", steps_done=None, created_skills=None):
    d = _safe(name)
    run_id = re.sub(r"[^\w-]", "", run_id or "")[:32]  # run_id becomes a filename: no path separators
    steps, f1 = _eval_steps(d, output, set(steps_done or []))
    created, f2 = _eval_created(created_skills or [])
    res = _report_core(name, output, task, model, f1 + f2)
    run = {}
    try:
        run = json.loads((STATE / "runs" / f"{run_id}.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    rid = run_id or "norun-" + uuid.uuid4().hex[:6]
    rec = {"run_id": rid, "card_id": card_id or run.get("card_id", ""), "skill": name, "model": model,
           "loaded": run.get("skill") == name,  # proof the playbook was fetched before reporting
           "playbook_changed": bool(run) and run.get("ver") != _ver(d),
           "ver": _ver(d), "verdict": res["verdict"], "steps": steps, "created_skills": created,
           "ts": time.time()}
    (STATE / "receipts").mkdir(parents=True, exist_ok=True)
    (STATE / "receipts" / f"{rid}-{int(time.time())}.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    res["receipt"] = rid
    res["proof"] = {s["status"]: sum(1 for x in steps if x["status"] == s["status"]) for s in steps}
    return res


def gate(card_id):
    """Close-gate for a Kanban card. ok only if every skill run on the card has a passing,
    load-backed receipt (latest per run) and nothing was loaded without being reported."""
    reasons, latest = [], {}
    for f in sorted((STATE / "receipts").glob("*.json")) if (STATE / "receipts").is_dir() else []:
        r = json.loads(f.read_text(encoding="utf-8"))
        if r["card_id"] == card_id:
            latest[r["run_id"]] = r  # sorted by name = by timestamp suffix, last wins
    for f in (STATE / "runs").glob("*.json") if (STATE / "runs").is_dir() else []:
        r = json.loads(f.read_text(encoding="utf-8"))
        if r["card_id"] == card_id and r["run_id"] not in latest:
            reasons.append(f"skill {r['skill']} (run {r['run_id']}) loaded but never reported")
    if not latest:
        reasons.append("no receipts for this card")
    flags = []
    for r in latest.values():
        tag = f"{r['skill']}/{r['run_id']}"
        if r["verdict"] == "needs_judge" and os.environ.get("SKILL_GATE_UNVERIFIED", "flag") != "block":
            flags.append(f"{tag}: unverified (skill has no checklist)")  # lenient: allowed, but visible
        elif r["verdict"] != "pass":
            reasons.append(f"{tag}: verdict {r['verdict']}")
        if not r["loaded"]:
            reasons.append(f"{tag}: playbook load not proven")
        if r["playbook_changed"]:
            reasons.append(f"{tag}: skill changed mid-run")
    return {"ok": not reasons, "reasons": reasons, "flags": flags, "receipts": sorted(latest)}


def gate_decision(card_id, source=""):
    """Mode-aware gate used by every completion path. SKILL_GATE=enforce blocks, warn (default) only logs, off skips.
    Returns {mode, ok, reasons, receipts, block}. Every non-off call is logged to state/gate.jsonl."""
    mode = os.environ.get("SKILL_GATE", "warn").lower()
    if mode == "off":
        return {"mode": mode, "ok": True, "reasons": [], "receipts": [], "block": False}
    try:
        g = gate(card_id)
    except Exception as e:  # gate broken: enforce fails closed
        g = {"ok": False, "reasons": [f"gate unavailable: {e}"], "receipts": []}
    out = {"mode": mode, **g, "block": mode == "enforce" and not g["ok"]}
    _log("gate.jsonl", {"card": card_id, "source": source, "mode": mode, "ok": g["ok"], "reasons": g["reasons"],
                        "flags": g.get("flags", [])})
    return out


def _last_fail(name):
    try:
        lines = (STATE / "failures.jsonl").read_text(encoding="utf-8").splitlines()
        for l in reversed(lines):
            r = json.loads(l)
            if r["skill"] == name:
                return r["fails"]
    except Exception:
        pass
    return []


def add_lesson(name, fails):
    """Persist a fix learned from a fail->pass so every later load shows it. """
    d = _safe(name)
    lf = d / "lessons.md"
    old = lf.read_text(encoding="utf-8") if lf.exists() else ""
    new = [f"- Past mistake: {f}\n" for f in fails if f not in old]
    if new:
        lf.write_text(old + "".join(new), encoding="utf-8")


def known_digest(model):
    """Write state/KNOWN-SKILLS-<model>.md: skills this model has mastered. Injected into its system prompt."""
    t = _trust()
    mine = [n for n, r in t.items() if r.get("models", {}).get(model, {}).get("known")]
    desc = dict(_index())
    text = ""
    if mine:
        text = "Skills you have mastered (apply them; call skill_load for the card):\n"
        text += "".join(f"- {n}: {desc.get(n, '')[:100]}\n" for n in mine)
    STATE.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w.-]", "_", model)
    (STATE / f"KNOWN-SKILLS-{safe}.md").write_text(text, encoding="utf-8")
    return text
