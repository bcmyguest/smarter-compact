"""CONTEXT_RECAP_RESTART: the instruction at the threshold, the restart to task + pad + tail, and the fallbacks."""

import copy
import json
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_context_proxy import SID, Base, anth_history, anth_request  # noqa: E402

from smarter_compact.core import NOTICE_MARKER, RESTART_LABEL, recap_instruction, recall_tool_names  # noqa: E402

INSTRUCTION_TAG = "<compact-recap-restart>"
PAD = "## Objective\nfix the flaky test\n\n## Remaining plan\nrewrite the fixture\n"
# anth_history(4) estimates over AT; the restart view (task + pad + newest turn) stays under it.
AT = 600


def ask(msgs, t):
    """msgs plus a new user question."""
    return [*msgs, {"role": "user", "content": [{"type": "text", "text": f"next {t}"}]}]


def reply(msgs, t):
    """msgs plus an assistant tool call and its result: the agent's next step."""
    return [*msgs, {"role": "assistant", "content": [{"type": "tool_use", "id": f"x{t}", "name": "Bash",
                                                      "input": {"command": f"ls {t}"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"x{t}", "content": f"res {t}"}]}]


def tool_pairs(view):
    """(tool_use ids, tool_result ids) a view carries."""
    calls, results = set(), set()
    for m in view:
        for b in m.get("content") or []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                calls.add(b["id"])
            elif b.get("type") == "tool_result":
                results.add(b["tool_use_id"])
    return calls, results


class RecapRestartTests(Base):
    def on(self, msgs, at=AT, **kw):
        request = anth_request(copy.deepcopy(msgs))
        request["tools"] = [{"name": "Bash"}, {"name": "smart_compact_scratchpad"}]
        base = dict(recap_restart=True, scratchpad=True, trim_at_tokens=at, trim_to_tokens=200)
        base.update(kw)
        return self.run_req(request, **base)

    def pad(self, text):
        (self.ctx / "scratchpad").mkdir(parents=True, exist_ok=True)
        (self.ctx / "scratchpad" / f"{SID}.md").write_text(text)

    def events(self, kind):
        conn = sqlite3.connect(self.ctx / "sessions" / f"{SID}.db")
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM events WHERE kind = ? ORDER BY id", (kind,))]
        finally:
            conn.close()

    def thread(self):
        return next(iter(json.loads((self.ctx / "sessions" / f"{SID}.trim.json").read_text())["threads"].values()))

    def test_flag_off_trims_plainly(self):
        steps = [ask(anth_history(4), 0)]
        steps.append(reply(steps[0], 1))
        steps.append(ask(steps[1], 2))
        got = []
        for j, msgs in enumerate(steps):
            if j == 1:
                self.force()
            got.append(json.dumps(self.on(msgs, recap_restart=False), sort_keys=True))
        self.assertNotIn("recap", "".join(got))
        self.assertIn("NOT in your context", "".join(got))  # the plain pointer note
        self.assertEqual(self.events("recap_restart"), [])
        self.assertGreaterEqual(len(self.events("trim")), 1)

    def test_below_the_threshold_sends_nothing(self):
        msgs = anth_history(2)
        on = self.on(msgs, scratchpad_nudge_at=0.99)
        self.assertIn(NOTICE_MARKER, on["system"].pop()["text"])  # the notice is the only difference from off
        on = json.dumps(on, sort_keys=True)
        self.assertNotIn(INSTRUCTION_TAG, on)
        self.ctx = Path(self.tmp.name) / "off"
        off = json.dumps(self.on(msgs, recap_restart=False, scratchpad_nudge_at=0.99), sort_keys=True)
        self.assertEqual(on, off)

    def test_threshold_sends_the_instruction_and_arms_the_restart(self):
        out = self.on(ask(anth_history(4), 0))
        dumped = json.dumps(out)
        self.assertIn(INSTRUCTION_TAG, dumped)
        noted = [b["text"] for m in out["messages"] if isinstance(m.get("content"), list)
                 for b in m["content"] if isinstance(b, dict) and INSTRUCTION_TAG in str(b.get("text", ""))]
        self.assertEqual(len(noted), 1)
        self.assertIn(recap_instruction(SID, recall_tool_names(["smart_compact_scratchpad"])), noted[0])
        self.assertEqual(len(self.events("trim")), 1)
        self.assertEqual(self.events("recap_restart"), [])
        thread = self.thread()
        self.assertIn("recap", thread)
        self.assertIn("cut_fp", thread)

    def test_next_request_after_the_pad_write_restarts(self):
        msgs = ask(anth_history(4), 0)
        self.on(msgs)
        self.pad(PAD)
        nxt = reply(msgs, 1)
        view = self.on(nxt)["messages"]
        dumped = json.dumps(view)
        # The task with the pad note, the user message sent with the request, the open call and its result.
        self.assertEqual(len(view), 4)
        self.assertEqual(view[0]["content"][1:], msgs[0]["content"])
        self.assertEqual(view[1:], nxt[-3:])
        self.assertIn(RESTART_LABEL, dumped)
        self.assertIn("fix the flaky test", dumped)
        for gone in ("question 1", "question 2", "question 3", "out 2"):
            self.assertNotIn(gone, dumped)
        events = self.events("recap_restart")
        self.assertEqual(len(events), 1)
        self.assertGreater(events[0]["tokens_before"], events[0]["tokens_after"])
        self.assertGreater(events[0]["dropped"], 0)

    def test_the_open_tool_call_keeps_its_result(self):
        msgs = ask(anth_history(4), 0)
        self.on(msgs)
        self.pad(PAD)
        view = self.on(reply(msgs, 1))["messages"]
        calls, results = tool_pairs(view)
        self.assertEqual(calls, results)
        self.assertEqual(calls, {"x1"})

    def test_a_plain_user_tail_keeps_task_and_tail(self):
        msgs = ask(anth_history(4), 0)
        self.on(msgs)
        self.pad(PAD)
        nxt = ask(msgs, 1)
        view = self.on(nxt)["messages"]
        self.assertEqual(len(view), 3)
        self.assertEqual(view[0]["content"][1:], msgs[0]["content"])
        self.assertEqual(view[1:], nxt[-2:])
        self.assertIn("fix the flaky test", json.dumps(view))
        self.assertEqual(tool_pairs(view), (set(), set()))

    def test_no_pad_write_falls_back_to_the_trim(self):
        msgs = ask(anth_history(4), 0)
        self.on(msgs)
        nxt = reply(msgs, 1)
        dumped = json.dumps(self.on(nxt))
        self.assertEqual(self.events("recap_restart"), [])
        # The crossing's trim stands: older turns are gone, the newest exchange stays.
        self.assertNotIn("question 1", dumped)
        self.assertIn("question 0", dumped)
        self.assertIn("res 1", dumped)
        self.assertNotIn("recap", self.thread())
        # A pad written after the turn does not restart: the mark is cleared.
        self.pad(PAD)
        self.on(ask(nxt, 2))
        self.assertEqual(self.events("recap_restart"), [])

    def test_empty_pad_falls_back(self):
        msgs = ask(anth_history(4), 0)
        self.on(msgs)
        self.pad("  \n")
        dumped = json.dumps(self.on(reply(msgs, 1)))
        self.assertEqual(self.events("recap_restart"), [])
        self.assertNotIn("question 1", dumped)
        self.assertIn("res 1", dumped)

    def test_one_restart_per_crossing(self):
        msgs = ask(anth_history(4), 0)
        self.on(msgs)
        self.pad(PAD)
        nxt = reply(msgs, 1)
        restarted = self.on(nxt)["messages"]
        self.assertEqual(len(self.events("recap_restart")), 1)
        # Below the threshold the restart re-renders byte for byte and no second restart fires.
        grown = ask(nxt, 2)
        again = self.on(grown)["messages"]
        self.assertEqual(len(self.events("recap_restart")), 1)
        self.assertEqual(again[:len(restarted)], restarted)
        self.assertEqual(again[-1], grown[-1])
        # Crossing again sends a fresh instruction; a new pad write restarts again.
        crossed = reply([*grown, {"role": "user", "content": [{"type": "text", "text": "x" * 4000}]}], 3)
        self.assertIn(INSTRUCTION_TAG, json.dumps(self.on(crossed)))
        self.assertEqual(len(self.events("recap_restart")), 1)
        self.pad(f"{PAD}\nmore\n")
        out = self.on(ask(crossed, 4))
        self.assertEqual(len(self.events("recap_restart")), 2)
        self.assertIn("more", json.dumps(out))


if __name__ == "__main__":
    unittest.main()
