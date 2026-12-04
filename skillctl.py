"""CLI over the skill archive for agents with no MCP (ChatGPT via a human/shell, any shell-only worker).
Same archive, same receipts, same gate as the MCP tools.
  python skillctl.py search "<task>"
  python skillctl.py load <name> [--card ID]
  python skillctl.py report <name> --run RID [--card ID] [--steps s1,s2] [--created a,b] [--model M] [--file out.txt]   (output on stdin if no --file)
  python skillctl.py gate <card_id>
Prints JSON (report/gate/search) or the card text (load).
"""
import argparse, json, sys
import skill_archive as sa


def _csv(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def main(argv=None):
    p = argparse.ArgumentParser(prog="skillctl")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("query"); s.add_argument("--limit", type=int, default=5)
    l = sub.add_parser("load"); l.add_argument("name"); l.add_argument("--card", default="")
    r = sub.add_parser("report"); r.add_argument("name"); r.add_argument("--run", default=""); r.add_argument("--card", default="")
    r.add_argument("--steps", default=""); r.add_argument("--created", default=""); r.add_argument("--model", default="cli")
    r.add_argument("--task", default=""); r.add_argument("--file", default="")
    g = sub.add_parser("gate"); g.add_argument("card_id")
    a = p.parse_args(argv)
    if a.cmd == "search":
        out = sa.search(a.query, a.limit)
    elif a.cmd == "load":
        out = sa.load(a.name, a.card)
    elif a.cmd == "report":
        text = open(a.file, encoding="utf-8").read() if a.file else sys.stdin.buffer.read().decode("utf-8")
        out = sa.report(a.name, text, a.task, a.model, a.run, a.card, _csv(a.steps), _csv(a.created))
    else:
        out = sa.gate(a.card_id)
    print(out if isinstance(out, str) else json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
