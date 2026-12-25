# Agents

Smart compaction needs something that **sees and rewrites the model request** before it is sent: a proxy or an in-process hook. Agents with neither get search tools only.

| Tier | Agents | How |
| --- | --- | --- |
| **Full trim (proxy)** | Claude Code, Codex, OpenCode 1 | `smarter-compact enable` points the CLI at the loopback LiteLLM proxy; every turn is stored and at the token threshold older turns drop off the wire, by default through a [recap restart](context-management.md#recap-restart) (`CONTEXT_RECAP_RESTART=0` turns it off) ([context proxy](context-proxy.md)). |
| **Full trim (in-process)** | OpenCode 2, Pi | JS port of the trim core in the agent's **`context` hook**, with the recap restart (OpenCode 2 only: Pi never gets the scratchpad tool), prose strip, observation masking and the progress note. No proxy URL. |
| **Search only** | Cursor Agent, Copilot CLI | MCP tools and session hooks; the model context is not trimmed. |
| **Pad across compaction (hooks only)** | Claude Code, Codex | No proxy. `smarter-compact hooks install` re-injects the scratchpad after the agent's own compaction; search stays on MCP. |

| Agent | On-wire trim | How | Setup |
| --- | --- | --- | --- |
| Claude Code | yes | Loopback proxy via `smarter-compact enable claude` | [Quick start](quick-start.md#claude-code) |
| Codex | yes | `model_provider = "smarter-compact"` + LiteLLM Codex pass-through | [Quick start](quick-start.md#codex) |
| OpenCode 2 | yes | Native `context` hook in this package | [OpenCode](opencode.md#opencode-2) |
| OpenCode 1 | yes | Proxy via `smarter-compact enable opencode` | [OpenCode](opencode.md#opencode-1) |
| Pi | yes | Pi extension → `context` hook ([pi.dev docs](https://pi.dev/docs/latest/extensions#context)) | [Quick start](quick-start.md#pi) |
| Cursor Agent | no | MCP + hooks only | `smarter-compact install cursor`, reload Cursor, enable the local plugin |
| Copilot CLI | no | MCP + hooks only; no proxy base URL | `smarter-compact plugins add copilot` |

**Pi / OpenCode 2** use the same `trimContext` path as the proxy. **Cursor / Copilot** register sessions and expose the `smart_compact_*` search tools but do not shrink the model context; `enable -g` does not install Cursor unless you set `SMARTER_COMPACT_INSTALL_CURSOR=1`.

Claude Code keeps its own auto-compact as a safety net if the proxy is down. `/context` in Claude Code counts the full local transcript, not the trimmed request the proxy sends, so it can read higher than API usage.

## Hook-only tier

`smarter-compact hooks install [claude|codex]` writes pad hooks into the agent's own config (`~/.claude/settings.json`, `~/.codex/hooks.json`) — no proxy, no LiteLLM, and Claude Code Remote Control keeps working:

- `SessionStart` with matcher `compact` returns the session's rendered scratchpad as `additionalContext`; Claude Code and Codex both deliver it to the model after a compaction.
- `PreCompact` (Claude Code only) prints the pad as the compaction summary's instructions, so the summary keeps its facts. Codex's `PreCompact` ignores hook stdout ([Codex hooks](https://learn.chatgpt.com/docs/hooks.md)), so Codex gets the pad return without the summary instructions.

What this tier loses against the proxy: the trim itself, tool-result compression, the recall pointers, the recap restart and the scratchpad nudge. `smarter-compact hooks uninstall` removes the entries; Codex still requires hook trust (`/hooks`).
