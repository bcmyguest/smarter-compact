# compactbench — Compact-Bench adapter (roadmap row 4)

Runs [Compact-Bench](https://github.com/cai-jianfeng/compact-bench) Task Preservation (pinned commit
`9dd9a3f`) over smarter-compact's arms: each arm rebuilds the continuation context from the frozen phase-A
history, the harness's own 8-step `read_file`/`run_command` episode continues from it, and the instance's
FAIL_TO_PASS tests judge. The pre-registered plan is [docs/compact-bench-plan.md](../../docs/compact-bench-plan.md).

```
bench/compactbench/
├── setup.sh             # clone upstream at the pinned commit into ~/.cache/compact-bench
├── cb_adapter.py        # compact(H, arm) -> messages, at the harness's e1_xb.py:62 seam
├── run_cb.py            # runner: --arms, --instance/--limit, resume, JSONL log
├── score_cb.py          # the plan's table from results/episodes.jsonl
├── py39-venv-shim       # python3.9 whose `-m venv` uses uv (uv's 3.9 lacks ensurepip)
├── test_cb_score.py     # rounds rule and scoring tests
├── test_cb_adapter.py   # unit tests (no model calls): python3 -m unittest discover -s bench/compactbench
├── results/             # episodes.jsonl (gitignored)
└── work/                # extracted repos, snapshots, venvs (gitignored)
```

Upstream stays unmodified on disk: `cb_adapter.py` imports the harness off `sys.path` and injects the recap6
prompt into `cb_common.PROMPTS` at load time.

## Needs

- **Halogen up**: summarizer and continuation agent both go to the Messages endpoint at
  `http://127.0.0.1:8731/v1/messages` (`CB_API_KEY=local`, model `halogen-qwen3.8-flash-next`). No spend.
- `bash setup.sh` once (clones the pinned commit; the data downloads from Hugging Face on first use).
- A Python 3.9 for the per-instance venvs (the repos predate newer Pythons; upstream's own image is 3.9).
  uv's 3.9 builds have no `ensurepip`, so `run_cb.py` defaults to `py39-venv-shim` when `python3.9` and `uv`
  are on PATH: it answers the harness's `-m venv` with `uv venv --seed -p 3.9` and passes everything else to
  `python3.9`. `uv python install 3.9` provides one; `--python` overrides.

## Running

```bash
python3 bench/compactbench/setup.sh
timeout 3600 python3 bench/compactbench/run_cb.py --instance sympy__sympy-13480   # Phase 0, four arms
python3 bench/compactbench/run_cb.py --arms full,native                           # the full run is 33 instances x 4 arms
```

`--arms` (comma list of `full,native,recap6,trim4k`), `--instance` (repeatable), `--limit`, `--model`,
`--messages-url`, `--out`. Results append to `results/episodes.jsonl`; reruns skip every `(arm, instance)`
already logged (resume). `full` runs first; an arm whose round 1 differs from `full` runs rounds 2 and 3
(upstream `run.py`'s verification rounds), each logged with its `round`. `python3 bench/compactbench/score_cb.py`
prints the plan's table: categories against `full`, stable damage, the paired difference with a 95% bootstrap
interval, and McNemar for `recap6` against `native`. The two instances `score_e1.py` excludes (pytest-10051, pytest-7236) are never run.

## Arms

| Arm | Continuation context |
| --- | --- |
| `full` | The harness's PRE control: the whole frozen history + the continue message. |
| `native` | The harness's own path: the `claude` PROMPTS summary, wrapped as `e1_xb.py` wraps it. |
| `recap6` | A six-section recap (the scratchpad headings, docs/scratchpad.md) from the same transcript; the continuation gets the task message, the recap in `<compact-scratchpad>`, and the continue message. |
| `trim4k` | smarter-compact's real trim (`proxy/smarter_compact.process_request`) over the raw history at a 4,000-token budget, + the continue message. |

`trim4k` forces the trim, since the production thresholds (48K/95K/125K) never fire on these 3K–15K-token
histories: `trim_at_tokens = trim_to_tokens = 4000` (the trim fires at ≥4,000 estimated tokens and lands
under it; a history already under budget passes through untouched), `trim_min_gain_tokens = 0` (the default
15,000 would skip every trim here), and `standing_instruction = scratchpad = False` (neither is part of the
trim's own output). Everything else stays at its default, so the view is the real trim's: task, newest
exchanges that fit, pointer note.

## Log fields (one JSONL line per episode)

`arm`, `instance`, `start_chars` / `start_tokens_est` (json size of the starting context; est = chars/4),
`start_tokens_measured` (the first call's `input_tokens`), `first_300`, `tokens_in` / `tokens_out` (episode
totals), `wall_s`, `pass`; plus `thinking_blocks` and `tool_calls` per episode, `summary_chars` and
`recap_missing` for the summarizing arms, and `trim_fired` for `trim4k`. An episode that fails twice is
logged as `dropped` with the error, and the instance is skipped for every arm (the plan's exclusion rule).

## Tests

`python3 -m unittest discover -s bench/compactbench` — unit tests for `compact()` per arm, the rounds rule and scoring on a small fake
history, no model calls (native/recap6 skip if the clone is missing). They live in `bench/` rather than
`proxy/tests` because they exercise the bench adapter, not the proxy.
