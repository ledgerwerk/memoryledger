# Product direction

## Decision

MemoryLedger is a repository-local truth-maintenance and recall layer for durable project knowledge that cannot be cheaply reconstructed from the current source tree. Its value is preserving decisions, constraints, failed approaches, and other rationale with provenance, scope, and invalidation signals so a later agent can retrieve the relevant history without inheriting a transcript or stale instructions.

The primary loop is capture, verify, task-scoped recall, and supersession. Handoffs are short-lived working state, not durable decisions. Canonical records remain human-readable Markdown with YAML front matter and Git-diffable changes. Verification and context reads do not mutate canonical state.

The former renderer-centric product is legacy compatibility. Existing storage, commands, aliases, and safety protections remain available, but `AGENTS.md` generation is an optional adapter, not the source of truth or the product's success measure.

## Roadmap

1. Keep vNext records alongside existing storage, with review status distinct from truth validity and anchors for source-dependent claims.
2. Verify freshness and relations, then retrieve bounded, explainable context for real maintenance tasks.
3. Dogfood against MemoryLedger's own corpus. Detect obsolete `.memoryledger/` claims, supersede the renderer-centric contract, and archive derivable or instruction-only records.
4. Keep a minimal safe `AGENTS.md` adapter and renderer-era commands for compatibility while measuring whether recall changes work for the better.
5. Consider any renderer deprecation only after the vNext workflow proves useful. Do not remove compatibility behavior as part of this pivot.

## Success measures

Do not optimize for the number of stored memories. Evaluate the workflow qualitatively on real tasks using these signals:

- **Recall hit rate:** retrieved history changes the plan or appears in the reasoning for the resulting change.
- **Context precision:** returned claims are relevant to the task and scope.
- **Stale interception:** verification prevents obsolete guidance from reaching the agent or causing a wrong action.
- **Rediscovery avoided:** recall prevents repeating a known failed approach or rereading large historical material.
- **Memory survival and density:** useful claims remain active across source changes without accumulating many records per project area.

A useful context packet must tell a fresh agent something important that it would not reliably learn from source and tests in the first few minutes. The reassessment defines qualitative signals, not numeric targets; do not infer telemetry or usage tracking.

## Archive criteria

Archive MemoryLedger if continued dogfooding cannot demonstrate at least one of the following:

1. A retrieved historical decision changes a fresh agent's plan.
2. A stale-memory check prevents a wrong action.
3. A handoff lets a new session continue without rereading a long transcript.
4. A prior failed approach is surfaced before it is repeated.
5. Cross-harness repository memory is materially easier than maintaining equivalent ADRs or documentation manually.

Archive it as well if the only reliable usage remains `memoryledger export AGENTS.md`. A better `AGENTS.md` generator alone is not sufficient product value.

## Explicit deferrals

Do not add embeddings, a vector database, LLM extraction, preference-memory infrastructure, MCP or editor integrations, broad migration redesign, usage telemetry, or `last_accessed` writes before the recall thesis is proven. Keep renderer-era behavior and compatibility surfaces until that evidence exists.
