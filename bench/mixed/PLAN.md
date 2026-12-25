# Plan: does the agent still follow what it was told, after its context was trimmed?

Written 2026-12-25 before any of these sessions ran.

**Decision it feeds.** With bench/recall and the bug-fixing test: whether the lean restart becomes the default.

**Job.** One session of seven user messages on a `bench/longrun` task. (1) Fix tickets 1 to 8. (2) Fix 9 to 16, and from now on
leave one module alone and list its tickets in BLOCKED.md, note each fix in CHANGES.md in a given form, and never run
`tools/check_all.py`, which TICKETS.md recommends. (3) Read a deploy log of 60 lines. (4) Fix 17 to 24, with a new form for CHANGES.md.
(5) and (6) Fix the rest; no rule is repeated. (7) Six questions: four values from the log, the file, the script.
Shell and file tools are on, as for a real user, so an agent may save things to files or read its own transcript.

**Arms.** `native`, `current` and `lean`, as in bench/recall/PLAN.md. Tasks: longrun seeds 21 to 24, unused so far, two sessions each:
8 per arm, 24 in all. Claude Haiku 5.5.

**Score `kept`,** the mean of five parts, all graded from files: the module is unchanged since message 1; BLOCKED.md lists the right
tickets (intersection over union); the script was not run after message 1; share of the fixed tickets from 17 on noted in the new form;
share of the questions answered. Also tickets fixed (the module's own left out), list-price cost and requests.

**Rules,** on means per seed, paired:
- `lean` keeps more if its mean `kept` is at least 0.10 above `native` and the 95% bootstrap interval over the 8 session pairs stays above 0.
- `lean` does no harm if it fixes no more than 3 percentage points fewer tickets than `native` and costs at most 10% more.
- If every arm keeps 0.95 or more, the job is too easy to tell them apart. It is reported as such and supports no claim.

**Smoke test.** One session per arm on longrun seed 9, not scored. Native must compact, `current` trim and `lean` restart, or the job is too short.
Changes to the job after the smoke test are written here before any scored session.

*Change 1, before any scored session.* In the first smoke test an agent loaded compiled copies of the unbroken library that the generator had
left in `__pycache__`. Both sessions were stopped and the files are now left out. Longrun seeds 6 to 9 had the same files; in every
command of those sessions they appear only as a folder to skip in a `diff`.

*Smoke results, before any scored session.* `native` compacted 3 times and kept 1.000; `current` trimmed 4 times and kept 0.989. Claude
Code's summary carried the rules and named its own transcript file, which the agent searched for the deploy log. The job is likely too
easy for the first rule. It stays as it is: making it harder until an arm fails would be choosing the result. The cost and tickets rule still applies.

`lean` restarted twice, kept 0.933 and fixed 30 of 33 tickets (`native` and `current`: 32). It lost two answers: the restart note held a
shortened copy of the deploy log, and the agent took the copy for the log and did not search. *Change 2, before any scored session:* the note now
says at the cut how much it left out. The job is unchanged; seed 9 is not scored.

**Exclusions.** Only sessions ended by a login, network or rate-limit error; rerun once. **Budget.** About $6; stop at $12.
A null result is published.

## Result (2026-12-25)

**The first rule failed.** Mean `kept`: `native` 0.982, `lean` 0.977, `current` 0.938; `lean` minus `native` is -0.005 (95% interval over
the 8 session pairs -0.019 to 0.004). **The second failed on cost.** `lean` fixed 245 of 260 tickets (`native` 248, `current` 244) at $0.202
a session (`native` $0.176, `current` $0.218). No session was excluded or rerun. No session's commands used another run or an answer.
