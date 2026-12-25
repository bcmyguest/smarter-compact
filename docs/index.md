# Smarter Compact

**Context management (smart compaction) for coding agents.** Long sessions keep small, cached prompts. Every message goes into a local SQLite session store. At your token limit, the agent writes a scratchpad: what it found, what it changed, what is left. The context then restarts from the task, the scratchpad and the newest step. Older turns stay in the store.

<p align="center">
<video src="media/smarter-compact-demo.mp4" poster="media/smarter-compact-demo-poster.png" width="720" autoplay loop muted playsinline controls aria-label="How it works: the prompt fills to the token limit, the agent writes a scratchpad, the context restarts from it, turns 1–7 move to the session store, and a search pulls a line back. Then a Claude Code session: the context passes its 100k limit, Smarter Compact asks for the scratchpad, the agent writes it, and the context restarts, 102k to 29k tokens, with 60 messages moved out. The agent later answers from the older logs with smart_compact_sql and smart_compact_get (illustrative session, restart size from a real one). Then a results table: 288 of 288 recall questions right at $0.22 a session for Smarter Compact, against 89 at $1.01 for Claude Code with a 250K window and 14 at $0.18 held under 100K (no file or shell tools); bug fixing, of 298: 286 at $0.21 a session, 288 at $0.82 and 262 at $0.17.">
<img src="media/smarter-compact-demo.gif" alt="Smarter Compact in a Claude Code session: the agent writes its scratchpad and the context restarts from it (illustrative)" width="720" />
</video>
</p>

On ContextBench tasks with Haiku 5.5 it answered **288 of 288** questions about earlier details. Claude Code's own compaction answered 89 with a 250K window, at 4.5 times the cost. Agents had no file or shell tools there, and 250K is a test setting, not Claude Code's default. [Results and limits](benchmarks.md).

The agent searches the store with `smart_compact_search`, `smart_compact_sql`, and `smart_compact_get` when it needs a detail back. The cut stays put on later requests, so the prompt cache keeps hitting.

**Learn more**

| | |
| --- | --- |
| [Quick start](quick-start.md) | Install and set up for Claude Code, Codex, Pi, or OpenCode |
| [Agents](agents.md) | Proxy trim, in-process trim, or search only, per agent |
| [How it works](context-management.md) | How trimming works, MCP tools |
| [Benchmarks](benchmarks.md) | **ContextBench results**: quality, time, cost, prompt cache |
| [Small decision models](decision-models.md) | Which ones can pick what an agent needs: test results |
| [Context research](context-research.md) | Related work, design evidence, strict runs through Run E |
| [Context proxy](context-proxy.md) | LiteLLM proxy, **proxy port**, token estimate |
| [Context store](context-store.md) | File layout, schema, trim rules, search and SQL |
| [OpenCode](opencode.md) | Plugin install |
| [Configuration](configuration.md) | Every setting, its default, and the component that reads it |
