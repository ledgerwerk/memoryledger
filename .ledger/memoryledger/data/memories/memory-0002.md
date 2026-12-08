---
id: memory-0002
kind: semantic
title: Important code surfaces
status: archived
priority: 100
scope: global
scope_path: ''
render_target: root_agents
source: cli
created_version: 2
modified_version: 10
tags: []
origin: ''
origin_hash: ''
section: ''
validity_status: active
anchors: []
relations:
  supersedes:
  - memory-0001
  contradicts: []
  refines: []
verified_at: ''
verified_against_commit: ''
evidence:
- kind: user_approval
  title: Supersession decision
  uri: memory:memory-0002#supersedes-memory-0001
  excerpt: The project selected a new canonical identity.
  content_hash: ''
  line_start: null
  line_end: null
  timestamp: ''
---

Use the owning layer before editing:

- `memoryledger/cli.py`: Typer command tree, human output, JSON output, and error mapping
- `memoryledger/models.py`: dataclasses, allowed kinds, statuses, scopes, render targets, and render config defaults
- `memoryledger/storage.py`: config discovery, workspace initialization, durable record layout, IDs, status updates, and content versions
- `memoryledger/review.py`: review transition rules and acceptance validation
- `memoryledger/render.py`: root, linked, nested rendering, generated output validation, rendered writes, and export behavior
- `memoryledger/guardrails.py`: content, scope, generated text, and overwrite safety rules
- `memoryledger/intake.py`: import candidate extraction
- `memoryledger/errors.py`: public error type and codes
- `memoryledger/launcher.py`: console entrypoint
- `skills/memoryledger/SKILL.md`: external agent workflow contract
- `tests/`: CLI, storage, render, review, guardrail, import, nested agent, and skill contract tests
