"""Unit tests for the Compact-Bench adapter's compact(): one per arm on a small fake H, no model calls.
The native and recap6 arms get an injected fake summarizer; they also need the upstream clone (setup.sh) and
skip without it. Run: python3 -m unittest discover -s bench/compactbench"""
import copy
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import cb_adapter  # noqa: E402

RECAP6_TEXT = ("## Objective\nfix coth\n## Facts and decisions\nsympy/functions\n## Changes\nrewrote coth\n"
               "## Verification\npytest passed\n## Dead ends\nrewrite via tanh failed\n## Remaining plan\ncommit")


def fake_h(exchanges=4, filler=400):
    """A frozen-history shape: one task message, then assistant tool_use / user tool_result exchanges."""
    msgs = [{"role": "user", "content": "fix the bug in math.py " + "x" * filler}]
    for k in range(exchanges):
        msgs.append({"role": "assistant", "content": [
            {"type": "text", "text": f"step {k}"},
            {"type": "tool_use", "id": f"tu{k}", "name": "run_command", "input": {"command": f"pytest t{k}"}}]})
        msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": f"tu{k}", "content": f"out {k} " + "o" * filler}]})
    return msgs


def fake_summarize(model, user_text, key):
    return RECAP6_TEXT


class FullArmTests(unittest.TestCase):
    def test_full_is_history_plus_continue(self):
        H = fake_h()
        msgs = cb_adapter.compact(copy.deepcopy(H), "full")
        self.assertEqual(msgs[:-1], H)
        self.assertEqual(msgs[-1]["content"], cb_adapter.CONTINUE_MSG)

    def test_unknown_arm_raises(self):
        with self.assertRaises(ValueError):
            cb_adapter.compact(fake_h(), "nope")


class Trim4kTests(unittest.TestCase):
    def test_small_history_stays_under_budget_untouched(self):
        H = fake_h()
        msgs = cb_adapter.compact(H, "trim4k")
        self.assertEqual(msgs[:-1], H)  # under the 4000-token budget: the trim has nothing to do
        self.assertEqual(msgs[-1]["content"], cb_adapter.CONTINUE_MSG)

    def test_forced_budget_drops_oldest_exchanges(self):
        H = fake_h()
        trimmed, fired = cb_adapter.trim_history(H, budget=200)
        self.assertTrue(fired)
        self.assertLess(len(trimmed), len(H))
        self.assertEqual(trimmed[0]["role"], "user")  # the task survives, carrying the trim note inline
        self.assertIn("fix the bug", json.dumps(trimmed[0], ensure_ascii=False))


@unittest.skipUnless((cb_adapter.DEFAULT_CACHE / "harness" / "cb_common.py").is_file(),
                     "compact-bench clone missing; run bench/compactbench/setup.sh")
class HarnessArmsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.C = cb_adapter.load_harness()

    def test_recap6_prompt_is_registered_with_six_headings(self):
        self.assertEqual(cb_adapter.recap_missing(self.C.PROMPTS["recap6"]), [])

    def test_native_is_summary_plus_continue(self):
        msgs = cb_adapter.compact(fake_h(), "native", summarize=fake_summarize)
        self.assertEqual(len(msgs), 2)
        self.assertTrue(msgs[0]["content"].startswith(cb_adapter.SUMMARY_LEAD))
        self.assertIn(RECAP6_TEXT, msgs[0]["content"])
        self.assertEqual(msgs[1]["content"], cb_adapter.CONTINUE_MSG)

    def test_recap6_is_task_scratchpad_continue(self):
        H = fake_h()
        msgs = cb_adapter.compact(H, "recap6", summarize=fake_summarize)
        self.assertEqual(len(msgs), 3)
        self.assertEqual(msgs[0], H[0])
        self.assertIn("<compact-scratchpad>", msgs[1]["content"])
        self.assertEqual(cb_adapter.recap_missing(msgs[1]["content"]), [])
        self.assertEqual(msgs[2]["content"], cb_adapter.CONTINUE_MSG)


if __name__ == "__main__":
    unittest.main()
