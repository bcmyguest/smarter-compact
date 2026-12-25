# Scratchpad

The scratchpad is a small notes file the agent keeps for its own task state. Every trim note shows it, so the goal, plan and key facts survive a trim even when the turns that held them leave the context. It is on by default; `CONTEXT_SCRATCHPAD=0` turns it off, set for both the proxy (or the OpenCode 2 plugin) and the MCP server.

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="media/scratchpad-dark.gif" />
<img src="media/scratchpad.gif" alt="Animation: the model context fills past trim_at_tokens; a compact-recap-restart instruction attaches to the newest tool step; the agent calls smart_compact_scratchpad create and fills six sections: objective, facts and decisions, changes, verification, dead ends, remaining plan; tool steps 1 to 3 leave the context, a restart note shows the scratchpad with the user's words, files and tests, the newest step stays, and a copy is saved as sid.1.md; at the next crossing the agent rewrites the scratchpad, the context restarts again and sid.2.md is saved" width="720" />
</picture>
<br />
<sub>At the threshold the agent writes its scratchpad and the context restarts from it; the file outlives each restart.</sub>
</p>

## Nudge

By default the [recap restart](context-management.md#recap-restart) asks for the pad at the threshold instead of this nudge, which runs with `CONTEXT_RECAP_RESTART=0`. When the estimated prompt passes `CONTEXT_SCRATCHPAD_NUDGE_AT` (default `0.75`) of the trim threshold, the proxy attaches one `<compact-scratchpad-nudge>` block to the newest user or tool-result item: system-role text after it when the client already sends mid-conversation system messages, else inline in `<system-reminder>` tags ([note placement](context-store.md#note-placement)). The text is fixed for a session and tool name and stays on that item, byte for byte, until the next trim, so the prompt cache misses once. It tells the agent to save its notes and keep working (the nudge is automatic, not a stopping point, and the user is not waiting for an update), to write them with `command="update"` — one field per section, an omitted field keeping its value — and to note for itself:

- `objective`: the goal and how it is checked
- `facts`: facts it would otherwise re-discover (paths, commands, values) and decisions and why
- `changes`: files it wrote (paths) and what each holds
- `verification`: what it ran and what passed or failed
- `dead_ends`: approaches that failed and why
- `remaining_plan`: its next steps

and to leave out logs, code and command output. If a pad exists, it asks for an update only when the goal, plan or a key fact changed. The nudge re-arms after each trim. A request that trims sends no nudge, so a single step that jumps past the threshold skips it for that cycle. Nor does a request that cannot reach the tool: the nudge needs `smart_compact_scratchpad` in the request's tools, or, when Claude Code defers MCP tools behind ToolSearch, named in its deferred-tool list.

`CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS=N` (default `0`, off) replaces that single nudge with one after every `N` estimated tokens of new conversation, counted from the last pad write or nudge, whichever is later. The text and placement are the same; each nudge stays on its item, byte for byte, until the next trim. A request that trims, or that carries or awaits the [recap restart](context-management.md#recap-restart) instruction, sends none. A [notice](context-store.md#proxy-inserted-text) in the system prompt announces these nudges from the first request on; the default single nudge has none.

With the recap restart on (the default; `CONTEXT_RECAP_RESTART=0` turns it off) the `CONTEXT_SCRATCHPAD_NUDGE_AT` nudge is off: the threshold instruction asks for the whole pad. The `CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS` nudges and the tool description then allow quoted code: the nudge asks for the file path, line number and exact lines of anything unfinished, written in the same step as other tool calls, and both rule out long output. Three sections also ask for more, in the threshold instruction, the nudge and the tool description:

- `objective`: the goal, how it is checked, and the user's rules and corrections
- `verification`: what you ran and what passed or failed; which changes are not run yet
- `remaining_plan`: what you were in the middle of and the exact next action first; then each open item with what you already know about it (the symptom, the suspected place)

## Tool

`smart_compact_scratchpad(session_id, command, ...)`, offered unless `CONTEXT_SCRATCHPAD=0`. The commands follow [Anthropic's memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool), with six section fields added:

| Command | Arguments | Effect |
| --- | --- | --- |
| `view` | none | The pad with numbered lines |
| `update` | any of the six section fields | Sets each section passed; an omitted one keeps its value, an empty string clears it |
| `create` | `file_text` or section fields | Replaces the whole pad |
| `str_replace` | `old_str`, `new_str` | Replaces `old_str`, which must occur exactly once |
| `insert` | `insert_line`, `insert_text` | Inserts after line `insert_line` (`0` = top) |

The pad holds six sections, the same names and order as ai-collab's session pad ([lib/pad.ts](https://github.com/bcmyguest/ai-collab/blob/main/lib/pad.ts)), so the two share one format (ai-collab's `plan` is `remaining_plan` here, and its runner-owned `constraints` section has no counterpart). Each section holds what the nudge lists, under its cap at the default total:

| Section | Holds | Cap |
| --- | --- | --- |
| `objective` | the goal and how it is checked | 300 |
| `facts` | facts and decisions you would otherwise re-discover | 600 |
| `changes` | files written and what each holds | 400 |
| `verification` | what was run and what passed or failed | 400 |
| `dead_ends` | approaches that failed and why | 300 |
| `remaining_plan` | the next steps | 350 |

The file is the sections rendered as markdown: `## Objective`, `## Facts and decisions`, `## Changes`, `## Verification`, `## Dead ends`, `## Remaining plan`, in that order, empty sections omitted, sections separated by a blank line. The total cap is 6,000 characters with the recap restart on (the default), and 2,500 with `CONTEXT_RECAP_RESTART=0` or `CONTEXT_EVICTION=1`. At 2,500, the section caps sum to 2,350, and the headings and blank lines add 104, so a pad full in every section fits. `CONTEXT_SCRATCHPAD_MAX_CHARS=N` (500 to 50,000) sets another total. At a total below 2,500 each section cap becomes `floor(cap × (N − 150) / 2350)`. At a total above 2,500, and at any total with the restart on, the sections have no caps of their own, so one may use the room the others leave, and the tool description says so. The MCP server and the proxy (or plugin) each read these variables from their own environment, so set them for both. With the restart on, the proxy also records its cap in the session's trim state (`pad_cap`): a server or pad hook whose own cap is smaller uses the recorded one, without section caps, though the tool description still states the smaller number. With the restart off it records `pad_limit` instead, and a server whose own cap is larger takes no more than that, so a trim never cuts a pad the server accepted. An edit whose result would exceed a section cap or the total fails with the sizes and the caps, and leaves the file unchanged. Writes are atomic (temp file and rename). A successful write returns `rev`, the first 12 hex digits of the new pad's SHA-256, and `base`, that of the pad it edited, unless the write replaced it whole: the [recap restart](context-management.md#whose-notes) uses them to tell which thread wrote the pad.

Haiku often runs several sections into one field, tags included: `facts: "…</facts>\n<changes>…</changes>\n<verification>…"`, also with `<parameter name="changes">` and `</parameter>`. `create` and `update` separate them before any cap is checked. A field is cut only where the section open at that point closes (`</its name>` or `</parameter>`) and a different section opens on a later line, with only whitespace between; a closing tag that ends the field is dropped, unless a space comes before it. Any other tag stays as text. A section also passed as its own field keeps that text first, and text from the other field that it does not already hold follows on a new line. The result then carries a `note` naming the sections it separated.

The file is `<store root>/scratchpad/<sid>.md` ([context store](context-store.md#location)).

Free text still works and old pads lose nothing. `create`'s `file_text` stores the text as given; a pad with no `## ` headings reads as the `facts` section — facts is the catch-all bucket — and an unknown heading keeps its line and its lines, filed under facts (`## Unproven`, a section of earlier versions, is one). The next `update` re-renders the whole pad under the section headings.

## At a trim

The trim note opens with the pad, ahead of the recall instructions (shown inline, the whole note sits in one `<system-reminder>` wrapper; [note placement](context-store.md#note-placement)):

```text
Your scratchpad, kept across trims (possibly stale; update it if the goal, plan or a key fact changed):
<compact-scratchpad>
...pad text, at most CONTEXT_SCRATCHPAD_MAX_CHARS (6,000; 2,500 without the recap restart) characters...
</compact-scratchpad>
[smarter-compact: session ...] ...
```

The pad file stays in place, so a later trim shows it again even if the agent never rewrites it. Each trim also saves a copy as `<sid>.<n>.md` (`n` the next free integer), which keeps a record of what each trim carried. An empty or missing pad adds no block. The trim's `events` row records `scratchpad_chars`, the characters of pad the note carried (`NULL` with the flag off; [events](context-store.md#events)). Without the proxy, the [hook-only tier](agents.md#hook-only-tier) returns the pad to the model after the agent's own compaction.

## Observed use

Terminal-Bench 2.1, Claude Code with Haiku 5.5, trim at 95,000, eight long tasks; 34 trials with the scratchpad on, from the runs before the pad persisted across trims:

| Measure | Result |
| --- | --- |
| Trials that wrote a pad | 21 of 34 |
| Nudges answered with a write | 25 of 32 |
| Trims that carried a pad | 19 of 33 |
| Trims with no nudge first (one step jumped past the threshold) | 7 of 33 |
| Commands used | `create` only; never `view`, `str_replace` or `insert` |
| Pad size | 315–3,670 characters before the cap, 2,500 in those runs; median about 1,700 |
| Steps from write to trim | 1–13, median 4 |

No run so far shows a pass-rate gain from the pad's content: in the matched runs, trials passed with and without a pad in context. The run that made the scratchpad a default found the same pass rate at lower cost: [Terminal-Bench 2.1, scratchpad, RTK and native](context-research.md#terminal-bench-21-scratchpad-rtk-and-native-2026-11-07). Method and prior art: [context research](context-research.md#scratchpad-prior-art).
