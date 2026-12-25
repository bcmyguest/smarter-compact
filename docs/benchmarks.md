# Benchmarks

On ContextBench with Claude Haiku 5.5, smart compaction cost 85% less than keeping everything, averaged over four task sizes, and scored higher on every log-triage size. On kv-store every setting scored 1.00. Native compaction never fired there. Held to a 100K limit in [long bug-fixing sessions](#long-sessions-that-return-to-the-same-files-2026-12-24), it cost less than smart compaction. The opt-in [recap restart](#recap-restart-recall-bug-fixing-and-early-instructions-2026-12-25) narrows that gap but does not close it.

The benchmark is [ContextBench](https://github.com/RulinShao/ContextBench) (Context Language Models, [arXiv:2609.37725](https://arxiv.org/abs/2609.37725), [Hugging Face dataset](https://huggingface.co/datasets/context-language-model/ContextBench)). `kv-store` asks for earlier values; `log-triage` asks lookup and count questions. Three settings ran on the same held-out seeds through Claude Code in headless strict mode, which has no Bash or file tools:

- keep everything;
- Claude Code's default native compaction, which never compacted in these tasks;
- **Smarter Compact** smart compaction, the trimmer in this repo.

The cost saving and the score difference come from [run G](context-research.md#run-g-current-defaults-against-run-e-baselines-2026-11-09) (2026-11-09): the smart setting rerun at v0.9.0 on the same seeds, paired with run E's keep-everything trials, which have no proxy. The quality, time and cost charts and tables below are run E (2026-10-30), whose smart setting predates input clearing, the scratchpad and the other current defaults.

Each cell has two or three seeds. Method and limits: [Context research](context-research.md) and the [evidence plan](https://github.com/bcmyguest/openmem/blob/main/docs/evidence-plan.md#completed-seed-paired-comparisons), which covers the bootstrap intervals. The bench harness lives in OpenMem.

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="media/contextbench-quality-dark.png" />
<img src="media/contextbench-quality.png" alt="ContextBench answer quality by task size for smart compaction, native compaction, and keep everything" width="720" />
</picture>
</p>

Source: [ContextBench](https://github.com/RulinShao/ContextBench) synthetic tasks, Claude Haiku 5.5. Score is reward_lenient (tag-insensitive), the mean over the completed seeds of each cell. † a seed dropped the `#tag` from its kv answers and scored 0 under the strict reward; the values were right. ‡ the harness step limit stopped the trial before any question, so the 0 is not a recall score.

| Task, size | Smarter Compact | Native compaction (default) | Keep everything |
| --- | --- | --- | --- |
| kv-store R4000 | 1.00 †, n = 3 | 1.00 †, n = 3 | 1.00, n = 3 |
| log-triage L1600 | 1.00 (lookup 1.00, count 1.00), n = 3 | 0.58 (lookup 1.00, count 0.17), n = 3 | 0.57 (lookup 0.97, count 0.17), n = 3 |
| log-triage L6400 | 0.88 (lookup 1.00, count 0.75), n = 3 | 0.46 (lookup 0.92, count 0.00), n = 3 | 0.49 (lookup 0.97, count 0.00), n = 3 |
| log-triage L12800 | 1.00 (lookup 1.00, count 1.00), n = 3 | 0.35 (lookup 0.69, count 0.00), n = 3 | 0.35 (lookup 0.71, count 0.00), n = 2 |

# Time

Native compaction never fired. The largest prompt reached 764,310 tokens, below Claude Code's default auto-compact point of about 967K for Haiku 5.5, so the default native setting acts as a second keep-everything setting. Forced to compact near 120K, native compaction scored 0.028–0.333 on the log tasks ([results](context-research.md#sensitivity-arm-native-compaction-at-a-153k-window-e-native-153k)). The usage log does not show which request paid for a new trim, so these runs give no trim-latency estimate.

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="media/contextbench-time-dark.png" />
<img src="media/contextbench-time.png" alt="Agent wall time per trial by task size" width="720" />
</picture>
</p>

| Setting | Trials | Agent wall time per trial, mean | Requests | Request latency, mean | Prompt-cache hit rate |
| --- | --- | --- | --- | --- | --- |
| Smarter Compact | 12 | 8.8 min | 2103 | 1.83 s | 90% |
| Native compaction (default) | 12 | 8.0 min | 1831 | 2.12 s | 99% |
| Keep everything | 11 | 8.2 min | 1567 | 2.47 s | 99% |

Smart compaction takes longer per trial than native compaction (527 s vs 479 s) and makes more requests per trial (175 vs 153), store searches included.

# Cost and prompt cache

<p align="center">
<img src="media/contextbench-savings.png" alt="Average cost saving 85%: paired cost of Smarter Compact relative to keep everything, kv-store R4000 −86%, log-triage L1600 −68%, L6400 −90%, L12800 −94%" width="720" />
</p>

Smart compaction saved **85% on average** across the four sizes (run G). Per size it cost 0.140 times as much as keeping everything at kv R4000, 0.318 at L1600, 0.102 at L6400 and 0.059 at L12800; the mean of these four ratios is 0.155. Each ratio compares runs on the same seed, and every interval lies below 1. Run E's smart setting saved 72% (mean ratio 0.278); its L1600 interval crossed 1. The [research page](context-research.md#run-g-current-defaults-against-run-e-baselines-2026-11-09) gives each interval.

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="media/contextbench-cost-dark.png" />
<img src="media/contextbench-cost.png" alt="List-price cost per trial by task size" width="720" />
</picture>
</p>

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="media/contextbench-cache-dark.png" />
<img src="media/contextbench-cache.png" alt="Prompt-cache hit rate by task size" width="720" />
</picture>
</p>

Source: [ContextBench](https://github.com/RulinShao/ContextBench) synthetic tasks. Cost applies Claude Haiku 5.5 list prices to each request's token counts. Cache hit rate is cache reads over all prompt tokens (input, cache reads and cache writes) of a cell's requests. Peak prompt is the largest single request.

| Task, size | List-price cost per trial (smart / native / keep) | Prompt-cache hit rate (smart / native / keep) | Tokens per trial, cache reads in parentheses (smart / native / keep) | Peak prompt (smart / native / keep) |
| --- | --- | --- | --- | --- |
| kv-store R4000 | $0.14 / $1.07 / $1.05 | 90% / 98% / 98% | 4.6M (4.1M) / 16.1M (15.7M) / 15.7M (15.4M) | 93k / 359k / 359k |
| log-triage L1600 | $0.36 / $0.54 / $0.68 | 84% / 98% / 99% | 7.9M (6.5M) / 10.2M (10.0M) / 12.5M (12.3M) | 94k / 218k / 268k |
| log-triage L6400 | $0.20 / $1.90 / $1.87 | 94% / 99% / 99% | 8.9M (8.3M) / 32.6M (32.2M) / 32.3M (31.9M) | 96k / 397k / 388k |
| log-triage L12800 | $0.38 / $6.11 / $6.07 | 92% / 99% / 99% | 14.4M (13.2M) / 109.3M (108.6M) / 108.8M (108.0M) | 95k / 764k / 762k |

# What this shows

On the log tasks smart compaction scored **0.464** higher than keep everything (95% interval 0.339–0.573, eight paired trials; run G). It scored **0.491** higher than default native, which never compacted here (0.361–0.597, nine pairs). Run E gave 0.469 and 0.495. All three settings scored 1.0 on kv R4000. Smart compaction cost less on every paired trial at every size. At L1600 the wall-time interval includes a slowdown over 20% (ratio 1.290, 0.501–2.210). The samples are small and synthetic, so they do not show the effect carries over to coding sessions.

Each pair runs both settings on the same seed. The intervals above bootstrap over pairs. A bootstrap that resamples the three task sizes gives 0.324–0.639 against keep everything and 0.329–0.648 against default native (run E: 0.329–0.639 and 0.352–0.648) ([deviations from the pre-registration](context-research.md#deviations-from-the-pre-registration)).

On Sonnet 5 at log L6400 (two paired seeds), smart compaction scored 0.0625 higher (0.0417–0.0833) and cost 0.401 times as much as keep everything (0.361–0.441). [Exclusions, price basis, and pending work](https://github.com/bcmyguest/openmem/blob/main/docs/evidence-plan.md#completed-seed-paired-comparisons).

# Compact-Bench (real coding sessions)

[Compact-Bench](https://github.com/cai-jianfeng/compact-bench) Task Preservation track resumes real SWE-bench repair sessions after compaction. The adapter is [bench/compactbench](../bench/compactbench/README.md); the pre-registered [plan](compact-bench-plan.md) fixes the arms (full history, native summary, six-section recap, smart trim forced to 4K tokens), the hypotheses and the statistics before any result.

## Results (2026-11-30, Halogen `halogen-qwen3.8-flash-next`, no spend)

29 of 33 instances scored. 4 were dropped after repeated endpoint or environment errors, by the plan's exclusion rule: `pydata__xarray-3677`, `pydata__xarray-4629`, `pytest-dev__pytest-6197` and `pytest-dev__pytest-7324`. The xarray errors include `ModuleNotFoundError: pkg_resources` in the instance venv. `full` passes 16 of 29. Scored with `bench/compactbench/score_cb.py`.

| Arm | Pass, round 1 | Preserved | Damaged | Stable damage | Rescued | Unsolved | Diff vs full | 95% CI |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| native | 14/29 | 11 | 5 | 4 | 3 | 10 | −0.069 | [−0.241, +0.103] |
| recap6 | 13/29 | 12 | 4 | 4 | 1 | 12 | −0.103 | [−0.241, +0.034] |
| trim4k | 14/29 | 13 | 3 | 3 | 1 | 12 | −0.069 | [−0.207, +0.069] |

McNemar `recap6` vs `native`: 3 recap6-only passes and 4 native-only, exact p = 1.000.

Every interval includes 0, so no arm differs measurably from `full` on 29 instances.

| Hypothesis | Rule | Result |
| --- | --- | --- |
| H1: recap6 preserves more than native | Disproved if preserved ≤ native's | Not disproved by the rule (12 vs 11), but McNemar p = 1.000: no difference |
| H2: recap6 preserves ≥ full − 2 | Disproved if 3 or more fewer than full | **Disproved**: 12 preserved, 4 fewer than full's 16 |
| H3: trim4k damages repairs | Confirmed at ≥ 3 stable damage | **Confirmed** at the threshold (3), though native and recap6 each stably damaged 4 |

Per-episode medians over every logged round:

| Arm | Episodes | Start context (tokens) | Tokens in | Tokens out | Wall (s) |
| --- | --- | --- | --- | --- | --- |
| full | 29 | 7,443 | 88,515 | 3,575 | 58.7 |
| native | 45 | 3,625 | 58,513 | 4,102 | 57.5 |
| recap6 | 39 | 3,467 | 54,465 | 3,717 | 61.5 |
| trim4k | 37 | 3,593 | 51,918 | 3,050 | 45.1 |

The start context is `start_tokens_measured`. The arms have different episode counts because the verification rounds rerun only the instances whose round 1 differs from `full`.

Decision for the plan's two questions:
- This run did not support turning `CONTEXT_RECAP_RESTART` on: recap6 beat neither native nor the full − 2 bar. The project owner has since made it the default after later tests; `0` turns it off.
- A 4K trim budget damages repairs by the pre-registered rule, so the trim keeps its model-aware thresholds and no 4K budget is adopted.

Per the null-result policy, this run is not repeated until the measured code changes. The raw episodes (`bench/compactbench/results/episodes.jsonl`) stay out of git, because `results/` is ignored.

How trimming works: [How it works](context-management.md).

# Long sessions that return to the same files (2026-12-24)

Claude Haiku 5.5 fixed 37 or 38 planted bugs per session across eight modules, one session per setup and task. All four setups ran on the first four tasks:

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="media/longrun-setups-dark.png" />
<img src="media/longrun-setups.png" alt="Tickets fixed of 148 and cost per session: keep everything 146, $1.43; native compaction with a 100K limit 142, $0.20; Smarter Compact 0.13.0 141, $1.99; this version 136, $0.28" width="720" />
</picture>
</p>

| Setup, first four tasks | Tickets fixed | Source lines shown again (mean) | Cost (mean) |
|---|---|---|---|
| Keep everything (Claude Code alone) | 146 of 148 | 310 | $1.43 |
| Native compaction under 100K | 142 of 148 | 1,143 | $0.20 |
| v0.13.0 | 141 of 148 | 2,038 | $1.99 |
| This version | 136 of 148 | 1,412 | $0.28 |

Two setups also ran on four fresh tasks:

| Setup | First four | Fresh four | All eight | Cost (mean of eight) |
|---|---|---|---|---|
| Native compaction under 100K | 142 of 148 | 120 of 150 | 262 of 298 | $0.17 |
| This version | 136 of 148 | 132 of 150 | 268 of 298 | $0.25 |

- **Native compaction costs less.** It was cheaper on seven of eight tasks. Its ticket total is lower because of one session that stopped with 27 tickets open; on each of the other seven tasks it fixed at least as many.
- **This version is far cheaper than v0.13.0** and reads fewer lines again. It fixed 5 fewer tickets; an earlier build with the same trim settings fixed 140, so part of that gap may be chance.
- **Most of the saving is Haiku's price step** at 100K tokens. At the lower rate throughout, keeping everything costs $0.33 a session and v0.13.0 $0.58.
- **Tried and not adopted:** trimming to 25K with longer notes saved 24% on the first four tasks, then cost 15% more on the fresh four. Restarting from the notes fixed 145 of 148 at $0.28, but failed the cost rule written beforehand and has not been checked on fresh tasks.

One model, one repository, one session per setup and task. "This version" was measured on three successive builds of this release (task 1, tasks 2–4, fresh tasks) with the same trim settings. Plan, rows and limits: [bench/longrun](../bench/longrun/README.md).

# Recap restart: recall, bug fixing and early instructions (2026-12-25)

The [recap restart](context-management.md#recap-restart) (`CONTEXT_RECAP_RESTART=1`) keeps the task, the agent's note, the user's words, pointers and the newest step. Three tests compared it with native compaction held under 100K and with the default trim, all with Claude Haiku 5.5. The rules were written before the sessions ran. **It passed one of three, so it stays off by default.**

| Test | Native compaction | Default trim | Recap restart | Rule for the restart |
|---|---|---|---|---|
| Recall without file or shell tools: right answers of 288 | 14 | 288 | 288 | At least 20 points above native on the log tasks: **passed** (+94, 95% interval 91 to 98) |
| Bug fixing: tickets fixed of 298 | 262 | 268 | 284 | At most 9 fewer than native: passed |
| Bug fixing: cost a session | $0.169 | $0.25 | $0.215 | At most 10% above native: **failed** (+28%) |
| Early instructions kept (0 to 1) | 0.982 | 0.938 | 0.977 | At least 0.10 above native: **failed** (−0.005, 95% interval −0.019 to 0.004) |
| The same sessions: tickets fixed of 260 | 248 | 244 | 245 | At most 3 points fewer than native: passed |
| The same sessions: cost | $0.176 | $0.218 | $0.202 | At most 10% above native: **failed** (+14%) |

- **Recall is where Smarter Compact wins,** with the default trim as much as with the restart. Agents had no file or shell tools there. With them, Claude Code can search its own saved transcript, and it did in a trial of the third test. The recall result therefore says nothing about everyday Claude Code use.
- **The restart costs less than the default trim** in the bug-fixing tests, and more in the recall test ($0.228 a session against $0.203; native $0.185).
- **The bug-fixing lead over native comes from one session** that stopped with 27 tickets open. On the other seven tasks native fixed 252 of 261 and the restart 248.
- **The third test had no room to pass.** Native kept 0.982 of a possible 1, so nothing could score 0.10 above it.

Sessions per setup: 12 for recall, 8 for bug fixing, 8 for early instructions. In the bug-fixing row, native and the default trim ran earlier, and the default trim on older builds. The restart sessions ran on the build before a wording fix to the note and a test fix; nothing else changed before release. Plans and rows: [recall](../bench/recall/PLAN.md), [bug fixing](../bench/longrun/PLAN-lean.md), [early instructions](../bench/mixed/PLAN.md).
