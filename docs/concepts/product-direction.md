# Product direction

## Decision

MemoryLedger is a repository-local truth-maintenance and recall layer for durable project knowledge that cannot be cheaply reconstructed from the current source tree. Its value is preserving decisions, constraints, failed approaches, and other rationale with provenance, scope, and invalidation signals so a later agent can retrieve the relevant history without inheriting a transcript or stale instructions.

The primary loop is capture, verify, task-scoped recall, and supersession. Handoffs are short-lived working state, not durable decisions. Canonical records remain human-readable Markdown with YAML front matter and Git-diffable changes. Verification and context reads do not mutate canonical state.


Persistent experience extends this loop without turning transcripts into guidance. MemoryLedger ingests sanitized, normalized session events as immutable run evidence. The coding agent uses bounded evidence bundles to propose memory changes, and dream-created records remain candidates until reviewed. MemoryLedger controls evidence validation, provenance, lifecycle, and retrieval while remaining provider-neutral, with no model or provider SDK runtime.

The former renderer-centric product is legacy compatibility. Existing storage, commands, aliases, and safety protections remain available, but `AGENTS.md` generation is an optional adapter, not the source of truth or the product's success measure.

## Roadmap

1. Keep vNext records alongside existing storage, with review status distinct from truth validity and anchors for source-dependent claims.
2. Store sanitized session history as immutable run and event evidence, separate from durable memory.
3. Let the coding agent use bounded evidence bundles to propose consolidation candidates; explicit review is required before they become current guidance.
4. Verify freshness and relations, then retrieve bounded, explainable context for real maintenance tasks.
5. Dogfood against MemoryLedger's own corpus. Keep the optional `AGENTS.md` adapter and renderer-era compatibility behavior while measuring whether recall improves work.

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

The earlier blanket deferral of LLM-assisted extraction is superseded narrowly: the coding agent may perform consolidation through bounded bundles and a structured proposal contract. MemoryLedger remains the deterministic evidence, validation, lifecycle, and retrieval system, with no model or provider SDK runtime.

Continue to defer embeddings, vector databases, preference-memory infrastructure, MCP or editor integrations, broad migration redesign, usage telemetry, and `last_accessed` writes until dogfooding proves the recall thesis. Also defer hosted services, daemons or dreaming schedulers, automatic acceptance or destructive edits, and raw full-transcript retention. Keep renderer-era behavior and compatibility surfaces until the evidence supports changing them.
