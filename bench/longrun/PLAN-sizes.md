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

## Section limits (written 25 Dec, 01:50, after one restart session, before any other restart result)

The first restart session with the fixed request restarted 4 times, but whole-note writes were refused 6 times because one
section was over its own share of the 12,000 characters, and the last note shrank from 4,093 to 1,046 characters. The build
being fixed lets a section use room the others leave free. The restart sessions already running finish on the old build
(`notes2`) and are reported as they are. The restart arm goes to the confirm step on the fixed build only if, on seeds 1, 2, 3
and 5, it passes the quality rule above and costs no more than 10% above the cheapest arm that passes; otherwise restart stays
an option that is off by default and no further sessions are bought for it.

Correction, 25 Dec, 01:55: the refused sections were not long. Haiku put several sections into one field with tags such as
`</facts><changes>` between them, in 10 of 13 writes of that session, and in 22 of 123 and 22 of 111 writes of the earlier
runs. A second fix separates them. It changes notes in every arm, so the confirm step runs on one build that has it, for the
chosen arm and for `keep50` alike.

## Choice of note size (2026-12-25)

Seeds 1, 2, 3 and 5, 148 tickets. Seed 1 ran on `f2b0d9c`, the rest on `97fcfa2`.

| Setting | Fixed | Cost |
| --- | --- | --- |
| `keep50` | 136 | $1.11 |
| `keep25-notes6` | 141 | $0.90 |
| `keep25-notes12` | 140 | $0.84 |

No arm fixes 3 fewer than `keep50`. `keep25-notes12` is the cheapest; `keep25-notes6` costs 7% more, outside the 5% tie rule.
The confirm step runs `keep25-notes12` and `keep50` on seeds 6-9, both on build `9242dbf`. The restart arm still has seeds to
finish; its cost limit for joining is $0.925 over the four seeds.

`restart12` (build `notes2`) over the same four seeds: 145 of 148 fixed, $1.13. It passes the quality rule and fails the cost
rule ($0.925), so it does not join the confirm step and stays off by default. It fixed the most tickets of any arm that trims,
at about the cost of `keep50`. That was not what this plan set out to test; checking it needs fresh seeds and its own rule.

`restart12-every` (same build): 138 of 148 fixed, $1.03. It fails the cost rule too. It differs from `restart12` only by regular
note reminders, yet fixed 7 fewer, so a gap of this size may be chance. That applies to the 145 of `restart12` as well.

## Confirm step: `keep25-notes12` fails, `keep50` stays the default (2026-12-25)

Seeds 6-9, 150 tickets, both arms on `9242dbf`, one session each per seed.

| Setting | Fixed (s6/s7/s8/s9) | Cost | Requests | Lines read again |
| --- | --- | --- | --- | --- |
| `keep50` | 132 (36/34/35/27) | $0.88 | 525 | 5,610 |
| `keep25-notes12` | 142 (34/36/34/38) | $1.02 | 742 | 8,414 |

It had to cost at least 15% less and cost 15% more, so it stays opt-in. The 24% saving on the tuning seeds did not repeat.

- The 10-ticket lead comes from seed 9, where `keep50` stopped with 11 tickets open. Without seed 9 it is 104 against 105 of
  112 tickets, $0.70 against $0.69: no difference.
- The larger note limit was hardly used: in the two `keep25-notes12` sessions checked (s8, s9) the notes held at most 3,508
  characters at a trim. There the arm tested a deeper trim, not longer notes.
- Some tickets cite helpers their text leaves out (`FAL_TESTS`, `NORM_DATA`). Every arm meets the same ones.
