# Plan: how much to keep, and how long the notes should be

Written 2026-12-25 before any of these sessions ran.

**Why.** Native compaction at 100K costs $0.20 a session and ours $0.27. After a trim we keep about 55K tokens and at most
2,500 characters of notes; native restarts near 25K with a 10,000–16,500 character summary.

**Settings tried** on seeds 1, 2, 3 and 5, one session each, all on the same build:

| Name | Kept after a trim | Notes limit | Reminder |
| --- | --- | --- | --- |
| `keep50` (today) | 50K tokens | default | once, at 75% of the threshold |
| `keep25-notes6` | 25K | 6,000 characters | once |
| `keep25-notes12` | 25K | 12,000 characters | once |
| `restart12` | restart from the notes | 12,000 characters | the restart instruction |
| `restart12-every` | restart from the notes | 12,000 characters | plus one per 20K new tokens |

**Choosing.** Drop any setting that fixes 3 or more fewer tickets in total than `keep50`. Of the rest, take the cheapest;
within 5% on cost, take the one that fixes more.

**Confirming.** Run the chosen setting and `keep50` on seeds 6–9, next to the native runs already made there. Only these
decide the claim. It becomes the default if it costs at least 15% less than `keep50`, fixes no more than 1 fewer ticket in
total and no session ends early with work left. Anything else is reported and stays opt-in.

**Limits.** One model, one kind of task, one session per setting and seed: a difference of a few tickets is noise.
Native on seeds 6–9 was graded before this plan was written (36, 10, 36 and 38 tickets fixed; $0.05–0.17).

## Changes after seed 1 (2026-12-25)

- Seed 1 ran on build `f2b0d9c`, which still had the unproven notes section, dropped since. Later seeds run without it
  (`97fcfa2`). Settings compared on one seed share that code.
- `restart12` never restarted on seed 1: the agent refused all four requests for its notes because they came joined to a
  hook's output and nothing had introduced them. Its seed 1 result therefore measures a plain trim at about 50K, not a
  restart. The request is being fixed; both restart settings run again on every seed, seed 1 included, with the fixed
  build. The first seed 1 results stay in the table, marked, and do not count towards the choice.
- The other three settings do not use that code and go ahead on seeds 2, 3 and 5.
