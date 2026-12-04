"""Minimal stdlib MCP stdio server exposing the skill archive. No 'mcp' package needed."""
import json, sys
import skill_archive as sa

TOOLS = {
    "skill_search": ("Find skills in the archive for a task. Call this BEFORE starting any specialty task.",
                     {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"],
                     lambda a: sa.search(a["query"], int(a.get("limit", 5)))),
    "skill_load": ("Load a skill card by name and follow it exactly.",
                   {"name": {"type": "string"}, "card_id": {"type": "string"}}, ["name"],
                   lambda a: sa.load(a["name"], a.get("card_id", ""))),
    "skill_report": ("After finishing a task with a skill, submit your final output for verification. Fix and resubmit on fail. "
                     "Pass run_id from skill_load, steps_done ids, and created_skills for any new skill you wrote to _proposed/.",
                     {"name": {"type": "string"}, "output": {"type": "string"}, "task": {"type": "string"},
                      "run_id": {"type": "string"}, "card_id": {"type": "string"},
                      "steps_done": {"type": "array", "items": {"type": "string"}},
                      "created_skills": {"type": "array", "items": {"type": "string"}}},
                     ["name", "output"],
                     lambda a: sa.report(a["name"], a["output"], a.get("task", ""), a.get("model", "mcp"),
                                         a.get("run_id", ""), a.get("card_id", ""),
                                         a.get("steps_done"), a.get("created_skills"))),
    "skill_gate": ("Close-gate for a card: ok only if every skill run on it has a passing, load-backed receipt.",
                   {"card_id": {"type": "string"}}, ["card_id"], lambda a: sa.gate(a["card_id"])),
}


def schema():
    return [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r}}
            for n, (d, p, r, _) in TOOLS.items()]


def call(name, args):
    return TOOLS[name][3](args)


def handle(m):
    meth, mid = m.get("method"), m.get("id")
    if meth == "initialize":
        return {"protocolVersion": m["params"].get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "skill-gate", "version": "0.1.0"}}
    if meth == "tools/list":
        return {"tools": schema()}
    if meth == "tools/call":
        p = m["params"]
        try:
            r = call(p["name"], p.get("arguments", {}))
            return {"content": [{"type": "text", "text": r if isinstance(r, str) else json.dumps(r)}]}
        except Exception as e:
            return {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}
    if meth == "ping":
        return {}
    return None if mid is None else {"__err": (-32601, f"no method {meth}")}


if __name__ == "__main__":
    for line in sys.stdin:
        if not line.strip():
            continue
        m = json.loads(line)
        r = handle(m)
        if m.get("id") is None or r is None:
            continue
        if "__err" in r:
            out = {"jsonrpc": "2.0", "id": m["id"], "error": {"code": r["__err"][0], "message": r["__err"][1]}}
        else:
            out = {"jsonrpc": "2.0", "id": m["id"], "result": r}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()
