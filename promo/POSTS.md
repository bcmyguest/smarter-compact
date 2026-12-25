# Reddit launch: r/ClaudeAI

A draft for one post in one subreddit. Assets are in `promo/out/` (rebuild with `promo/build.sh`).

**Before posting:** run `npm view smarter-compact version`. The numbers below are for 0.15.0, which npm served on 2026-12-25. If a newer version changed the restart, check [the benchmarks page](../docs/benchmarks.md) first.

## What to upload

Post **`terminal-demo.mp4`** as a native video. It opens with a 6-second diagram of the context restarting from the agent's scratchpad. Then it shows a Claude Code session: three prompts, the scratchpad and restart when the context crosses 100k (102k to 29k tokens), and a question about logs that already left the context, answered with `smart_compact_sql` and `smart_compact_get`. It ends on the results table. The session is an illustration; the restart's size is from a real one. Reddit autoplays MP4 in the feed; a GIF gets re-encoded and looks worse.

Put the body below in the post. Then add `card-results-2400x1350.png` (the same table as a picture) as your first comment.

Keep `smarter-compact-demo.mp4` (the diagram and the table, no terminal) for X and LinkedIn later.

## Posting

- Use the project/showcase flair and check r/ClaudeAI's self-promotion rules on the day.
- Post on a weekday morning, US time.
- Stay around for the first two hours and answer every question.

## Title options

- **I made a Claude Code plugin that restarts the context from the agent's own notes and keeps the old turns searchable**
- **My compaction plugin got 288 of 288 recall questions right. Claude Code's own got 89 or 14, depending on the window (Haiku 5.5, no file tools)**
- **I tested my compaction plugin against Claude Code's own. It remembers more, but it isn't always cheaper**

## Body

> I kept losing details when Claude Code compacted a long session, so I built a plugin for it. It's called Smarter Compact.
>
> Every message gets saved to a SQLite file on your machine. When the context hits your token limit, the agent writes itself a scratchpad (what it found, what it changed, what's left), and the context restarts from the task, that scratchpad and the latest step. If it needs something older, it searches the file.
>
> I compared it with Claude Code's own compaction on Haiku 5.5. Cost is per session, at list price:
>
> | | Recall questions (288), cost a session | Bug fixing (298 bugs), cost a session |
> | --- | --- | --- |
> | Smarter Compact 0.15.0 | 288 at $0.22 | 286 at $0.21 |
> | Claude Code, 250K window | 89 at $1.01 | 288 at $0.82 |
> | Claude Code, under 100K | 14 at $0.18 | 262 at $0.17 |
>
> Before you read too much into that:
>
> - In the recall test (ContextBench tasks) the agents had no file or shell tools. When they had them in a pilot, every setup got everything right, because an agent can just save things to a file.
> - Claude Code won some of these. Under 100K it was cheaper in both tests, and with 250K it fixed 2 more bugs.
> - One of the under-100K bug sessions quit early with 27 bugs open. Without that task the two are about even on bugs (250 for mine, 252 for Claude Code, of 261), and Claude Code is still a bit cheaper.
> - One of my bug sessions broke 2 tests that passed before. No Claude Code session in this comparison did.
> - I set both Claude Code windows for the test. By default it compacts Haiku 5.5 near 400K, which I didn't run on the recall test.
> - It's one model and one session per task, so a few bugs or cents could be luck.
>
> So if your work all lives in files, you may not notice much beyond the cost. It helps most when the details only exist in the conversation.
>
> It works with Claude Code, Codex, OpenCode and Pi. For Claude Code it runs a small local proxy, and it needs Node 24 plus Docker or uv:
>
> ```
> npm install -g smarter-compact
> smarter-compact plugins add claude
> smarter-compact enable claude
> ```
>
> Code, tables and how I tested: https://github.com/bcmyguest/smarter-compact
>
> If you try it and it breaks or doesn't help, tell me. That's useful too.

## Replies to have ready

- **"Isn't this just RAG over the transcript?"** The search part is close to that. The difference is what stays in the prompt: the task, the agent's own notes and the latest step. It can also run SQL over the old messages, so "how many timeouts" is a `count(*)`.
- **"Why not Claude Code's /compact?"** That swaps the history for a summary. Here the agent writes the notes itself, and the old messages stay on disk word for word, so it can look up what the notes missed. To be fair, when Claude Code has file or shell tools it can search its own saved transcript too, and it did in one of my trials.
- **"Is it cheaper?"** Than a 250K window, yes: $0.21 a session against $0.82 on bug fixing. Than Claude Code held under 100K, no: that was $0.17.
- **"Why 250K and not the default?"** I wanted it to compact during the test. Even so, 2 of the 12 recall sessions with the 250K window never filled up enough to compact; they gave 25 of its 89 right answers. The default is near 400K for Haiku 5.5. On the four bug-fixing tasks I ran with the default, it never compacted: it fixed 146 of 148 at $1.43 a session, and mine fixed 141 at $0.20.
- **"Does it slow things down?"** A bit on bug fixing: 8.8 minutes a session, against 7.0 with a 250K window and 7.8 under 100K. On the recall test it was 3.6 minutes against 4.3 and 3.9.
- **"What if the agent doesn't write the notes?"** Then the older turns get trimmed instead, with a note that says how to search for them.
- **"Does my data go anywhere new?"** The store is local and the plugin has no API key of its own. Your requests still go to your model provider, through a proxy on your machine.

## Numbers that are safe to say

- Recall (ContextBench tasks): 288 of 288 at $0.22 a session, against 89 at $1.01 (250K window) and 14 at $0.18 (under 100K). 12 sessions per setup. $0.22 is the mean per session, not the price of all 288 answers (about $2.68 in total). Always add: no file or shell tools.
- Bug fixing: 286 of 298 at $0.21 a session, against 288 at $0.82 (250K window) and 262 at $0.17 (under 100K). Eight sessions per setup. One Smarter Compact session broke 2 tests that passed before; no Claude Code session did.
- "75% less than a 250K window, for about as many bugs fixed" is for bug fixing only.
- Under 100K, always add that one session stopped early with 27 bugs open. On the other seven tasks: 250 against 252 of 261 bugs, $0.21 against $0.19.
- Always say Haiku 5.5, one session per task, and that 250K was set for the test.
- Say that Claude Code under 100K is cheaper in both tests, and that 250K fixed 2 more bugs.

Leave out the old average saving. It compared an earlier version with keeping everything, not with Claude Code's compaction.

Sources: [benchmarks](../docs/benchmarks.md), `bench/recall/results.tsv`, `bench/longrun/results.tsv`.

## Later: other channels

When Reddit has run, the same assets fit X (video plus the results card as a second image), LinkedIn (video), and Show HN. HN shows no images, so set `github-social-preview-1280x640.png` under GitHub → Settings → Social preview first.
