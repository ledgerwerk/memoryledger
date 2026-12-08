# Memory model

A memory is a curated claim or practice that can guide future work. Each record has a
stable identifier such as `memory-0001`, allocated from storage metadata rather
than timestamps. New durable captures use `decision`, `constraint`, and `lesson`;
existing `handoff` and renderer-era records remain readable for compatibility.
Scopes are `global`, `repo`, `directory`, `file`, `command`, `workflow`, and
`local`. Render targets are `root_agents`, `linked_doc`, `nested_agents`, and
`none`.

Records also carry a priority (default `100`), title, content, source, origin,
tags, and optional section. `created_version` and `modified_version` identify
the ledger versions that created and last changed the record. Version numbers
are deterministic ledger history references; timestamps are unsuitable as
identity or ordering keys. Git is the history for changes rather than a
per-record snapshot directory.

Memory content is Markdown with YAML front matter. A representative record is:

```markdown
---
id: memory-0001
kind: rule
title: Use plans
status: candidate
priority: 100
scope: repo
scope_path: ""
render_target: root_agents
source: cli
created_version: 1
modified_version: 1
tags: [workflow]
origin: ""
section: ""
evidence_refs: []
---

Always create and review a plan before implementation.
```

The storage serializer remains authoritative for exact field names and defaults.


## Experience and memory

Ingest stores sanitized session events as immutable run evidence. Ingestion does not
create memories. Run events are untrusted experience, kept separate from concise,
reusable project knowledge. They may support a claim through a run evidence
reference, but event text is not current guidance.

A durable memory can carry descriptive `applies_when` and `invalidates_when`
conditions. Dreaming proposes evidence-backed candidates from selected experience;
candidates remain outside normal recall and context until reviewed and accepted.
Only accepted, active, non-superseded memories become current guidance.

See [Evidence](evidence.md) for run references and [Agent-driven
dreaming](dreaming.md) for the trust boundary and consolidation workflow.
