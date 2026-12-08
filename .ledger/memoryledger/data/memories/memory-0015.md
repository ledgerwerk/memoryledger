---
id: memory-0015
kind: decision
title: MemoryLedger vNext product contract
status: accepted
priority: 100
scope: repo
scope_path: ''
render_target: none
source: user
created_version: 7
modified_version: 21
tags: []
origin: ''
origin_hash: ''
section: ''
validity_status: active
anchors:
- kind: path
  path: MEMORYLEDGER_VNEXT_REASSESSMENT.md
  symbol: ''
  fingerprint: ''
  excerpt: ''
  line_start: null
  line_end: null
  ref: ''
relations:
  supersedes:
  - memory-0007
  - memory-0009
  - memory-0001
  contradicts: []
  refines: []
verified_at: ''
verified_against_commit: ''
evidence:
- kind: file
  title: Repository path MEMORYLEDGER_VNEXT_REASSESSMENT.md
  uri: MEMORYLEDGER_VNEXT_REASSESSMENT.md
  excerpt: ''
  content_hash: ''
  line_start: null
  line_end: null
  timestamp: ''
- kind: user_approval
  title: Explicit user decision
  uri: user-decision:MemoryLedger vNext product contract
  excerpt: User approved Taskledger plan v2 to implement the vNext product pivot.
  content_hash: ''
  line_start: null
  line_end: null
  timestamp: ''
- kind: user_approval
  title: Supersession decision
  uri: memory:memory-0015#supersedes-memory-0007
  excerpt: The vNext product decision replaces the renderer-era review and memory
    contract while retaining legacy compatibility.
  content_hash: ''
  line_start: null
  line_end: null
  timestamp: ''
- kind: user_approval
  title: Supersession decision
  uri: memory:memory-0015#supersedes-memory-0009
  excerpt: The vNext product decision replaces rendering as the product center; renderer-era
    commands remain compatibility behavior.
  content_hash: ''
  line_start: null
  line_end: null
  timestamp: ''
- kind: user_approval
  title: Supersession decision
  uri: memory:memory-0015#supersedes-memory-0001
  excerpt: The vNext product decision directly replaces the renderer-centric project
    contract; the earlier superseding record is archived as derivable.
  content_hash: ''
  line_start: null
  line_end: null
  timestamp: ''
---

MemoryLedger is a repository-local truth-maintenance and recall layer, not an AGENTS.md management system. Canonical Markdown records remain human-readable and Git-diffable. The primary loop is capture, verify, recall, and supersede. Review approval is separate from truth validity, and stale or superseded claims are not current guidance. AGENTS.md is an optional minimal adapter; renderer-era commands and data remain compatibility behavior.
