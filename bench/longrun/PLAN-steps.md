# Plan: fewer steps after the recap restart (2026-12-25)

Written before any session of this build ran. In [PLAN-lean.md](PLAN-lean.md) the restart cost 28% more than native compaction. Its requests
were cheaper ($0.0014 against $0.0017), but it made more of them. Over the seven tasks native finished:

| Per session | Native, 100K | Restart |
|---|---|---|
| Requests | 112 | 160 |
| Requests before the first compaction or restart | 29 | 41 |
| Edits before it | 6.3 | 6.4 |
| Requests with several tool calls | 25% | 14% |

**The change.** The system-prompt notice and the restart note now say that every step sends the whole context again, and ask for
independent tool calls in one step.

**The run.** The arm is `steps`: the build with that text, on the eight tasks of PLAN-lean, one session each. Native and `lean` sessions are reused.

**What counts.** It reaches native if it costs at most $0.186 a session (10% above native, PLAN-lean's rule) and fixes at most 9 tickets fewer than
native's 262. The text stays if `steps` costs less than `lean` ($0.215) and fixes at most 9 tickets fewer than its 284; otherwise it comes out.
Every session counts. One run; the text is not tuned on these tasks afterwards.

**Limits.** One session a task, so a difference of a few cents can be chance. Native could be given the same sentence in its own prompt; this run does not test that.

## Result

`steps` cost $0.198 a session, with 127 requests, and fixed 280 of 298. The text stays (below $0.215, 4 tickets fewer than `lean`). It does not reach native: $0.198 is above $0.186.

## Rerun on the version to be released (written before it ran)

The sessions above ran before the sub-agent fix. The same eight tasks (arm `release`) and the 12 recall sessions, seeds 48 to 50 (arm `steps2+restart`),
run once more on the merged code. These numbers replace the earlier ones for "this version" in the docs, whether better or worse. Every session counts;
the earlier rows stay in results.tsv.

**Outcome:** bug fixing 286 of 298 at $0.208 a session with 133 requests, 2 tests broken in one session; recall 288 of 288 at $0.223. Every reset in the
bug-fixing sessions was a restart.
