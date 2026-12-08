---
id: memory-0008
kind: rule
title: Guardrails
status: archived
priority: 100
scope: global
scope_path: ''
render_target: root_agents
source: cli
created_version: 3
modified_version: 14
tags: []
origin: ''
origin_hash: ''
section: ''
validity_status: active
anchors: []
relations:
  supersedes: []
  contradicts: []
  refines: []
verified_at: ''
verified_against_commit: ''
---

- Preserve rejection of empty content, secret-like values, unresolved placeholders, huge transcript-like content, invalid enum values, invalid scope paths, generated output without the marker, generated output containing raw run HTML references, and manual file overwrites during export.
