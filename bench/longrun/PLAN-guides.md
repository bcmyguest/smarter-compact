# Plan: does keeping the project guide help, and does a small model help more?

Written 2026-12-25 before any of these sessions ran.

**Why.** A trim clears the README or CONTRIBUTING file the agent read at the start, and its rules with it. Offline, one
small decision model (Nemotron 3.5 Decision 8B) ranked guide sections well: 92% of the needed ones within 40% of the text.
Guides are small, so keeping the whole file without a model may do as well.

**Arms**, all on one build with the note settings chosen by PLAN-sizes.md:

| Name | After a trim |
| --- | --- |
| `guide-off` | today: the guide is cleared like any other result |
| `guide-whole` | `CONTEXT_KEEP_GUIDES=1`, no model |
| `guide-model` | the most accurate model that passed offline picks sections, up to 40% of the guide |
| `guide-fast` | the fastest model that passed offline, when it is a different one |

**Tasks.** Four new seeds (11–14) of the same kind of repair task, plus a CONTRIBUTING.md the prompt says to follow. It
holds rules a script can check on every fix, spread among sections that do not apply. Two guides are about 10,000
characters, the median of the real guides tested, and two about 25,000, near their maximum. The rules are not repeated in
the prompt, the tickets or the hook. The answer checks stay outside the sandbox.

**Measures.** Main: share of rule checks passed on fixes made after the first trim. Also: tickets fixed, cost, how often the
agent read the guide again, and time to a finished section score.

**Check first.** One session per arm must show a trim, the guide kept or cleared as its arm says, and, for a model arm,
scores that arrived before the first trim. Otherwise stop and fix.

**Deciding.** An arm helps if it passes at least 10 points more rule checks than `guide-off`, fixes no more than 2 fewer
tickets in total and costs at most 10% more. A model arm is worth recommending only if it beats `guide-whole` by 5 points,
or matches it within 2 points for at least 10% less cost. Otherwise the docs recommend no model. A null result is published.

**Limits.** One agent model, one kind of task, one session per arm and seed. The rules are made up for the test.
