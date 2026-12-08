---
id: memory-0005
kind: rule
title: Durable state invariants
status: accepted
priority: 100
scope: global
scope_path: ''
render_target: root_agents
source: cli
created_version: 2
modified_version: 20
tags: []
origin: ''
origin_hash: ''
section: ''
validity_status: stale
anchors:
- kind: path
  path: .memoryledger
  symbol: ''
  fingerprint: ''
  excerpt: ''
  line_start: null
  line_end: null
  ref: ''
relations:
  supersedes: []
  contradicts: []
  refines: []
verified_at: ''
verified_against_commit: ''
evidence:
- kind: file
  title: MemoryLedger vNext reassessment
  uri: MEMORYLEDGER_VNEXT_REASSESSMENT.md
  excerpt: memory-0005 references legacy .memoryledger paths that no longer exist.
  content_hash: ''
  line_start: null
  line_end: null
  timestamp: ''
---

- Treat `.memoryledger/` as durable project state.
- Each memory lives in `.memoryledger/memories/memory-NNNN/`.
- `memory.yaml`, `content.md`, `evidence.md`, and `versions/` are canonical memory records.
- Accepted memory must have evidence or a review reason.
- Candidate memory is not rendered by default.
- Rendered files must contain the generated marker.
- Manual files without the generated marker must not be overwritten by export.
- Scope paths must remain repo-relative and must not escape the workspace.
