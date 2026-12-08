# memoryledger skill

Use this skill for durable project decisions and lessons, freshness checks, task-scoped recall, supersession, short-lived handoffs, or the optional minimal `AGENTS.md` adapter.



Session runs are separate from durable memory. Ingestion stores sanitized evidence only; dreaming proposes candidates from untrusted events, and review remains explicit. See the [agent memory loop](../../docs/guides/agent-memory-loop.md).
The primary loop is `remember -> verify -> context/recall -> supersede`. Canonical Markdown records live under `.ledger/memoryledger/data/memories/`. Accepted status is separate from truth validity; stale or superseded claims are historical warnings, not current guidance.

Use `memoryledger --json context --task "..." --path ...` to retrieve bounded task context. Use `memoryledger agents adapter --print` to preview minimal instructions. Never edit generated `AGENTS.md` files directly; the adapter/export path protects manual targets.

Renderer-era `memory create`, `review`, `preview`, `build`, `export`, storage migrations, and `agents adopt` remain supported for compatibility. See [the skill](SKILL.md), the [product direction](../../docs/concepts/product-direction.md), and the [CLI reference](../../docs/reference/cli.md).
