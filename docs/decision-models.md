# Small decision models: what we tested (December 2026)

A decision model answers a typed question with a probability instead of writing text. We asked whether a small one can choose what a coding agent should keep in view.

**Short answer: Smarter Compact has no decision-model setting, because none we tested earned one.** On code, no model beat a simple length rule by our margin. On project guides one model chose well, but the agent already followed the guide without it.

## Code and command output

Can the model tell which pieces of a tool result the agent uses later? We took 97 results from Claude Haiku 5.5 repair sessions, chose each model's wording on 22, and scored it once on the other 75.

The ranking score is the chance that a piece the agent later used is placed above one it did not: 0.5 is guessing, 1.0 is perfect.

| Model | Ranking score (95% interval) | Seconds per result: median, slowest 5% | Verdict |
| --- | --- | --- | --- |
| *Longer pieces first, no model* | *0.676 (0.61–0.73)* | *0* | |
| *Words shared with the task, no model* | *0.542 (0.47–0.61)* | *0* | |
| [Nemotron 3.5 Decision 8B](https://huggingface.co/ggml-org/NVIDIA-Nemotron-3.5-Decision-8B-GGUF) | 0.710 (0.64–0.77) | 23.0, 123 | Fails |
| [SWE-Pruner](https://arxiv.org/abs/2601.16746) 0.6B | 0.709 (0.64–0.77) | 1.9 on CPU | Fails |
| [Decider 4B](https://huggingface.co/Mapika/decider-4b) | 0.644 (0.58–0.71) | 12.6, 70.1 | Fails |
| [Kev 4B](https://huggingface.co/jaredpalmer/kev-4b) | 0.632 (0.55–0.70) | 14.5, 70.5 | Fails |
| [Decider 2B](https://huggingface.co/Mapika/decider-2b) | 0.603 (0.54–0.67) | 5.3, 26.5 | Fails |
| Kev 0.8B | 0.587 (0.52–0.65) | 3.2, 19.9 | Fails |
| [Squeez](https://arxiv.org/abs/2604.04979) 2B | 0.583 (0.55–0.63) | 6.2, 32.7 | Fails |

**Pass mark, set before scoring:** the interval stays above 0.60, and the score beats the best simple rule by at least 0.05. Repeated waits of several seconds also fail.

## Project guides

Can the model find the sections of a README, CONTRIBUTING or AGENTS file that a task needs? Two Claude Opus readers marked the sections separately, and only sections they agreed on count. The scores cover 48 tasks on 16 public repositories; another 8 repositories chose the wording.

| Model | Ranking score (95% interval) | Needed sections kept within 40% of the text |
| --- | --- | --- |
| *Words shared with the task, no model* | *0.747 (0.68–0.80)* | *57%* |
| **Nemotron 3.5 Decision 8B** | **0.942 (0.92–0.96)** | **92%** |
| Kev 4B | 0.861 (0.81–0.91) | 80% |
| Decider 4B | 0.838 (0.80–0.88) | 76% |
| Decider 2B | 0.798 (0.76–0.83) | 66% |
| Kev 0.8B | 0.722 (0.66–0.77) | 59% |
| [Laya](https://huggingface.co/ggml-org/Laya-GGUF) | 0.673 (0.62–0.73) | 41% |

The pass mark adds one condition here: keep at least 90% of the needed sections. Only Nemotron chooses well enough. It takes 0.74 seconds a section, so about 15 seconds for a typical guide of 20 sections and 35 for our longest. That fails the waiting rule unless the scoring runs in the background, once per guide.

**Then we checked whether it helps.** With the guide shortened or dropped like any other old text after a trim, Haiku still passed 1,117 of 1,145 rule checks (97.6%) over four sessions. No setup could gain the 10 points our plan asked for, so we stopped before running sessions with a model. These sessions raised `CONTEXT_COMPRESS_OVER_TOKENS` to 7500 so that each guide arrived whole. The default of 4000 cuts the larger guides on first read, and we did not test that. This says these tasks left no room for a benefit. A guide whose rule first matters late in a session is untested. [Plan and result](https://github.com/bcmyguest/smarter-compact/blob/main/bench/longrun/PLAN-guides.md).

## If you want to test your own

These speak the same request format, `POST <base>/v1/systemone`:

- **Hosted:** [TypeSafe's Jev](https://docs.typesafe.ai/api.md). We did not test it.
- **Local:** `llama-server` from [llama.cpp](https://github.com/ggml-org/llama.cpp), and [Ollaya](https://ollaya.dev/docs/typesafe-compatibility).

```json
{"model": "local",
 "state": {"task": "Add a retry to the upload client", "section": "## Tests\nRun `make test` before every commit."},
 "questions": {"q": {"type": "noul",
   "instructions": "Does `section` give a rule, command or fact that an agent needs to do `task` correctly?"}}}
```

The answer is `{"answers": {"q": {"type": "noul", "noul": 0.78}}}`, where 0.78 is the probability of yes.

What we ran into:

- **Compare with simple rules first.** Putting longer pieces first costs nothing, and it beat five of the seven models on code.
- **Memory grows with the input.** Kev 0.8B peaked at 9.1 GB and Kev 4B at 10.2 GB on long tool results. The Deciders added roughly 6 GB (2B) and 8 GB (4B). An 8 GB limit killed three servers. Set a hard limit so a long input cannot take down the machine.
- **Handle blank answers.** Some answers come back as `null`: 4 of 699 for Kev 4B on code, 9 of 1,224 for Decider 4B on code, and 5 of 2,061 for Nemotron on guides.
- **A model that loads may still not answer.** `llama-server` returned error 501 for Sage 0.8B and 2B and JevK5 2B. It also refused both Decider models, so we read their answers through a small adapter. On the CPU its yes/no answers matched the authors' own engine on all 37 comparison questions.
- **The GPU can change answers.** On our AMD GPU through Vulkan, the same setup flipped 1 of 37 answers on the 2B and 3 of 37 on the 4B. We did not find the cause.
- **A hosted model sees your data.** It receives the tool output and the task.

## Limits

- One agent model (Haiku 5.5), and one code library (boltons) for the code test.
- "Used later" is judged from the session: the agent may use a piece without a visible trace, or look at one it did not need.
- Speeds come from one machine whose GPU was also serving another model. A free GPU will be faster.
- Four requests failed outright (one for Kev 4B, three for Decider 4B). We counted the missing answers as neutral.
- Our script marks a run with failed requests as invalid, and we did not rerun Decider 4B. Perfect scores for its 9 missing answers would bring it to 0.658, still short of the 0.726 it needed.
- The Decider scores come from the GPU, so they carry that drift. A CPU rerun of the 4B on guides might move its 76%; we do not expect it to reach 90%, but we have not checked.
- SWE-Pruner and Squeez come with a fixed prompt format, so we did not tune them on the 22. Both first failed on an earlier, separate set of cases, where we had given them a vague question. We wrote fuller questions and scored those once on these 75. We did not retrain either model. With the vague question SWE-Pruner also failed on guides, at 0.678 (0.61–0.75); we did not try it there again.
