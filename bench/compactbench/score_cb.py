#!/usr/bin/env python3
"""Score results/episodes.jsonl per docs/compact-bench-plan.md: categories and stable damage against full,
paired pass-rate difference with a 95% bootstrap interval, and an exact McNemar p for recap6 against native."""
import argparse
import json
import random
import sys
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARMS = ("native", "recap6", "trim4k")
RESAMPLES = 10_000
SEED = 20261130


def load(log_path):
    """{(arm, instance): {round: pass}} for kept episodes, and the dropped instance ids."""
    rounds, dropped = {}, set()
    for line in Path(log_path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("dropped"):
            dropped.add(rec["instance"])
            continue
        rounds.setdefault((rec["arm"], rec["instance"]), {})[rec.get("round", 1)] = bool(rec["pass"])
    return rounds, dropped


def categorize(pre, rounds):
    """score_e1.py's categories: preserved, damaged, rescued, unsolved; stable when 2 of 3 rounds fail."""
    post = rounds[1]
    category = ("preserved" if post else "damaged") if pre else ("rescued" if post else "unsolved")
    stable = None
    if category == "damaged":
        stable = None if any(n not in rounds for n in (2, 3)) else sum(not rounds[n] for n in (1, 2, 3)) >= 2
    return category, stable


def bootstrap_diff(pairs, rng):
    """95% percentile interval of mean(arm - full) over instances, resampled with replacement."""
    n = len(pairs)
    means = sorted(sum(a - b for a, b in (pairs[rng.randrange(n)] for _ in range(n))) / n for _ in range(RESAMPLES))
    return means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]


def mcnemar_exact(b, c):
    """Two-sided exact McNemar p from the discordant counts b and c."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def score(log_path):
    rounds, dropped = load(log_path)
    ids = sorted({iid for (arm, iid) in rounds if arm == "full"} - dropped)
    rng = random.Random(SEED)
    rows = []
    for arm in ARMS:
        have = [i for i in ids if (arm, i) in rounds]
        counts = dict(preserved=0, damaged=0, rescued=0, unsolved=0, stable_damage=0, pending=0)
        for iid in have:
            category, stable = categorize(rounds[("full", iid)][1], rounds[(arm, iid)])
            counts[category] += 1
            counts["stable_damage"] += stable is True
            counts["pending"] += category == "damaged" and stable is None
        pairs = [(rounds[(arm, i)][1], rounds[("full", i)][1]) for i in have]
        diff = sum(a - b for a, b in pairs) / len(pairs) if pairs else None
        ci = bootstrap_diff(pairs, rng) if pairs else None
        rows.append({"arm": arm, "n": len(have), **counts, "diff": diff, "ci95": ci,
                     "pass_r1": sum(a for a, _ in pairs)})
    both = [i for i in ids if ("native", i) in rounds and ("recap6", i) in rounds]
    b = sum(rounds[("recap6", i)][1] and not rounds[("native", i)][1] for i in both)
    c = sum(rounds[("native", i)][1] and not rounds[("recap6", i)][1] for i in both)
    full_pass = sum(rounds[("full", i)][1] for i in ids)
    return {"instances": len(ids), "dropped": sorted(dropped), "full_pass": full_pass, "arms": rows,
            "mcnemar_recap6_vs_native": {"recap6_only": b, "native_only": c, "p": mcnemar_exact(b, c)}}


def markdown(report):
    lines = [f"Scored instances: {report['instances']} (dropped: {', '.join(report['dropped']) or 'none'}); "
             f"full passes {report['full_pass']}.", "",
             "| arm | pass r1 | preserved | damaged | stable damage | rescued | unsolved | diff vs full | 95% CI |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in report["arms"]:
        ci = f"[{r['ci95'][0]:+.3f}, {r['ci95'][1]:+.3f}]" if r["ci95"] else "n/a"
        diff = f"{r['diff']:+.3f}" if r["diff"] is not None else "n/a"
        stable = f"{r['stable_damage']}" + (f" (+{r['pending']} pending)" if r["pending"] else "")
        lines.append(f"| {r['arm']} | {r['pass_r1']}/{r['n']} | {r['preserved']} | {r['damaged']} | {stable} | "
                     f"{r['rescued']} | {r['unsolved']} | {diff} | {ci} |")
    m = report["mcnemar_recap6_vs_native"]
    lines += ["", f"McNemar recap6 vs native: recap6-only {m['recap6_only']}, native-only {m['native_only']}, "
              f"exact p = {m['p']:.3f}."]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--log", default=str(HERE / "results" / "episodes.jsonl"))
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args(argv)
    report = score(args.log)
    print(json.dumps(report, indent=2) if args.json else markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
