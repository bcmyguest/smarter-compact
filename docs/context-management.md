# How it works

Context management (smart compaction) keeps long coding-agent sessions under a token limit without a separate summary call. Every message goes into a local SQLite session store. At the limit, the agent writes a scratchpad, and the context restarts from the task, the scratchpad and the newest step. The agent searches the store when it needs an older detail back. If it writes no scratchpad, a [trim](context-store.md#trim) removes older turns instead.

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="media/smart-compaction-dark.gif" />
<img src="media/smart-compaction.gif" alt="Animation: the model context fills past trim_at_tokens while the session store saves every message; a compact-recap-restart instruction on the newest message asks for the scratchpad; the agent writes it in tool step 2; the context restarts from the system prompt and tools, the task, a restart note (the six-section scratchpad, the user's earlier messages, files read and written, tests run), the current user message and the newest step; the older turns stay in the store, and one turn-2 excerpt returns through smart_compact_search" width="720" />
</picture>
<br />
<sub>At the threshold the agent writes its scratchpad, the context restarts from it, and <code>smart_compact_search</code> pulls an older detail back.</sub>
</p>

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="media/context-management-1-dark.svg" />
<img src="media/context-management-1.svg" alt="Sequence diagram of the agent, the proxy or plugin, the context store and the model API: a request reaches trim_at_tokens; the proxy stores every message and sends the whole prompt with an instruction to write the scratchpad; the agent writes six sections with smart_compact_scratchpad; the next request restarts from the system prompt, task, scratchpad, user's words, files and tests, and newest step; the agent searches the store for older messages. With no scratchpad written, or no scratchpad tool, the trim runs instead and keeps recent turns" width="640" />
</picture>
</p>

Each request goes through these steps ([context proxy](context-proxy.md) has implementation detail):

| Step | When | Effect |
| --- | --- | --- |
| Tool-result compression | A tool result exceeds `compress_over_tokens` | First 40 and last 20 lines stay, behind a `smart_compact_get(id=...)` header; the full text goes to `blobs/<id>.txt` |
| Store | Every request | Each message goes into `sessions/<sid>.db` once, keyed by a chained fingerprint, with an `in_context` flag ([context store](context-store.md#session-database)) |
| Trim | The request reaches `trim_at_tokens`, or the user typed `/smarter-compact:compact` | Turns before the last real user turn, and the oldest tool exchanges of a long in-flight turn, leave the context and their rows get `in_context = 0`; a pointer naming `smart_compact_search` / `smart_compact_sql` replaces them. System prompt, tools, the first user turn, the reply before the last user turn, that turn and at least its last 3 tool exchanges stay verbatim, except that signed thinking leaves every kept assistant message but the latest ([why](context-store.md#trim)) |
| [Tool-result clearing and masking](clearing.md) (on by default) | Part of each trim | Every tool result but the 10 newest, and the results in the kept turns before the latest run, become a short placeholder; the calls stay, and each result stays in the store |
| [Lifecycle eviction](eviction.md) (off by default; `CONTEXT_EVICTION=1`, proxy) | Every 3 assistant steps, instead of the trim | Old tool results the rules mark unneeded (a file read or written again later, a command re-run, a result nothing later refers to) become the same placeholder; the threshold trim does not run, the agent's own compaction stays the overflow guard |
| [Scratchpad](scratchpad.md) (on by default; `CONTEXT_SCRATCHPAD=0` turns it off) | The prompt passes `CONTEXT_SCRATCHPAD_NUDGE_AT` of the threshold, then the next trim | One nudge, attached to the newest user or tool message ([note placement](context-store.md#note-placement)), asks the agent to create the pad once (objective, facts, changes, verification, dead ends, remaining plan) with `smart_compact_scratchpad` and to update it only on a big change; every trim note opens with the current pad (≤`CONTEXT_SCRATCHPAD_MAX_CHARS`, 6,000; 2,500 without the recap restart) in a `<compact-scratchpad>` block labelled possibly stale, and snapshots it |
| [Recap restart](#recap-restart) (on by default; `CONTEXT_RECAP_RESTART=0` turns it off) | The request reaches `trim_at_tokens`, instead of the trim keeping older turns | One instruction on the newest message: write the whole six-section scratchpad now; the next request after that write becomes system prompt + task + rendered pad + newest turn only, and one `recap_restart` event records the tokens before and after |
| Standing instruction | Every request | A constant system-prompt note tells the agent to call `smart_compact_search` before relying on content it cannot see |

The cut is **sticky**: later requests with the same history get the same rewrite byte for byte, so the prompt cache keeps hitting. A trim invalidates the cache once.

## Recap restart

Recap restart (on by default; `CONTEXT_RECAP_RESTART=0` turns it off) replaces what a threshold trim keeps: instead of holding the older turns, the session restarts from the agent's own recap, after NVIDIA's "You don't need long context" ([roadmap source 1](roadmap.md#sources)), which keeps short contexts through frequent compaction at little accuracy loss. The proxy makes no model call and summarizes nothing: the agent writes the recap.

- **From the first request:** a [notice](context-store.md#proxy-inserted-text) in the system prompt says that the user runs the session through smarter-compact, that it will send this request, and which tool to use. Without it, Haiku refused the request in a run where it followed a hook's output in the client's system message: "arrived inside a tool result, not from you".
- **At the threshold:** the request goes up untrimmed, and its newest message carries one instruction — write the whole [scratchpad](scratchpad.md) now, all six sections, as if starting fresh with only the task and the pad in view: every item still open or not proven, by name, what was checked and how, exact paths, commands and errors for the next step, and the next action. For anything unfinished it asks for the file path, the line number and the exact lines that matter; for each finished item, one short line; never long output. It asks for the write in the same step as the next tool calls when the agent can make several at once, whose results then stay in view. It opens by naming its sender, smarter-compact, and its reason, the size limit. It also says to keep the instruction itself out of the notes. The session records that a recap is due, and the prompt cache stays valid.
- **The next request after the pad is written:** once the thread itself has written the pad ([whose notes](#whose-notes)), the request becomes the system prompt, the first user message (the task), the rendered pad, and whatever the protocol needs to stay valid — the newest user message, or the open tool call and its result. User messages sent with or after the instruction stay with every step since; an earlier one the agent has not answered with a finished turn stays without the steps since. Client system messages from after the agent's first reply stay only up to `CONTEXT_SYSTEM_KEEP_TOKENS`, as in a trim. Nothing else from older turns. After the pad, the note lists [what the user said earlier](#the-users-words) and what the proxy recorded from the tool calls ([pointers](#restart-pointers)). The note ends by telling the agent to continue the task's open items. This is the cycle's one cache rewrite. One `recap_restart` event records the tokens before and after.
- **Wait and bound:** the untrimmed prompt waits at most 4 assistant steps and only below a bound: 115% of the threshold, at most 168,000 tokens (a 200K window less a 32K reply), and for a Haiku threshold under 100,000, at most 100,000 (its billing tier). Past either, the normal trim runs. The bound applies to model names containing `claude`; other models' windows are unknown, so they have no headroom.
- **No headroom:** a request that crosses the threshold already past the bound trims as usual, and the trim note carries the instruction. The restart then rewrites the cache a second time. If this thread has not written the pad one turn later (4 when the tool must be loaded first), the due mark clears and the trim stands. A request never loses the task.
- **Once per crossing:** after a restart the session trims or restarts again only when it crosses the threshold again; the restart uses the trim's per-family threshold.

Needs `CONTEXT_SCRATCHPAD` on (the default). A request that cannot reach the scratchpad tool, such as one without the MCP server or a small helper request, gets the plain trim, as with `CONTEXT_RECAP_RESTART=0`. The OpenCode 2 in-process trim mirrors all of it. The pad's default cap is 6,000 characters here instead of 2,500, and a value set in `CONTEXT_SCRATCHPAD_MAX_CHARS` wins. Only the total counts: the [section caps](scratchpad.md#tool) are off. With `CONTEXT_EVICTION=1`, which replaces the restart in the proxy for Anthropic requests, the default stays 2,500 everywhere.

### Whose notes

A session has one pad file, and Claude Code sends the same session ID for the main agent and its sub-agents, so another thread can write the pad while a restart is due. A thread restarts only on notes it wrote itself. Each successful write returns `rev`, a short hash of the pad it left, and `base`, the hash of the pad it edited when any of that text remains. The restart needs a write in the thread's own messages after the instruction, whose `rev` matches the pad now on disk, and every edit before it must build on this thread's own text. Otherwise the wait and the ordinary trim apply, as when no pad was written: another thread overwrote or edited the pad, this thread edited another's notes, or an MCP server from before this check returned no `rev`. A thread whose client dropped its earlier pad calls, by its own compaction for example, needs a write that replaces the whole pad. The note of a restart is stored when it is built, so later writes to the pad do not change it. A trim note still shows the session's one pad to every thread.

### The user's words

Under "What the user said earlier, word for word (still applies unless they changed it):" the note lists the user's messages, oldest first, one line each. It leaves out the task and the messages still in view, and text no user wrote: tool results, system reminders, and the hook feedback, interrupt, task-notification, command-output, other-session, teammate, channel (`<channel source=`), `environment_context`, `turn_aborted` and `subagent_notification` texts, Codex's `# AGENTS.md instructions` block and compaction summary (`Another language model started to solve this problem`), the VS Code extension's `<ide_selection>` and `<ide_opened_file>`, skill files (`Base directory for this skill: `, Codex's `<skill>`) and the line `Tool loaded.` that clients send in the user role. An image or file shows as its type, such as `[image]`. Claude Code wraps a message sent while the agent works in a `<system-reminder>` that starts "The user sent a new message while you were working:"; the note lists that message without the wrapper, and a recent one stays in view like any other user message. Every other reminder is left out. Hook and tool text can contain reminder tags, so two rules decide, for each text part, what counts as the user's words. A part that is exactly one such wrapper, with no other reminder tag inside, gives the message. Of any other part, only the text before its first reminder tag is listed. Tags match in any letter case, with attributes or inner spaces. A message with text after a closing tag or after an opening tag that no closing tag follows, or a mid-turn message that fails the first rule, is not lost silently: it counts in the "Messages left out" line. The wording is that of Claude Code 2.1.229 to 2.1.353; a message Claude Code folds into the text of a tool result is not listed, because tool output could imitate it. The reason typed when rejecting a tool call and the answers to a question tool (`AskUserQuestion`, OpenCode's `question`) arrive as tool results too: each counts in the "Messages left out" line, whose search then covers every role.

The list takes at most 2,000 characters, apart from the pointers' 2,000. Over that, messages of at most 300 characters are placed first and whole, because instructions are short and pastes long. The longer ones share what is left: the longest are shortened first, and each keeps its start and end, at least 60 characters with the mark at the cut. The mark says how much is missing and who removed it, so the agent does not take the shortened copy for what the user sent: `[… 3,912 characters cut by this note, not by the user: search for them before you answer from this message …]`. When messages are cut to under 300 characters the mark is `[… 2,140 cut …]`, and the last line explains it once. Counts are of the text on one line. The task itself is never shortened. When a group does not fit, its newest and oldest messages stay and its middle ones are left out. The list keeps the order in which the messages were said; one line, where the first message is missing, says how many are left out. When only text after a reminder tag was left out, that line closes the list. That line, or the last one when nothing is missing, gives the `smart_compact_search` call that finds the full text. Line breaks become spaces, and `<` or `[` is treated as in the pointers. The list is built once, at the restart, from the full history the client sends, with the text [`smart_compact_forget`](context-store.md#forget) removed left out.

### Restart pointers

The list is recorded with `CONTEXT_LEDGER` on or off and takes at most 2,000 characters, newest first. It shows recorded evidence, not a verdict: the proxy does not judge whether a shell command ran or a test passed. It starts from the parser behind the [ledger](clearing.md) and reads more shell commands than the ledger does:

- **Files written:** paths of edits made by the client's edit, write and patch tools, unless the result is an error or a refusal. Without the client's error flag, an error is a result that starts with a nonzero exit or a known message, such as `apply_patch verification failed`.
- **Files named in shell writes (may not have run):** the newest 5 paths that shell commands name as write targets, whatever the result says. A call stopped while it ran counts here; a refused one does not. A relative path after a `cd` the parser cannot follow carries ` (directory unknown)`.
- **Latest test results:** each test command with what the call printed, such as `` `npm test; pytest -q`: printed "5 passed in 1s" ``. The command is shown without its `cd`s and error redirections; a pipe into a filter such as `tail` or `grep` stays visible, because it can hide failures, and `…` stands for the call's other commands. Several test commands in one call share its output. The quotes are the lines that known test runners print as summaries, at most 3, newest last, 80 characters each. Of more, those that name failures come first, then the newest, and the line says how many there were: `(3 of 12 summary lines)`. Without one it says `printed no summary line this list recognizes`: the runner prints another format, or the client cut the output. `exit 1` follows when the client recorded that nonzero exit at the start of the result (Claude Code or Codex), and `ended in an error` when it only set its error flag. `files edited since` means that an edit tool wrote after the run; `files may have been edited since`, that only shell commands named writes since, or that a command the line hides behind `…` names one and may have run after a test. A later run of the same command replaces the earlier one, also under another filter. ` (in DIR)` follows when the same command ran in several directories, and ` (directory unknown)` when the command changed directory in a way the parser cannot follow, such as `cd "$PKG"`; such a run never replaces a run in a known directory.
- **Files read:** up to 6 line ranges a file; `edited since` marks a range whose line numbers may have moved, and `may have been edited since` one that only a shell write names. `searched` is a `grep -n` over the file, and `part` or `part of lines 5-90` a read whose output went through a pipe or holds a sign that the client cut it, such as `truncated`.

In a shell command it finds `cat`, `sed -n`, `head`, `tail` and `grep -n` reads that `&&`, `;` or line breaks join, or that open a pipe, and resolves relative paths against a leading `cd DIR`. It leaves out what it would have to guess: paths with variables or globs, reads after `||`, reads after `&&` when a later `;`, `&`, `||` or line break hides whether they ran, relative paths after any other `cd`, output or errors sent to a file or `/dev/null` (a missing file would look read), and commands with loops, conditions, subshells or substitutions. A relative path without a `cd` in the same command is listed as written.

A call that was refused leaves nothing in the list: its result starts with a refusal, permission, hook or interrupt text of Claude Code 2.1.229 to 2.1.353, Codex 0.173.0 or OpenCode 2.2.5.

It opens with the `smart_compact_search` call that finds the full text, and says what `…` stands for. It is built once, at the restart, and stored with the note, so later requests repeat the same bytes and the prompt cache holds. Paths and commands are cut to 160 characters on one line, and a `<` or `[` that could open a tag or a smarter-compact marker becomes `‹`.

## Stalled sessions

An agent can loop: a trim removes a file, the agent reads it again, and that read causes the next trim ([Self-Induced Livelock](https://arxiv.org/abs/2612.29384)). Each trim therefore compares the tool results added since the previous trim with every earlier result.

- **The count:** a trim whose added results all repeat earlier ones raises the count by one. A new result, a user message, a rewind or the agent's own compaction resets it to 0. `/compact` and cold trims never raise it.
- **New results:** a result is new when its text is new, or when it is the first successful run of an exact call (tool name and arguments) that can change state: a file edit, or a shell command outside the read-only list. So different edits that all print `ok` count as progress; the same edit again, a failed edit with a known error, and another read of known text do not. The read-only list is short: a re-read through a different command it does not cover (`awk`, `cd dir && cat file`, `2>/dev/null`) counts as new. Tools the ledger does not know, such as MCP tools, count by text alone.
- **Injected messages:** a user message the client injects counts as a user turn and resets the count, unless it holds only `<system-reminder>` text.
- **The warning:** at `CONTEXT_STALL_TRIMS` (default 3, `0` off) the trim note tells the agent to stop re-reading, to fetch old results with `smart_compact_search`, to make the next change, or to tell the user what blocks it. The note keeps the same bytes until the next trim.
- **The stop:** at `CONTEXT_STALL_STOP` (default `0`, never) the proxy answers HTTP 400, naming the setting, and refuses every retry until the user sends a new message. The count then starts again at the next trim. A subagent stops alone. OpenCode 2 and Pi trim in-process and only warn: we found no documented way for their context hook to refuse a request.

Each warning writes a `stall` [event](context-store.md#events), each stop a `stall_stop` event.

## Benchmarks

ContextBench quality, time, cost and prompt-cache results: [Benchmarks](benchmarks.md).

## When to use it

| Turn it on when | Leave it off when |
| --- | --- |
| Sessions grow past `trim_at_tokens` (default 125k estimated tokens, 95k for Haiku) | Sessions stay under the limit |
| You want trimmed turns searchable, not summarized away | You cannot run `litellm` on the host (Claude, OpenCode 1, Codex point at the proxy) |
| You use Claude Code, Codex, OpenCode 2, or Pi | You only need MCP search hooks on Cursor or Copilot (no automatic trim) |

## Turn it on

```sh
smarter-compact enable claude    # or codex, opencode (OpenCode 1)
```

The plugin **starts the LiteLLM proxy in the background** when an agent is pointed at it. OpenCode 2 trims in-process: `opencode plugin smarter-compact` — no proxy URL.

Force a trim in session: `/smarter-compact:compact` (or agent equivalent).

Status: `smarter-compact status` or MCP `context_status`.

## Agent support

Which agents trim on the wire, which trim in-process, and which get search tools only: [Agents](agents.md).

## MCP tools

| Tool | Purpose |
| --- | --- |
| `smart_compact_search` | FTS / hybrid search over trimmed session rows |
| `smart_compact_sql` | Read-only SQL on one session database |
| `smart_compact_get` | Text of a compressed tool result by blob id, `BLOB_PAGE_CHARS` (12,000) per call; returned as one header line (`[smart_compact_get id=…: characters 0-12000 of N; next page: offset=12000]`) then the raw text, not JSON; `offset` pages, `max_chars` (≤100,000) asks for more at once |
| `context_status` | Trims, fail-opens, writer versions, usage summary |
| `smart_compact_scratchpad` | Unless `CONTEXT_SCRATCHPAD=0`: `view`, `update`, `create`, `str_replace`, `insert` on the session's six-section pad, capped at `CONTEXT_SCRATCHPAD_MAX_CHARS` (6,000; 2,500 without the recap restart) characters |

Wire format and SQL rules: [context store](context-store.md).

## Configuration

Every setting, its default and the component that reads it: [configuration reference](configuration.md#trim).

## More

- [Tool-result clearing and masking](clearing.md) — what a trim replaces instead of deleting turns
- [Lifecycle eviction](eviction.md) — rule-based eviction every batch, instead of the threshold trim
- [Scratchpad](scratchpad.md) — the agent's notes, shown in every trim note
- [Context proxy](context-proxy.md) — LiteLLM rewrite pipeline
- [Context store](context-store.md) — schema, trim rules, search tools
- [OpenCode](opencode.md) — plugin install
- [Configuration](configuration.md) — every setting and default
- [Context research](context-research.md) — related work, run notes, and benchmark method
