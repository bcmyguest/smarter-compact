"""After a trim the agent still sees its recent tool results: old mid-conversation system messages leave
(CONTEXT_SYSTEM_KEEP_TOKENS) and every result that fits the target stays whole (CONTEXT_CLEAR_FILL)."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from test_context_proxy import anth_request

from smarter_compact import Settings, process_request

HEAD = {"role": "system", "content": "# Environment\nproject rules"}
KEEP = 2000


def session(steps, chars=1500):
    """One long agentic turn as Claude Code sends it: hook output as a system message after every tool result."""
    msgs = [{"role": "user", "content": "Fix the failing build."}, HEAD]
    for i in range(steps):
        msgs += [{"role": "assistant", "content": [{"type": "tool_use", "id": f"t{i}", "name": "Read",
                                                    "input": {"file_path": f"/r/f{i}.py"}}]},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}",
                                               "content": f"file {i} " + "x" * 3000}]},
                 {"role": "system", "content": f"hook {i} " + "y" * chars}]
    return msgs


def hooks(view):
    return [m for m in view if m["role"] == "system" and str(m["content"]).startswith("hook")]


def whole_results(view):
    return sum(1 for m in view if m["role"] == "user" and "x" * 3000 in json.dumps(m["content"]))


class SystemReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def send(self, msgs, **kw):
        kw = {"trim_at_tokens": 80000, "trim_to_tokens": 40000, "standing_instruction": False,
              "scratchpad": False, "trim_min_gain_tokens": 0, "system_keep_tokens": KEEP, "context_dir": self.dir, **kw}
        return process_request(anth_request(msgs), "anthropic_messages", Settings(**kw))["messages"]

    def test_recent_results_keep_their_room(self):
        msgs = session(120)
        self.assertLessEqual(whole_results(self.send(msgs, system_keep_tokens=0)), 3)
        self.setUp()
        view = self.send(msgs)
        self.assertGreater(whole_results(view), 10)
        self.assertLess(len(json.dumps(hooks(view))), KEEP * 5)

    def test_newest_and_opening_system_messages_stay(self):
        msgs = session(120)
        view = self.send(msgs)
        self.assertIn(HEAD["content"], json.dumps(view[1]["content"]).encode().decode("unicode_escape"))
        self.assertEqual(hooks(view)[-1], msgs[-1])

    def test_released_text_is_saved_and_named_in_the_note(self):
        view = self.send(session(120))
        bid = re.search(r'Older system messages.*?smart_compact_get\(id=\\?"([^"\\]+)', json.dumps(view)).group(1)
        saved = next(self.dir.rglob(f"{bid}.txt")).read_text()
        self.assertIn("hook 0 ", saved)
        self.assertNotIn(HEAD["content"], saved)

    def test_view_is_byte_identical_until_the_next_trim(self):
        first = self.send(session(120))
        second = self.send(session(122))
        self.assertEqual(json.dumps(second[:len(first)]), json.dumps(first))

    def test_results_fill_the_target(self):
        msgs = [m for m in session(120) if m["role"] != "system"]
        fixed = self.send(msgs, clear_fill=False)
        self.setUp()
        filled = self.send(msgs)
        self.assertEqual(whole_results(fixed), 10)
        self.assertGreater(whole_results(filled), 15)
        self.assertLess(len(json.dumps(filled)), 40000 * 3)

    def test_huge_results_give_way(self):
        msgs = [m for m in session(120) if m["role"] != "system"]
        for m in msgs:
            if m["role"] == "user" and isinstance(m["content"], list):
                m["content"][0]["content"] += "z" * 90000
        self.assertEqual(whole_results(self.send(msgs, compress_over_tokens=0)), 2)

    def test_zero_keeps_every_system_message(self):
        self.assertEqual(len(hooks(self.send(session(120), system_keep_tokens=0))), 120)


if __name__ == "__main__":
    unittest.main()
