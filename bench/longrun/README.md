# Long-run benchmark: does a trim make the agent read the same files again?

One session fixes up to 40 one-token bugs in eight large modules of [boltons](https://github.com/mahmoud/boltons). Tickets rotate over the modules, so the agent returns to files it read long before. A hook adds 1,500 characters after every tool call, as many real setups do; Claude Code sends that as a system message.

## Plan (written 2026-12-24, before the runs)

- **Agent:** Claude Code 2.1.353, `claude-haiku-5-5`, inside one OpenShell sandbox that can reach only `api.anthropic.com`. The answers and the original tests stay outside; `grade.py` scores in a container without network.
- **Arms:** `old` (v0.13.0), `new` (this branch), both at the Haiku defaults (trim at 95K, target 50K); `plain` (Claude Code alone, its own compaction at its default).
- **Tasks:** seeds 1, 2, 3, 5; seed 4 was the pilot and does not count. One run per arm and seed: 12 runs, 75 minutes at most each.
- **Main measure:** `again`, the source lines tools returned that the agent had already been shown in that session (`report.py`).
- **Also reported:** tickets fixed, tests newly broken, requests, trims, largest prompt, cost as Claude Code reports it.
- **Decision:** the fix stands if `new` has a lower `again` than `old` on at least 3 of 4 seeds and fixes on average no more than 2 tickets fewer. With four seeds this shows direction, not a precise size.
- A run that dies on a login, rate-limit or network error is repeated and named here. Every other run counts.

### Added later: native compaction under 100K

We added this arm after grading the first 12 runs, because no arm had tested Claude Code's own compaction. We wrote this plan while the runs were going, after seeing the first compactions fire and before grading any run.

- **Arm `native`:** Claude Code alone with `CLAUDE_CODE_AUTO_COMPACT_WINDOW=128000`. The first two compactions fired at 96K and 97K tokens, close to the 95K trims of the proxy arms.
- **Runs:** seeds 1, 2, 3 and 5, the same tasks, model, time limit and grading.
- **Comparison:** tickets fixed, repeated reading and cost, against `new` on the same seeds. We expect `native` to fix fewer tickets than `new`. Four runs can show a large gap only.

### Added later: a pad section for unproven items

Written before these runs. In the first 12 runs this branch missed one kind of ticket in every session: its check lacks its data table, so the agent writes its own check, passes it and drops the doubt. The `doubts` arm adds an `unproven` section to the scratchpad and a line that sends the agent back to it.

- **Arms:** `stop` (this branch plus the stalled-session warning) and `doubts` (the same plus the section). Nothing else differs.
- **Runs:** seeds 6, 7, 8 and 9, never used before; one run per arm and seed, same model, limits and grading.
- **Added before any of these runs was graded:** `native` on the same four seeds, as a reference. The decision below compares `doubts` with `stop` only.
- **Main measure:** tickets fixed over the four seeds. Also reported: `again`, cost, and whether the pad's section was used.
- **Decision:** claim better quality only if `doubts` fixes at least 4 more tickets in total and is lower on no seed by more than 1. If it fixes 2 or more fewer in total, drop it. Anything between is no measured difference.
- **Result:** dropped. `doubts` fixed 138 of 150 tickets and `stop` fixed 140 (seeds 6–9: 34, 36, 33, 35 against 33, 35, 36, 36), at $0.29 and $0.28 a session. The agent did use the section, in 41 of 59 pad writes.
- **`native` on the same seeds:** 36, 10, 36 and 38, or 120 of 150, at $0.14 a session. On seed 7 it stopped after one compaction with 27 tickets open. Without that seed it fixed 110 of 113 and `stop` fixed 105.
- A run that dies on a login, rate-limit or network error is repeated and named here.

## Results (2026-12-24)

The fix met the rule: less re-reading than v0.13.0 on 3 of 4 seeds, and 140 tickets fixed against 141. All 12 runs finished; none was repeated or left out. Rows are in [results.tsv](results.tsv).

| Setup | Tickets fixed | Lines shown again | Requests | Largest prompt | Minutes | Cost | Cost without the price step |
|---|---|---|---|---|---|---|---|
| No compaction (Claude Code alone) | 146 of 148 | 310 | 136 | 327,244 | 8.5 | $1.43 | $0.33 |
| Native compaction under 100K (added later) | 142 of 148 | 1,143 | 124 | 94,971 | 9.1 | $0.20 | $0.20 |
| v0.13.0 | 141 of 148 | 2,038 | 193 | 182,496 | 13.8 | $1.99 | $0.58 |
| This branch | 140 of 148 | 1,255 | 157 | 94,907 | 10.6 | $0.27 | $0.27 |

Tickets fixed is a total and the largest prompt a maximum; the rest are means of four runs. No run broke a test that passed before.

| Seed | Again: no compaction | Again: v0.13.0 | Again: this branch | Fixed (same order) |
|---|---|---|---|---|
| 1 | 371 | 2371 | 1003 | 37 / 36 / 36 |
| 2 | 314 | 1574 | 1132 | 36 / 33 / 33 |
| 3 | 319 | 1610 | 2044 | 37 / 36 / 36 |
| 5 | 234 | 2598 | 840 | 36 / 36 / 35 |

- **Re-reading fell but did not go away.** On seed 3 this branch re-read more than v0.13.0, and on every seed it re-read more than keeping the whole session in the prompt.
- **Keeping everything fixed the most tickets**, 146 of 148. Claude Code never compacted in that arm: its prompts peaked at 327K tokens, below its default compaction point, [near 400K for Haiku 5.5](PLAN-250k.md). The arm says nothing about native compaction.
- **Native compaction held under 100K did as well as this branch**, against our written expectation: 142 tickets against 140, at $0.20 a session against $0.27. It re-read less on average (1,143 lines against 1,255) but more on 3 of 4 seeds. Two tickets over four runs is no measured difference.
- **Its summaries are longer than our scratchpad:** 10,000 to 16,500 characters against a 2,500 limit. On seed 1 every summary listed ticket 2 as unresolved, and the agent fixed it; with this branch the pad said "Passing: 1-35" and the ticket stayed broken. On seeds 3 and 5 the summaries counted a guessed check as passed, and the same kind of ticket was missed.
- **Most of the saving is one price step.** Haiku 5.5 costs [five times as much](https://platform.claude.com/docs/en/models/haiku-5-5/overview) for a request whose prompt is over 100K tokens. This branch never sent one; v0.13.0 did in 46% of its requests and the no-compaction arm in 79%. The last column reprices every request at the lower rate, as a guide to a model without that step.
- **Limits:** one model, one repository, small planted bugs, one run per seed. Four seeds show direction, not a precise size. Costs are what Claude Code reported.

## Later runs (2026-12-25)

Note size, trim depth and restarting from the notes were tested afterwards; the default stayed as it was. Plan and outcome: [PLAN-sizes.md](PLAN-sizes.md). The table above is the first build of the re-reading fix. The release candidate, `keep50` in [results.tsv](results.tsv), fixed 136 of 148 on the same seeds at $0.28 a session and 132 of 150 on seeds 6–9 at $0.22. Later runs: the recap restart ([PLAN-lean.md](PLAN-lean.md)), a 250K window ([PLAN-250k.md](PLAN-250k.md)) and fewer steps ([PLAN-steps.md](PLAN-steps.md)). `plot.py` draws the chart in the docs from results.tsv.

**Project guides (seeds 11–14):** [PLAN-guides.md](PLAN-guides.md) asked whether a trim should keep CONTRIBUTING.md in view. It ended with no room to show a benefit; rows are in `results-guides.tsv`.

## Run it

```bash
git clone --depth 1 https://github.com/mahmoud/boltons
python gen.py boltons tasks/s1 1 40          # per seed; needs pytest
# image: copy the claude and node binaries to bin/, then
docker build --build-arg LITELLM=1.109.0 -t localhost/sc-longrun:1 .
openshell sandbox create --name sc-longrun --from localhost/sc-longrun:1 --policy policy.yaml --detach -- sleep infinity
# upload run.py, each tasks/<seed>/work, and one checkout per arm as /sandbox/sc/<arm>; a short-lived token as /sandbox/token
python run.py new tasks/s1 /sandbox/runs/s1-new 4201
# download /sandbox/runs, then, with no network:
python grade.py tasks runs && python report.py tasks runs
```
