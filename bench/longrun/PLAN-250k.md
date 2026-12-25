# Plan: native compaction with a 250K window (2026-12-25)

Written before any session of this arm ran. The other native arm compacts near 95K tokens to match smart compaction. This one asks how
smart compaction compares when Claude Code uses a 250K window, so it compacts near 217K. Haiku 5.5 charges five times as much for a prompt over
100K tokens.

| Arm | Setup |
|---|---|
| `native250` | Claude Code compaction, `CLAUDE_CODE_AUTO_COMPACT_WINDOW=250000` |
| `lean` | Recap restart; its finished sessions are reused |

- **Bug fixing:** the eight tasks of [PLAN-lean.md](PLAN-lean.md), one session each, 298 tickets.
- **Recall:** the 12 sessions of [recall](../recall/PLAN.md), seeds 48 to 50, 288 questions, file and shell tools off.
- The early-instruction test is not run: native already kept 0.98 there with the smaller window.

250K is a middle setting, not the default. With nothing set, Claude Code compacts Haiku 5.5 [near 400K
tokens](https://code.claude.com/docs/en/model-config.md#haiku-55-context-window-and-pricing), about 367K in use. The `plain` arm ran with nothing set
and never reached that, so its four sessions already show the default.

**What counts.** Bug fixing: smart compaction wins if `lean` fixes at most 9 tickets fewer than `native250` and costs at least 20% less a
session (means over the eight tasks). Recall: it wins if `lean` answers at least 20 points more of the 288. Anything else is reported as
it is. The result changes the published comparison, not the default.

**Limits set beforehand.** Every session counts, including ones that stop early. A session is rerun only if the login or the network failed.
The `lean` sessions ran earlier the same day. A session whose prompt never reaches 217K did not compact and is reported as such. Stop if the list price
of this arm passes $50.

## Result

Smart compaction wins both. Bug fixing: `lean` 284 of 298 at $0.215, `native250` 288 at $0.825. Recall: `lean` 288 of 288 at $0.228, `native250` 89 at $1.007.
All eight bug-fixing sessions compacted once. Two of the 12 recall sessions (log-L1600, seeds 48 and 50) never compacted. The arm cost $18.68 at list price.
