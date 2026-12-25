# Plan: does a trim lose details that native compaction loses?

Written 2026-12-25 before any of these sessions ran.

**Decision it feeds.** Whether the lean restart (`CONTEXT_RECAP_RESTART=1` with file and test pointers) can become the default,
and what we may claim against Claude Code's own compaction.

**Known limit.** Shell and file tools are off here. In the first pilot they were on, and every setting scored 1.0 because the
agent saved the values to a file. This test measures what survives in the conversation and the session store, not what a
Claude Code user with a shell would lose. A win here alone supports only that narrow claim.

| Arm | Setting |
| --- | --- |
| `native` | Claude Code compaction, window 128,000, which compacts near 95K tokens |
| `current` | v0.14.0 defaults plus the count fix below |
| `lean` | the reviewed lean-restart build, restart on, other settings default, plus the count fix below |

**Tasks.** ContextBench kv-store R4000 and log-triage L1600, L6400 and L12800; 24 questions each. Seeds 48, 49 and 50, unused
in earlier runs. Seed 7 is for the smoke test and is not scored. Claude Haiku 5.5, one session per cell: 36 sessions.

**Score.** Share of the 24 questions answered correctly; a kv answer that only lacks its `#tag` counts. Also list-price cost,
requests, peak prompt and compactions or trims.

**Rules, per task and seed pairs.**
- `lean` keeps the recall advantage if its mean log score is at least 0.20 above `native` and the 95% bootstrap interval of the
  paired difference stays above 0. Disproved otherwise.
- `lean` does no harm if its mean over all 12 cells is no more than 0.05 below `current`.
- Both must hold, and `lean` must also pass the bug-fixing test, before it becomes the default.

**Smoke test.** One short session per arm must show a compaction, a trim and a restart respectively.

**Change after the smoke test, before any scored session.** On seed 7 (log-triage L3200) `native` scored 1 of 24 and v0.14.0
14 of 24. v0.14.0 got all 12 lookups and missed 10 of 12 counts by 1 to 4, because the store counted its own search and SQL
calls as log lines (PR #16). Both smarter-compact arms carry that fix, so it cannot favour one over the other.

**Second change before any scored session.** The lean note now also lists what the user said, word for word, asks for the next
action first, and has only a total cap of 6,000 characters. The rules above are unchanged.

**Third change before any lean session was scored.** The lean smoke session restarted twice and answered 24 of 24. Its note showed that
pasted logs crowd short messages out of the list of what the user said, so short messages now go first. `native` and `current` do not
use that list. Compactions, trims and restarts are now all counted as falls of 30% or more in prompt size.

**Limit to state with any result.** File and shell tools are off here, so `native` cannot open the transcript its summary points to. With them
on it can and does (bench/mixed smoke test). This test measures agents without such tools, not normal Claude Code use.

**Exclusions.** Only sessions ended by a login, network or rate-limit error; these are rerun once. A session that stops
answering or times out keeps its score.

**Budget.** About $13 at list price from earlier runs; stop at $25. A null result is published.

## Result (2026-12-25)

**Both rules passed.** `lean` and `current` answered 288 of 288 questions, `native` 14. On the log tasks `lean` is 0.94 above `native`
(95% interval 0.91 to 0.98). Mean cost a session: `native` $0.185, `current` $0.203, `lean` $0.228. No session was excluded or rerun.
