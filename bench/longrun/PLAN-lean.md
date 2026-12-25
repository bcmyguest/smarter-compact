# Plan: bug fixing with the lean restart

Written 2026-12-25 before any of these sessions ran.

**Why.** Keeping 50K tokens after a trim cost about 47% more than Claude Code's own compaction. The lean restart keeps the task,
the note, the user's words, pointers to files and tests, and the newest step.

**Run.** Arm `lean` (`CONTEXT_RECAP_RESTART=1`, everything else default), one session on each of seeds 1, 2, 3, 5, 6, 7, 8 and 9:
298 tickets. The native runs on the same seeds are already in `results.tsv` (262 fixed, $0.169 a session) and are not run again.

**Pass** needs both:

- at most 9 fewer tickets fixed than native (3 points of 298);
- a mean cost at most 10% above native ($0.186).

The restart becomes the default only if this, the recall rule and the mixed-job rule all pass. Otherwise it ships as an option,
off by default, with these results. A failed rule is reported, not rerun.

**Limits.** One model, one kind of task, one session per seed. Native ran a day or less earlier, not side by side. Native stopped
early on seed 7 (10 of 37 fixed), which flatters any other arm by up to 27 tickets, so the report also gives totals without seed 7.

## Result (2026-12-25)

**Failed on cost.** 284 of 298 tickets fixed (native 262) at $0.215 a session (native $0.169, +28%). Without seed 7: 248 of 261 against
252, at $0.219 against $0.186. One session (seed 5) broke 2 tests that passed before. By this rule the restart would
stay off by default. The project owner turned it on after seeing the results, because it beat the old trim (268 fixed at $0.25).
