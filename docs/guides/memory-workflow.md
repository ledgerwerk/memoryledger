# Memory workflow

The vNext workflow is:

```text
remember -> verify -> context/recall -> supersede
```

Canonical state is Markdown with YAML front matter under `.ledger/memoryledger/data/memories/`. Read operations are deterministic and do not update access timestamps or other canonical state.

## Capture a durable claim

Use `remember` for decisions, constraints, lessons, and other non-derivable project knowledge. Provide a concrete scope and provenance. Source-dependent claims should use `--path PATH` or `--symbol PATH::QUALIFIED_SYMBOL` so verification can detect missing or changed sources.

```bash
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

Agent and external claims need at least three distinct admission criteria plus provenance and start as candidates. Valid criteria are `not_cheaply_derivable`, `future_use`, `concrete_scope`, `evidence`, `invalidation_condition`, and `changes_future_action`. Review a candidate before accepting it. User-sourced decisions require an explicit `--reason`; do not infer user approval.

## Verify and recall

`verify` checks freshness anchors and relation consistency without changing the records. Missing paths or symbols are stale; changed evidence may need review. A nonzero exit can mean findings were reported.

```bash
memoryledger --json verify
memoryledger --json recall \
  --query "storage migration" \
  --path memoryledger/storage.py \
  --max-items 5 \
  --budget-chars 2000 \
  --explain-score
memoryledger --json context \
  --task "Fix a storage migration regression" \
  --path memoryledger/storage.py \
  --budget-chars 2500
```

Recall ranks active, accepted claims deterministically and supports item and character limits. Context is a view over recall. It separates stale, needs-review, and superseded claims into warnings instead of presenting them as current guidance. Global JSON mode goes before the command.

## Supersede

When an accepted active claim is replaced, preserve its historical content and record an explicit relation:

```bash
memoryledger supersede memory-0001 \
  --by memory-0002 \
  --reason "The accepted decision replaces the earlier constraint."
```

The replacement must be accepted and active. Superseded records no longer compete as current truth.

## Handoff

Handoffs are short-lived task state stored separately from durable memories. They do not automatically become decisions or lessons.

```bash
cat <<'EOF' | memoryledger handoff create --task "Fix a storage migration regression" --stdin
## Current state

The failing path is the existing manifest discovery branch.

## Next action

Run the focused migration test and inspect the plan output.
EOF
memoryledger handoff show
memoryledger handoff close handoff-0001
```

## Optional AGENTS adapter

Use `memoryledger agents adapter --print` for a read-only preview or `memoryledger agents adapter --output AGENTS.md` to export the minimal pointer to task-scoped recall. The adapter does not publish memory records. It is confined to the workspace and refuses to overwrite a manual file. Never edit generated output directly.

## Legacy compatibility

Renderer-era `memory create`, `review`, `preview`, `build`, `export`, storage migrations, and `agents adopt` remain supported for existing projects. Treat them as compatibility workflows, not the primary product loop. The legacy renderer also excludes stale and superseded claims from current guidance. See [Product direction](../concepts/product-direction.md) for success measures, deferrals, and archive criteria.
