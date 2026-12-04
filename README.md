# skill-gate

Make AI agents prove they followed a skill.

Agent skills (playbooks, checklists, `SKILL.md` files) are everywhere now, but nothing checks that an agent actually used one. `skill-gate` is a small, dependency-free MCP server and CLI that closes that gap:

1. The agent **loads** a skill. The server issues a `run_id` and records that the load happened.
2. The agent does the work and **reports** its output plus the checklist step ids it completed.
3. The server **verifies** the report and writes a **receipt**.
4. A **gate** (`skill_gate(card_id)`) answers one question: *does every skill run on this task have a passing, load-backed receipt?* Use it as the close condition for a task, card or PR.

It works with any MCP client (Claude Code, Codex, OpenCode, Hermes, ...) and has a CLI (`skillctl`) for agents that cannot speak MCP. Pure Python standard library, about 600 lines, no install step.

## What the gate does and does not prove

Be clear about this before you rely on it.

| Receipt status | Meaning |
|---|---|
| `proven` | The step has a `check` in `verify.json` and the submitted output passed it. |
| `attested` | The step has no check; the agent only *claimed* its id. Audit these. |
| `failed` | Check failed, or an unchecked step was not claimed. |

- The gate proves the skill was **loaded** (a run record exists), the skill file did **not change mid-run**, every checklist step was **proven or claimed**, and nothing was loaded but never reported.
- It does **not** prove the agent really did the work. A check runs against the text the agent submits. Write checks that are hard to satisfy without doing the work (regexes on real output, `file_exists` / `file_regex` on produced files), and treat attested steps as honor-system.
- Agent names and card ids are self-declared strings. This is an audit trail, not authentication.
- Receipts from relayed runs (a human pasting output through the CLI) are attested only.

## Quick start

Requires Python 3.10+. No dependencies.

```bash
git clone <this repo> && cd skill-gate
python test_receipts.py          # prints "ok"
python examples/walkthrough.py   # load -> fail -> pass -> gate, on the example skill
```

Point it at your skills with environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `SKILL_ARCHIVE` | `~/.claude/skills-library` | Folder of skills (one subfolder each, containing `SKILL.md`). |
| `SKILL_GATE_STATE` | `./state` next to the code | Where runs, receipts and the trust log are written. |
| `SKILL_GATE` | `warn` | Mode for `gate_decision()` (see below): `off`, `warn`, `enforce`. |
| `SKILL_GATE_UNVERIFIED` | `flag` | Skills without a `verify.json`: `flag` allows but reports them, `block` fails the gate. |

### As an MCP server

```bash
claude mcp add skill-gate -e SKILL_ARCHIVE=/path/to/skills -- python /path/to/skill-gate/mcp_server.py
```

Any other client: run `python mcp_server.py` as a stdio server. It exposes four tools: `skill_search`, `skill_load`, `skill_report`, `skill_gate`. Give your agents the rules in [PROTOCOL.md](PROTOCOL.md).

### As a CLI

```bash
python skillctl.py search "write release notes"
python skillctl.py load release-notes --card T1            # prints the card, checklist and run_id
echo "<final output>" | python skillctl.py report release-notes --run <run_id> --card T1 --steps reread
python skillctl.py gate T1
```

## Writing a skill

A skill is a folder under `SKILL_ARCHIVE`:

```
my-skill/
  SKILL.md      the playbook (optional frontmatter line: `triggers: a, b, c` improves search)
  verify.json   optional: output checks and the step checklist
  card.md       optional: short version for small models (falls back to a trimmed SKILL.md)
```

`verify.json`:

```json
{
  "checks": [{"type": "min_length", "n": 40}],
  "steps": [
    {"id": "changes", "text": "wrote a Changes section",
     "check": {"type": "regex", "pattern": "## Changes"}},
    {"id": "reread", "text": "re-read the notes against the diff"}
  ]
}
```

- A step **with** a `check` is proven by the server. A step **without** one is attested.
- `checks` are skill-level checks on the whole output.
- Check types: `regex`, `not_regex`, `contains`, `min_length`, `json_keys`, `json_len`, `file_exists`, `file_regex`. See the docstring in [skill_archive.py](skill_archive.py).
- A skill with no `verify.json` returns `needs_judge`: the output is queued in `state/pending-judge.jsonl` and the gate flags it as unverified.

See [examples/skills/release-notes](examples/skills/release-notes).

## Gate modes

`skill_gate(card_id)` (MCP) and `skillctl gate` return the raw result: `{ok, reasons, flags, receipts}`.

If you are wiring the gate into your own task board or CI, call `skill_archive.gate_decision(card_id, source)`. It adds a mode from `SKILL_GATE` and logs every decision to `state/gate.jsonl`:

- `warn` (default): never blocks, only logs. Run in this mode first and read the log.
- `enforce`: sets `block: true` when the gate is not ok. If the gate itself errors, it fails closed.
- `off`: skips the gate.

## Other behavior

- **Trust log.** Three passes in a row move a skill from `probation` to `trusted`. A fail resets the streak. Stored in `state/trust.json`.
- **Lessons.** When a report fails and then passes, the failure reasons are appended to the skill's `lessons.md` and shown on every later load. This writes into the skill folder.
- **Proposals.** An agent that invents a reusable method writes it to `<archive>/_proposed/<name>/` (`SKILL.md` + `verify.json`) and lists it in `created_skills`. Claiming a skill without storing it is a failure. Promotion out of `_proposed/` is deliberately manual.

## Security notes

- `verify.json` is trusted input from the skill author. `file_exists` and `file_regex` read paths it names, and its regexes run without a timeout. Do not load skills from sources you do not trust.
- `run_id` is sanitized to `[A-Za-z0-9_-]` because it becomes a filename.
- Do not put secrets in reports: outputs are written to the state directory.

## Tests

```bash
python test_receipts.py
```

Covers: loaded-but-unreported blocking, missing attested step, proven checks, stored versus stated proposals, missing load proof, and lenient versus blocking handling of unverified skills.

## License

MIT. See [LICENSE](LICENSE).
