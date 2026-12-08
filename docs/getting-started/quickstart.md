# Quickstart

MemoryLedger stores repository-local decisions and lessons that cannot be cheaply reconstructed from source. The vNext workflow is task-scoped recall over human-readable Markdown records.

## Initialize and capture

```bash
memoryledger init

memoryledger remember \
  --type lesson \
  --summary "Keep recall tied to the current task" \
  --scope repo \
  --source agent \
  --path memoryledger/retrieve.py \
  --admission not_cheaply_derivable \
  --admission future_use \
  --admission changes_future_action \
  --text "A durable lesson should change a future action."
```

Agent and external claims need at least three admission criteria and provenance. They start as candidates. Review and accept a candidate only after checking its evidence and with an authorized reason. A user decision can be accepted at capture only when the user explicitly made or approved it, using `--source user --reason "..."`.

## Verify and retrieve

```bash
memoryledger --json verify
memoryledger --json context \
  --task "Fix a retrieval regression" \
  --path memoryledger/retrieve.py \
  --budget-chars 2500
memoryledger --json recall \
  --query "retrieval regression" \
  --path memoryledger/retrieve.py \
  --max-items 5 \
  --budget-chars 2000 \
  --explain-score
```

Verification and recall are read-only. `verify` reports stale anchors and relation inconsistencies; a nonzero result can indicate findings. `context` returns bounded current claims and separates stale or superseded claims into warnings. Global JSON mode appears before the command.

## Replace or hand off

After creating and reviewing a replacement, record the relation explicitly:

```bash
memoryledger supersede memory-0001 \
  --by memory-0002 \
  --reason "The accepted decision replaces the earlier constraint."
```

For short-lived task state, use a handoff. It remains separate from durable memory and is not promoted automatically:

```bash
cat <<'EOF' | memoryledger handoff create --task "Fix retrieval regression" --stdin
## Next action

Run the focused retrieval test and inspect the ranking explanation.
EOF
memoryledger handoff show
memoryledger handoff close handoff-0001
```

## Optional agent instructions

Preview or safely export the minimal `AGENTS.md` adapter:

```bash
memoryledger agents adapter --print
memoryledger agents adapter --output AGENTS.md
```

The adapter points agents to task-scoped memory. It does not publish memory records and refuses to overwrite a manual target. Never edit generated files directly.

Renderer-era `memory create`, `review`, `preview`, `build`, and `export` remain supported for compatibility. See [Product direction](../concepts/product-direction.md) for the roadmap and archive criteria.
