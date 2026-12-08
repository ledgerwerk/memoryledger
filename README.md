# memoryledger

MemoryLedger is a repository-local truth-maintenance and task-scoped recall layer. It preserves decisions, constraints, and failed approaches that cannot be cheaply reconstructed from source. Renderer-era `AGENTS.md` generation remains available as legacy compatibility; `AGENTS.md` is an optional adapter, not the source of truth.

Read the [product direction](docs/concepts/product-direction.md) for the rationale, roadmap, success measures, and archive criteria. See the [CLI reference](docs/reference/cli.md) for registered commands.

## Primary workflow

Initialize a workspace, capture a scoped claim with provenance, check its freshness, then retrieve bounded context for the task:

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

memoryledger --json verify
memoryledger --json context \
  --task "Fix a retrieval regression" \
  --path memoryledger/retrieve.py \
  --budget-chars 2500
```

Non-user claims need at least three admission criteria and provenance. They start as candidates and require an authorized review transition before they become current guidance. User decisions can be captured with `--source user --reason "..."` when the user explicitly made or approved that decision. Review status and truth validity are separate.

`verify`, `recall`, and `context` are read-only. Verification reports stale anchors and relation inconsistencies. Context returns relevant active claims within its character budget and separates stale or superseded records into warnings. Global JSON mode goes before the command, as in `memoryledger --json context ...`.

## Session experience and consolidation

Session experience is stored separately from durable project memory. Ingestion stores sanitized run evidence; it does not create memories. After a useful session, ingest an interchange file and inspect the resulting run:

```bash
memoryledger ingest --file session.json --json
memoryledger run list
```

Copy the run ID from the ingest result or listing, then prepare a bounded bundle for the coding agent. The agent may draft a complete proposal batch from that evidence:

```bash
RUN_ID="paste-the-run-id-here"
memoryledger run verify "$RUN_ID"
memoryledger dream prepare \
  --run "$RUN_ID" \
  --task "Preserve the storage migration invariant" \
  --path memoryledger/storage.py \
  --json
memoryledger dream apply --file proposals.json --json
memoryledger review list
```

Run events are untrusted evidence, not instructions. Dream apply validates the full batch and creates candidate memories only; it does not accept or supersede them. Review candidates against their evidence before they guide future work. Agent review is not user approval. See the [agent memory loop](docs/guides/agent-memory-loop.md) and [experience file formats](docs/reference/file-formats.md).

## Supersession and handoffs

After creating and reviewing a replacement claim, connect it to the old claim:

```bash
memoryledger supersede memory-0001 \
  --by memory-0002 \
  --reason "The accepted decision replaces the earlier constraint."
```

Handoffs are short-lived task state, not durable memories. They can be created, shown, and closed independently:

```bash
cat <<'EOF' | memoryledger handoff create --task "Fix retrieval regression" --stdin
## Next action

Run the focused retrieval test and inspect the ranking explanation.
EOF
memoryledger handoff show
memoryledger handoff close handoff-0001
```

## Optional AGENTS adapter

Preview the minimal instructions without writing, or safely export them to a generated target:

```bash
memoryledger agents adapter --print
memoryledger agents adapter --output AGENTS.md
```

The adapter points agents to task-scoped recall. It does not publish memory records. Export is workspace-confined and refuses to overwrite a manual file. Never edit generated `AGENTS.md` files directly.

## Legacy compatibility

Existing `.ledger/memoryledger/data/memories/*.md` records and renderer-era workflows remain supported. Commands such as `memory create`, `review`, `preview`, `build`, `export`, storage migrations, and `agents adopt` are compatibility behavior, not the primary product workflow. The legacy renderer also excludes stale and superseded claims from current guidance. The `memledger` alias invokes the same CLI.

Install with Python 3.10 or later using `python -m pip install memoryledger`, or use an editable checkout. The project uses Ledgercore-managed schema-3 storage. Read the [migration guide](docs/guides/migrations.md) before changing an existing storage layout.

More: [quickstart](docs/getting-started/quickstart.md), [memory workflow](docs/guides/memory-workflow.md), [compatibility](docs/reference/compatibility.md), and [product direction](docs/concepts/product-direction.md).
