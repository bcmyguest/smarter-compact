# Compact-Bench run plan (roadmap row 4), pre-registered 2026-11-30

Written before any trial ran. Results go in [benchmarks.md](benchmarks.md#compact-bench-real-coding-sessions) whatever they show.

## Claim and decision

Roadmap rows 1 and 3 assume that a recap the agent writes in six sections keeps a coding session going better than a generic summary, and row 3 makes the restart opt-in until a benchmark says so. This run decides whether `CONTEXT_RECAP_RESTART` stays opt-in, and whether trimming to a tight budget damages repairs.

## Benchmark

[Compact-Bench](https://github.com/cai-jianfeng/compact-bench) Task Preservation track ([arXiv 2610.31710](https://arxiv.org/abs/2610.31710)): 35 SWE-bench repairs, each a frozen phase-A history (at most 10 steps) plus a repository snapshot. A continuation agent gets 8 steps with `read_file` and `run_command` and is judged by the instance's FAIL_TO_PASS tests. The harness excludes pytest-10051 and pytest-7236, so 33 instances are scored.

The frozen histories are 12.7 to 53.3 KB of JSON (median 28 KB), about 3K to 15K tokens. No trim threshold (48K, 95K, 125K) fires on them, so the threshold itself cannot be tested here; the forced-trim arm tests the trim's output instead.

## Model

Every call, both summarizer and continuation agent, goes to Halogen `halogen-qwen3.8-flash-next`, served locally at `http://127.0.0.1:8731/v1/messages`. There is no spend. The paper used kimi-k3, so the absolute pass rates are not comparable with its numbers; only the differences between arms are.

## Arms

| Arm | Continuation context |
| --- | --- |
| `full` (baseline) | The harness's PRE: the whole frozen history plus the continue message. |
| `native` | The harness's own path: a summary from the `claude` compaction prompt (`harness/cb_common.py` PROMPTS), wrapped as the harness wraps it. |
| `recap6` | The same model writes a six-section recap (objective, facts, changes, verification, dead_ends, remaining_plan) from the same transcript; the continuation sees the task message, the recap in a `<compact-scratchpad>` block, and the continue message. This is the recap restart's shape (smarter-compact #10). |
| `trim4k` | smarter-compact's trim applied to the raw frozen history with a 4,000-token budget: the task, the newest turns that fit, and the pointer note. The continue message follows. |

## Hypotheses and disproval rules

- **H1:** `recap6` preserves more repairs than `native`. Disproved if `recap6`'s preserved count is equal to or below `native`'s.
- **H2:** `recap6` preserves at least as many repairs as `full` minus 2. Disproved if it preserves 3 or more fewer than `full`.
- **H3:** `trim4k` damages repairs. Confirmed if it damages 3 or more that `full` preserved, by the harness's stable-damage rule; otherwise it is reported as no measurable damage.

"Preserved" and "damaged" are the harness's own categories (`score_e1.py`): a repair `full` passes and the arm fails in at least 2 of 3 rounds is stably damaged.

## Statistics

One paired trial per instance and arm, plus the harness's two verification rounds wherever round 1 differs from `full`. Report, per arm against `full`: preserved, damaged, rescued, unsolved; the paired pass-rate difference with a 95% bootstrap interval (10,000 resamples over instances); and an exact McNemar p for `recap6` against `native`. A difference whose interval includes 0 is reported as no difference.

## Metrics besides pass

Tokens in and out per arm, the context size the continuation starts with, and wall time per episode. With no spend, cost is reported in tokens only.

## Exclusions, fixed now

- The harness's two excluded instances.
- An episode that fails because the endpoint errored (an HTTP 5xx or a timeout, not a model answer) is retried once; if it fails again, the instance is dropped from every arm, and the drop is reported.
- A malformed tool call counts as the model's failure, not an exclusion.

## Phase 0

One instance (`sympy__sympy-13480`, the smallest) through all four arms. It must show that the four continuation contexts differ (their starting sizes and first messages are logged), that the recap contains all six headings, that `trim4k` starts under 4,000 tokens, and that Halogen's tool calls and thinking blocks pass through the harness. If any check fails, fix the adapter, not the plan.

## Budget and abort triggers

- No money. Wall-time cap: 12 hours for the full run.
- Abort if Phase 0 shows that `full` cannot finish a single episode, or if more than 5 instances hit endpoint errors.
- Halogen also serves the ai-collab children, so the run starts when no child is running.

## Null-result policy

A null result is published as it is and not rerun until the code it measured changes. A rerun after a change measures only the affected arm.
