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
