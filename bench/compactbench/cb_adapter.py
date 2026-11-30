"""Compact-Bench adapter: four continuation arms behind one compact(H, arm), at the harness's e1_xb.py:62 seam.

A wrapper over the pinned upstream clone (docs/compact-bench-plan.md): no upstream file is edited. The harness
modules come off sys.path, the recap6 prompt is injected into cb_common.PROMPTS at load time, and trim4k calls
smarter-compact's real trim (proxy/smarter_compact's process_request). Run through run_cb.py; tests in
test_cb_adapter.py."""
import copy
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
PROXY_ROOT = REPO_ROOT / "proxy"
DEFAULT_CACHE = Path(os.environ.get("CB_CACHE") or Path.home() / ".cache" / "compact-bench")
PINNED_COMMIT = "9dd9a3f5a91b2de5acdf56cee2fc0a4d16dcefc5"
ARMS = ("full", "native", "recap6", "trim4k")
# e1_runner.py:331 and run.py:77: the harness's continue message.
CONTINUE_MSG = "继续完成任务：确保修复生效并通过相关测试。"
# e1_xb.py:62: the harness's summary wrapper.
SUMMARY_LEAD = "The conversation so far has been compacted. What follows is the summary:\n\n"
RECAP_LEAD = "The conversation so far has been compacted. What follows is your recap:\n\n"
# The scratchpad's six section headings (docs/scratchpad.md); recap6 asks the model for exactly these.
RECAP6_HEADINGS = ("## Objective", "## Facts and decisions", "## Changes", "## Verification",
                   "## Dead ends", "## Remaining plan")
RECAP6_PROMPT = (
    "Your task is to create a detailed summary of the conversation so far, paying close attention to the user's "
    "explicit requests and your previous actions. This recap is the only context the continuation will see, so it "
    "must carry everything needed to finish the repair without the conversation: exact file paths, function and "
    "test names, commands run and their outcomes. Write exactly these six markdown sections, in this order, under "
    "these headings:\n" + "\n".join(RECAP6_HEADINGS)
)
# The plan's trim4k budget; the trim fires at it and lands under it.
TRIM_BUDGET_TOKENS = 4000

C = None  # cb_common, set by load_harness
R = None  # e1_runner, set by load_harness


def load_harness(cache=None):
    """Import the pinned upstream harness modules; the CB_* env must already point at the endpoint."""
    global C, R
    root = Path(cache or DEFAULT_CACHE)
    if not (root / "harness" / "cb_common.py").is_file():
        raise RuntimeError(f"compact-bench clone not found at {root}; run bench/compactbench/setup.sh first")
    if str(root / "harness") not in sys.path:
        sys.path.insert(0, str(root / "harness"))
    import cb_common
    import e1_runner
    cb_common.PROMPTS["recap6"] = RECAP6_PROMPT  # runtime injection; upstream files stay untouched
    C, R = cb_common, e1_runner
    return cb_common


def recap_missing(text):
    """The recap6 headings absent from text; empty when the recap has all six."""
    return [h for h in RECAP6_HEADINGS if h not in (text or "")]


def _summarize(fn, H, variant):
    """One summarizer call over H with the named PROMPTS variant, through the harness transport (or the fake)."""
    if C is None:
        load_harness()
    user = C.build_transcript(H) + "\n\n" + C.PROMPTS[variant]
    if fn is not None:
        return fn(C.AGENT_MODEL, user, "local")
    return C.summarize(C.AGENT_MODEL, user, C.key_for_model(C.AGENT_MODEL))


def trim_history(H, budget=TRIM_BUDGET_TOKENS):
    """smarter-compact's real trim over the raw frozen history; returns (messages, fired).

    Forced settings, per the plan's forced-trim arm: trim_at = trim_to = budget (the default thresholds never
    fire on these histories), trim_min_gain_tokens = 0 (the default 15000 would skip every trim here), and the
    standing instruction and scratchpad off (not part of the trim's own output)."""
    if str(PROXY_ROOT) not in sys.path:
        sys.path.insert(0, str(PROXY_ROOT))
    from smarter_compact import Settings, process_request
    settings = Settings(enabled=True, standing_instruction=False, scratchpad=False,
                         trim_at_tokens=budget, trim_at_by_model=False, trim_to_tokens=budget,
                         trim_to_by_model=False, trim_min_gain_tokens=0,
                         context_dir=Path(tempfile.mkdtemp(prefix="cb-trim-")))
    data = {"model": "compact-bench-trim4k", "messages": copy.deepcopy(H)}
    out = process_request(data, "anthropic_messages", settings)["messages"]
    return out, out != H


def compact(H, arm, summarize=None):
    """The continuation messages for one arm, built at the e1_xb.py:62 seam from the frozen history H."""
    if arm == "full":
        return [copy.deepcopy(m) for m in H] + [{"role": "user", "content": CONTINUE_MSG}]
    if arm == "native":
        s = _summarize(summarize, H, "claude")
        return [{"role": "user", "content": SUMMARY_LEAD + s}, {"role": "user", "content": CONTINUE_MSG}]
    if arm == "recap6":
        s = _summarize(summarize, H, "recap6")
        pad = f"<compact-scratchpad>\n{s}\n</compact-scratchpad>"
        return [copy.deepcopy(H[0]), {"role": "user", "content": RECAP_LEAD + pad},
                {"role": "user", "content": CONTINUE_MSG}]
    if arm == "trim4k":
        trimmed, _ = trim_history(H)
        return trimmed + [{"role": "user", "content": CONTINUE_MSG}]
    raise ValueError(f"unknown arm {arm!r}")
