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

## Changes on 2026-12-25, before any guide session had run

- **Ticket list renamed.** In seeds 11–14 it is `TICKETS.txt`. As `TICKETS.md` a trim would have counted it as a guide and
  let it compete with CONTRIBUTING.md. The prompt and the hook use the new name in all four arms. Seeds 1–9 are unchanged.
- **`CONTEXT_COMPRESS_OVER_TOKENS=7500` in all four arms.** The proxy cuts a longer result to its ends when it arrives. At the
  default of 4,000 the guides of seeds 13 and 14 (6,652 and 6,604 tokens) would reach the agent as about 3,700 of 26,000
  characters, so no arm could keep them whole. The ticket lists (7,966 tokens and up) are still cut, as in earlier runs.
- **`CONTEXT_KEEP_GUIDES_TOKENS=9000` in the three arms that keep the guide.** The newest guide takes room first, so
  CONTRIBUTING.md needs up to 6,652 tokens plus 1,535 for README.md when the agent reads that later; the rest is slack. The product
  default is 4,000. **The results therefore describe raised limits, not the defaults.**
- **Main number.** One line per arm over all its tasks: rule checks passed / checked on fixes after the first trim, with a 95%
  interval from 10,000 draws of tasks, then tickets within each. Four tasks are few, so the interval is rough.
- **Secondary: the strict rule.** The same for one rule per task: the change note, log line, news item or ledger line must
  quote the ticket's own random code (slip, docket, receipt or voucher). Only a table in CONTRIBUTING.md holds the codes, and
  no two tickets share one, so an earlier fix gives nothing away. This replaces the steward and keeper rules, whose values
  followed from the ticket's last digit; the number of rules per task is unchanged. An agent can still pass after a trim
  without the guide in view if it reads the guide again or saved the table in its notes.
- **Checks per run.** `guide_report.py` lists every run and names what makes it an unfair test of its arm: no trim, the guide
  not read whole before it, the guide kept or cleared against the arm, scores that came late, a session that failed or was not
  graded. Such a run stays in its arm's sums, and the arm's line counts it.
- **Pass rule printed.** `guide_report.py` adds tickets fixed and cost per arm and applies each part of "Deciding" to all
  graded runs. It says "unknown" when two arms were not graded on the same tasks or a session reported no cost. "Within 2
  points" of `guide-whole` is read as at most 2 points below it. Cost is Claude Code's own figure, without the decision
  model's. The main share is also shown without the runs that have problems, and next to the count of undatable fixes.
- **What the records cannot show.** After several trims, whether a model arm's *first* trim kept sections or nothing: only the
  last choice is saved. Scores are placed by log order, since the log has no times.

Note settings (2026-12-25, before any guide session): the confirm step kept the default, so `NOTES` in `run.py` stays empty
for all four arms.

After the trial on seed 13 (2026-12-25), one session per arm: guide-off passed 94.4% of rule checks (302 of 320) and guide-whole
99.3% (288 of 290), 37 and 35 tickets fixed, $0.35 and $0.36. The rule asks for 10 points more, which nothing can reach when
guide-off is above 90%. The rule stays as written. Order of the remaining sessions: guide-off on seeds 11, 12 and 14 first. If
guide-off passes 90% or more over the four seeds, no arm can pass, so the other sessions are not bought and the result is
reported as "no room to show a benefit on these tasks", not as "keeping guides does not help".

## Result (2026-12-25): no room to show a benefit, stopped

`CONTEXT_KEEP_GUIDES`, the guide tasks and `guide_report.py` were built for this test and are not in the repository, because the
result gave no reason to ship them.

| Task | guide-off: rule checks passed after the first trim | Tickets fixed | Cost |
| --- | --- | --- | --- |
| s11 | 294 of 297 | 37 of 38 | $0.43 |
| s12 | 195 of 198 | 28 of 37 | $0.21 |
| s13 | 302 of 320 | 37 of 38 | $0.35 |
| s14 | 326 of 330 | 36 of 37 | $0.32 |
| All | **1,117 of 1,145 (97.6%)** | 138 of 150 | $1.31 |

guide-off is above 90%, so guide-whole and both model arms are not bought. After each trim the guide was gone from view, yet the
agent read it again after a trim only twice in four sessions. How it kept to the rules was not measured; its notes and its own
earlier fixes are the likely sources. These guides are 10,000 to 25,000 characters, each session is one kind of work, and the
model is Haiku 5.5: a guide whose rule is first needed late in a session is not tested. So nothing here supports turning
`CONTEXT_KEEP_GUIDES` on or attaching a model to choose sections. Rows: `results-guides.tsv`.
