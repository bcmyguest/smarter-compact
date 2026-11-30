#!/usr/bin/env python3
"""Compact-Bench runner: each arm's continuation over the frozen phase-A history, judged by FAIL_TO_PASS.

Needs Halogen up (Messages endpoint) and the pinned clone (setup.sh). One JSONL line per episode under
results/, with resume: an (arm, instance) already in the log is skipped. Phase 0:

    python3 bench/compactbench/run_cb.py --instance sympy__sympy-13480 --arms full,native,recap6,trim4k

An episode that raises (endpoint error or harness failure) is retried once; a second failure drops the
instance from every arm and logs the drop (the plan's exclusion rule)."""
import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import cb_adapter  # noqa: E402

DEFAULT_CACHE = Path.home() / ".cache" / "compact-bench"
# score_e1.py: the two defective instances the harness excludes from scoring.
EXCLUDE = {"pytest-dev__pytest-10051", "pytest-dev__pytest-7236"}
MAX_STEPS = 8  # e1_xb.py:66: the continuation's step budget
DEFAULT_MODEL = "halogen-qwen3.8-flash-next"
DEFAULT_URL = "http://127.0.0.1:8731/v1/messages"
SHIM = HERE / "py39-venv-shim"  # python3.9 front end whose `-m venv` uses uv, since uv's 3.9 lacks ensurepip
VERIFY_ROUNDS = (2, 3)  # run.py:91-94: rerun an arm whose round 1 differs from full


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arms", default=",".join(cb_adapter.ARMS), help="comma list of " + ",".join(cb_adapter.ARMS))
    ap.add_argument("--instance", action="append", default=[], help="instance id; repeat for several")
    ap.add_argument("--limit", type=int, default=0, help="cap the instance count (0 = all)")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="CB_AGENT_MODEL, served by Halogen")
    ap.add_argument("--messages-url", default=DEFAULT_URL, help="CB_MESSAGES_URL (Halogen)")
    ap.add_argument("--cache", default=str(DEFAULT_CACHE), help="compact-bench clone dir (setup.sh)")
    ap.add_argument("--out", default=str(HERE / "results"), help="results dir (JSONL log)")
    ap.add_argument("--python", default=None, help="interpreter for the per-instance venv (CB_PYTHON); "
                    "defaults to python3.9 if found, since these repos predate newer Pythons")
    return ap.parse_args(argv)


def load_done(log_path):
    """Recorded episodes keyed (arm, instance, round) -> record; a dropped instance is marked under ("*", iid, 0)."""
    done = {}
    if log_path.is_file():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            key = ("*", rec["instance"], 0) if rec.get("dropped") else (rec["arm"], rec["instance"], rec.get("round", 1))
            done[key] = rec
    return done


def append_record(log_path, rec):
    with open(log_path, "a", encoding="utf-8") as log:
        log.write(json.dumps(rec, ensure_ascii=False) + "\n")


def episode_with_usage(R, msgs, cwd, venv):
    """R.episode with the endpoint's usage captured: totals, the first call's input, thinking blocks seen."""
    usage = {"in": 0, "out": 0, "cache_read": 0, "first_in": 0, "thinking": 0, "calls": 0}
    original = R._call_agent_tools

    def patched(request_msgs):
        d = original(request_msgs)
        u = d.get("usage") or {}
        # Halogen, like Anthropic, leaves cached prompt tokens out of input_tokens.
        prompt = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        usage["in"] += prompt
        usage["cache_read"] += u.get("cache_read_input_tokens") or 0
        usage["out"] += u.get("output_tokens") or 0
        usage["first_in"] = usage["first_in"] or prompt
        usage["thinking"] += sum(1 for p in d.get("content") or [] if p.get("type") == "thinking")
        usage["calls"] += 1
        return d

    R._call_agent_tools = patched
    try:
        logs = []
        _msgs, tlog = R.episode(msgs, cwd, MAX_STEPS, logs, venv=venv)
    finally:
        R._call_agent_tools = original
    return usage, tlog


def run_arm(R, arm, iid, H, D, snap, venv, f2p):
    """One episode: restore the snapshot, build the arm's context, continue, judge; returns the log record."""
    msgs = cb_adapter.compact(H, arm)
    blob = json.dumps(msgs, ensure_ascii=False)
    rec = {"arm": arm, "instance": iid, "start_chars": len(blob), "start_tokens_est": (len(blob) + 3) // 4,
           "first_300": blob[:300]}
    if arm == "trim4k":
        rec["trim_fired"] = json.dumps(msgs[:-1], ensure_ascii=False) != json.dumps(H, ensure_ascii=False)
    if arm in ("native", "recap6"):
        body = msgs[0 if arm == "native" else 1]["content"]
        rec["summary_chars"] = len(body)
        if arm == "recap6":
            rec["recap_missing"] = cb_adapter.recap_missing(body)
    shutil.rmtree(D, ignore_errors=True)
    shutil.copytree(snap, D, symlinks=False)
    R.force_state(venv, D)
    started = time.time()
    usage, tlog = episode_with_usage(R, msgs, D, venv)
    rec["wall_s"] = round(time.time() - started, 1)
    rec.update(tokens_in=usage["in"], tokens_cache_read=usage["cache_read"], tokens_out=usage["out"], start_tokens_measured=usage["first_in"],
               thinking_blocks=usage["thinking"], tool_calls=len(tlog))
    R.force_state(venv, D)
    passed, terr = R.run_tests(D, venv, f2p)
    rec["pass"] = bool(passed)
    if terr:
        rec["test_err"] = terr[:300]
    return rec


def main(argv=None):
    args = parse_args(argv)
    arms = args.arms.split(",")
    bad = [a for a in arms if a not in cb_adapter.ARMS]
    if bad:
        raise SystemExit(f"unknown arm(s) {bad}; known: {list(cb_adapter.ARMS)}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    work = HERE / "work"
    work.mkdir(exist_ok=True)
    os.environ["CB_MESSAGES_URL"] = args.messages_url
    os.environ.setdefault("CB_API_KEY", "local")
    os.environ["CB_AGENT_MODEL"] = args.model
    os.environ["CB_WORK_ROOT"] = str(work)
    os.environ["CB_VENV_ROOT"] = str(work / "venvs")
    os.environ["CB_RESULTS_ROOT"] = str(out)
    py = args.python or (str(SHIM) if shutil.which("python3.9") and shutil.which("uv") else sys.executable)
    os.environ["CB_PYTHON"] = py
    cb = cb_adapter.load_harness(args.cache)
    from cb_data import ensure_data
    import e1_runner as R
    print(f"[cb] agent={cb.AGENT_MODEL} url={cb.MESSAGES_URL} venv-python={py}", flush=True)
    instances = [i for i in json.load(open(ensure_data("e1/instances.json"), encoding="utf-8"))
                 if i["instance_id"] not in EXCLUDE]
    if args.instance:
        wanted = set(args.instance)
        unknown = wanted - {i["instance_id"] for i in instances}
        if unknown:
            raise SystemExit(f"unknown instance id(s): {sorted(unknown)}")
        instances = [i for i in instances if i["instance_id"] in wanted]
    if args.limit:
        instances = instances[:args.limit]
    log_path = out / "episodes.jsonl"
    done = load_done(log_path)
    arms = sorted(arms, key=lambda a: a != "full")  # full first: the verification rounds compare against it
    for inst in instances:
        iid = inst["instance_id"]
        if ("*", iid, 0) in done:
            print(f"[cb] {iid}: dropped earlier", flush=True)
            continue
        todo = [(a, n) for a in arms for n in (1, *VERIFY_ROUNDS) if needs(done, a, iid, n)]
        if not todo:
            print(f"[cb] {iid}: all episodes already logged", flush=True)
            continue
        root0, venv = R.setup_instance(inst)
        f2p = R.resolve_f2p(inst, root0)
        H, _tlog_a, D, snap = R.phase_a_state(inst, root0, venv)
        print(f"[cb] {iid}: history {len(H)} msgs", flush=True)
        for arm in arms:
            for n in (1, *VERIFY_ROUNDS):
                if not needs(done, arm, iid, n):
                    continue
                rec = attempt_twice(R, arm, iid, H, D, snap, venv, f2p)
                if rec.get("dropped"):
                    append_record(log_path, rec)
                    done[("*", iid, 0)] = rec
                    break
                rec["round"] = n
                append_record(log_path, rec)
                done[(arm, iid, n)] = rec
                print(f"[cb] {iid}/{arm}/r{n}: pass={rec.get('pass')} start≈{rec.get('start_tokens_est')}tok "
                      f"wall={rec.get('wall_s')}s", flush=True)
            if ("*", iid, 0) in done:
                break
    return 0


def needs(done, arm, iid, n):
    """Whether episode (arm, iid, round n) still has to run: round 1 always; rounds 2-3 when round 1 differs from full."""
    if (arm, iid, n) in done:
        return False
    if n == 1:
        return True
    full, first = done.get(("full", iid, 1)), done.get((arm, iid, 1))
    return arm != "full" and full is not None and first is not None and first["pass"] != full["pass"]


def attempt_twice(R, arm, iid, H, D, snap, venv, f2p):
    """One episode, retried once on an endpoint or harness error; a second failure drops the instance (the plan)."""
    last_err = None
    for attempt in (1, 2):
        try:
            return run_arm(R, arm, iid, H, D, snap, venv, f2p)
        except Exception as exc:
            last_err = exc
            print(f"[cb] {iid}/{arm} attempt {attempt} failed: {exc}", file=sys.stderr, flush=True)
    return {"arm": arm, "instance": iid, "dropped": True, "error": str(last_err)[:500]}


if __name__ == "__main__":
    sys.exit(main())
