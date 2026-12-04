# Skill protocol (paste into an agent's instructions)

One skill archive, one receipt store, the same rules for every agent and model.
Tools (MCP server `skill-gate`): `skill_search`, `skill_load`, `skill_report`, `skill_gate`.

## For every non-trivial task
1. `skill_search(query=<the task>)`. Pick the best match. No match: do the task normally and see step 6.
2. `skill_load(name, card_id=<task/card id if you have one>)`. Keep the returned `run_id`. Follow the card and its checklist exactly. Do not paraphrase from memory; the card is current.
3. Do the work. Every checklist step is required.
4. `skill_report(name, run_id, output=<final output>, steps_done=[ids you completed], card_id)`.
5. On `fail`, fix exactly what `fix` lists and report again. Second fail: stop and escalate to a human. Do not loop.
6. If you worked out something reusable (a new method, or a better way to do an existing skill):
   - write it to `<archive>/_proposed/<name>/SKILL.md` + `verify.json` (checks + steps),
   - list it in `created_skills=[name]` on the report. Stated but not stored is a fail.
   - never edit a live skill in place; promote proposals separately after testing them.

## Rules
- A task or card cannot close unless `skill_gate(card_id)` is ok.
- Do not claim a step you did not do. Steps with a `check` are proven by the archive; the rest are attested and should be audited.
- Destructive, outward-facing (push, send, deploy, delete, spend) or secret-touching actions are never auto-run: stop and ask a human.
- No secrets in reports or proposals.

## Agents without MCP
Use the same archive through the CLI, run by the agent's shell or by the person relaying:
- `python skillctl.py search "<task>"`
- `python skillctl.py load <name> --card <card_id>` prints the card, checklist and `run_id`
- `python skillctl.py report <name> --run <run_id> --card <card_id> --steps s1,s2 --model <name>` with the final output on stdin
- `python skillctl.py gate <card_id>`

Relayed runs are attested, not proven: nothing verifies that the agent itself called `load`.
