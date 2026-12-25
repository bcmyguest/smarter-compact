"""CONTEXT_SCRATCHPAD_MAX_CHARS, the recap restart without a threshold trim, and CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS."""

import copy
import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_context_proxy import SID, Base, headers  # noqa: E402

from smarter_compact.core import (  # noqa: E402
    RESTART_END, SCRATCHPAD_MAX_CHARS, process_request, recall_tool_names, recap_instruction, recap_restart_text,
    scratchpad_block, scratchpad_nudge,
)
from smarter_compact.settings import Settings  # noqa: E402

HAIKU = "claude-haiku-5-5"
RECAP_TAG = "<compact-recap-restart>"
NUDGE_TAG = "<compact-scratchpad-nudge>"
RESULT_CHARS = 5000  # about 2K tokens a step at the default 2.5 characters per token
LONG_PAD = "## Objective\nfix every bug\n\n## Remaining plan\n" + "\n".join(f"- bug {k}: cause not found" for k in range(300))
TASK = {"role": "user", "content": "THE TASK"}
FIX_Y = {"role": "user", "content": [{"type": "text", "text": "also fix Y"}]}
DONE = {"role": "assistant", "content": [{"type": "text", "text": "done"}]}
BAD_CAPS = ("", "0", "-1", "499", "50001", "12k", "1e4", "8000.0", "+8000", "٨٠٠٠")
MODULE = (Path(__file__).resolve().parents[2] / "plugin" / "lib" / "context-trim.mjs").as_uri()
TEXTS_JS = """
const m = await import(process.argv[1]);
const [sid, pad, cap, caps, models] = JSON.parse(process.argv[2]);
const names = m.recallToolNames([{ name: "smart_compact_scratchpad" }]);
const env = (e) => m.trimSettings({ HOME: "/nonexistent", ...e });
console.log(JSON.stringify([m.scratchpadNudge(sid, names, cap), m.recapInstruction(sid, names, cap),
  m.scratchpadBlock(pad, cap), m.recapRestartText(sid, pad, names, cap), m.RESTART_END,
  caps.map((c) => env({ CONTEXT_SCRATCHPAD_MAX_CHARS: c }).scratchpadMaxChars),
  models.map(([at, model]) => m.recapLimitFor(env({ CONTEXT_TRIM_AT_TOKENS: String(at) }), model))]));
"""


def step(k, size=RESULT_CHARS):
    """One tool exchange with a distinct result."""
    return [{"role": "assistant", "content": [{"type": "tool_use", "id": f"s{k}", "name": "Bash",
                                               "input": {"command": f"cat f{k}"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"s{k}",
                                          "content": f"file {k} " + chr(97 + k % 26) * size}]}]


def pad_step(pad):
    """The exchange in which the agent writes its pad."""
    return [{"role": "assistant", "content": [{"type": "tool_use", "id": "pad", "name": "smart_compact_scratchpad",
                                               "input": {"command": "create", "file_text": pad}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "pad", "content": "{\"chars\": 1}"}]}]


class LongNotesTests(Base):
    def send(self, msgs, model=HAIKU, **env):
        """The messages sent for msgs, under settings read from the environment a benchmark arm sets."""
        env = {"SMARTER_COMPACT_STATE_DIR": self.tmp.name, "CONTEXT_TRIM_AT_TOKENS": "95000",
               "CONTEXT_SCRATCHPAD_MAX_CHARS": "12000", "CONTEXT_COMPRESS_OVER_TOKENS": "0", **env}
        data = {"model": model, "system": [{"type": "text", "text": "S" * 40000}], "messages": copy.deepcopy(msgs),
                "tools": [{"name": "Bash"}, {"name": "smart_compact_scratchpad"}], **headers(SID)}
        return process_request(data, "anthropic_messages", Settings.from_env(env))["messages"]

    def recap(self, msgs, **kw):
        return self.send(msgs, CONTEXT_RECAP_RESTART="1", **kw)

    def grow(self, msgs, until, send, start=0):
        """Step by step until `until(view)`; the messages, and every view sent."""
        views = []
        for k in range(start, start + 60):
            msgs = [*msgs, *step(k)]
            views.append(send(msgs))
            if until(views[-1]):
                return msgs, views
        self.fail("never reached")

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

    def rewrites(self, views):
        """How many requests changed a message the request before had sent."""
        return sum(b[:len(a)] != a for a, b in zip(views, views[1:]))

    def test_a_cycle_restarts_from_a_long_pad_with_one_cache_rewrite(self):
        msgs, views = self.grow([{"role": "user", "content": "THE TASK"}], lambda v: RECAP_TAG in json.dumps(v),
                                self.recap)
        self.assertNotIn(NUDGE_TAG, json.dumps(views))  # the instruction is the cycle's only request for a pad
        self.pad(LONG_PAD)
        self.assertGreater(len(LONG_PAD), SCRATCHPAD_MAX_CHARS)
        msgs = [*msgs, *pad_step(LONG_PAD)]
        views.append(self.recap(msgs))
        restarted = views[-1]
        text = json.dumps(restarted[0], ensure_ascii=False)
        self.assertIn("THE TASK", text)
        self.assertIn(json.dumps(LONG_PAD)[1:-1], text)
        self.assertIn(json.dumps(RESTART_END)[1:-1], text)
        self.assertEqual(restarted[1:], msgs[-2:])  # the newest turn, unchanged
        self.assertNotIn(RECAP_TAG, json.dumps(restarted))
        for k in range(100, 105):
            msgs = [*msgs, *step(k)]
            views.append(self.recap(msgs))
        self.assertEqual(self.rewrites(views), 1)
        self.assertEqual(self.events("trim"), [])
        event, = self.events("recap_restart")
        self.assertGreaterEqual(event["tokens_before"], 95000)
        self.assertLess(event["tokens_before"], 109250)
        self.assertLess(event["tokens_after"], 25000)
        # The next cycle asks again and restarts again.
        msgs, more = self.grow(msgs, lambda v: RECAP_TAG in json.dumps(v), self.recap, start=200)
        self.pad(LONG_PAD + "\n- one more")
        more.append(self.recap([*msgs, *step(300)]))
        self.assertEqual(self.rewrites([views[-1], *more]), 1)
        self.assertEqual(len(more[-1]), 3)
        self.assertIn("one more", json.dumps(more[-1][0]))
        # Every dropped result stays stored, out of context.
        rows = [r for r in self.db_rows() if r["kind"] == "tool_result" and r["text"].startswith("file 1 ")]
        self.assertEqual([(r["in_context"], len(r["text"])) for r in rows], [(0, RESULT_CHARS + 7)])

    def test_the_restart_releases_old_system_messages_and_names_where_they_went(self):
        task = {"role": "user", "content": "THE TASK"}
        old = [m for k in range(30) for m in ({"role": "system", "content": f"hook {k} " + "h" * 2000}, *step(500 + k, 100))]
        msgs, views = self.grow([task, *old], lambda v: RECAP_TAG in json.dumps(v), self.recap)
        self.pad(LONG_PAD)
        msgs = [*msgs, *step(100)]
        views.append(self.recap(msgs))
        text = json.dumps(views[-1])
        self.assertIn("hook 0 ", text)  # before the agent's first reply: setup, kept
        self.assertNotIn("hook 2 ", text)
        self.assertIn("hook 29 ", text)
        self.assertIn("Older system messages", text)
        views.append(self.recap([*msgs, *step(101)]))
        self.assertEqual(self.rewrites(views), 1)

    def test_without_a_pad_write_the_wait_ends_in_one_ordinary_trim(self):
        msgs, views = self.grow([{"role": "user", "content": "THE TASK"}], lambda v: RECAP_TAG in json.dumps(v),
                                self.recap)
        for k in range(100, 104):
            msgs = [*msgs, *step(k, 500)]
            views.append(self.recap(msgs))
        self.assertEqual(len(self.events("trim")), 1)
        self.assertEqual(self.rewrites(views), 1)
        self.assertEqual(self.rewrites(views[:-1]), 0)  # held for three steps
        self.assertNotIn(RECAP_TAG, json.dumps(views[-1]))
        self.assertIn("smart_compact_search", json.dumps(views[-1]))

    def test_growth_past_the_bound_trims_at_once(self):
        msgs, _ = self.grow([{"role": "user", "content": "THE TASK"}], lambda v: RECAP_TAG in json.dumps(v), self.recap)
        view = self.recap([*msgs, *step(100, 60000)])
        event, = self.events("trim")
        self.assertGreaterEqual(event["tokens_before"], 100000)
        self.assertLess(event["tokens_after"], 95000)
        self.assertNotIn(RECAP_TAG, json.dumps(view))

    def test_a_model_of_unknown_window_trims_at_the_threshold(self):
        _, views = self.grow([{"role": "user", "content": "THE TASK"}], lambda v: RECAP_TAG in json.dumps(v),
                             lambda m: self.recap(m, model="gpt-x"))
        self.assertEqual(len(self.events("trim")), 1)

    def test_a_trailing_system_message_does_not_block_the_restart(self):
        tail = {"role": "system", "content": "reminder"}
        msgs, _ = self.grow([{"role": "user", "content": "THE TASK"}], lambda v: RECAP_TAG in json.dumps(v), self.recap)
        self.pad(LONG_PAD)
        self.recap([*msgs, *step(100), tail])
        self.assertEqual(len(self.events("recap_restart")), 1)

    def restart_after(self, msgs):
        """The view of the restart after the agent writes its pad, checked for tool pairs and a sticky next request."""
        self.pad(LONG_PAD)
        msgs = [*msgs, *pad_step(LONG_PAD)]
        view = self.recap(msgs)
        self.assertEqual(len(self.events("recap_restart")), 1)
        blocks = [b for m in view for b in (m["content"] if isinstance(m["content"], list) else [])]
        calls = [b["id"] for b in blocks if b["type"] == "tool_use"]
        self.assertEqual(calls, [b["tool_use_id"] for b in blocks if b["type"] == "tool_result"])
        self.assertEqual(self.recap([*msgs, *step(900)])[:len(view)], view)
        return view

    def test_a_restart_keeps_a_user_message_sent_with_the_pad_request(self):
        msgs, _ = self.grow([TASK], lambda v: RECAP_TAG in json.dumps(v), self.recap)
        shutil.rmtree(self.ctx)  # a fresh session whose first request over the threshold ends with the message
        msgs = [*msgs, DONE, FIX_Y]
        self.assertIn(RECAP_TAG, json.dumps(self.recap(msgs)[-1]))
        view = self.restart_after(msgs)
        self.assertEqual(view[1], FIX_Y)
        self.assertEqual(len(view), 4)

    def test_a_restart_keeps_every_user_message_sent_while_it_waits(self):
        msgs, _ = self.grow([TASK], lambda v: RECAP_TAG in json.dumps(v), self.recap)
        msgs = [*msgs, DONE, FIX_Y]
        self.recap(msgs)
        fix_z = {"role": "user", "content": [{"type": "text", "text": "and fix Z"}]}
        msgs = [*msgs, *step(100, 100), fix_z]
        self.recap(msgs)
        self.assertEqual(self.restart_after(msgs)[1:5], [FIX_Y, *step(100, 100), fix_z])

    def test_a_restart_keeps_an_unanswered_earlier_user_message_without_the_steps_since(self):
        old = {"role": "user", "content": "answered long ago"}
        msgs, _ = self.grow([TASK, *step(500), DONE, old, *step(501), DONE, FIX_Y], lambda v: RECAP_TAG in json.dumps(v),
                            self.recap)
        view = self.restart_after(msgs)
        self.assertEqual(view[1], FIX_Y)
        self.assertEqual(len(view), 4)
        self.assertNotIn("answered long ago", json.dumps(view))

    def test_a_restart_keeps_user_text_sent_with_a_tool_result_but_no_reminder(self):
        def noted(k, text):
            call, result = step(k, 100)
            return [call, {**result, "content": [*result["content"], {"type": "text", "text": text}]}]

        msgs, _ = self.grow([TASK, *step(500), *noted(501, "also fix Y"),
                             *noted(502, "<system-reminder>todo list</system-reminder>")],
                            lambda v: RECAP_TAG in json.dumps(v), self.recap)
        view = self.restart_after(msgs)
        self.assertEqual(view[1:3], noted(501, "also fix Y"))
        self.assertEqual(len(view), 5)

    def test_a_long_pad_rides_ordinary_trims_whole(self):
        self.pad(LONG_PAD)
        _, views = self.grow([{"role": "user", "content": "THE TASK"}], lambda v: "<compact-scratchpad>" in json.dumps(v),
                             self.send)
        self.assertIn(json.dumps(LONG_PAD)[1:-1], json.dumps(views[-1]))
        self.assertEqual([e["scratchpad_chars"] for e in self.events("trim")], [len(LONG_PAD)])

    def test_nudges_come_every_n_tokens_and_stay_byte_identical(self):
        def send(m):
            return self.send(m, CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS="20000")

        msgs, views = [{"role": "user", "content": "THE TASK"}], []
        for k in range(26):
            msgs = [*msgs, *step(k)]
            views.append(send(msgs))
        counts = [json.dumps(v).count(NUDGE_TAG) for v in views]
        self.assertEqual(counts, [0] * 9 + [1] * 10 + [2] * 7)
        self.assertEqual(self.rewrites(views), 0)
        # A pad write restarts the count at this request.
        self.pad(LONG_PAD)
        for k in range(26, 36):
            msgs = [*msgs, *step(k)]
            views.append(send(msgs))
        self.assertEqual(json.dumps(views[-1]).count(NUDGE_TAG), 2)
        self.assertEqual(self.rewrites(views), 0)

    def test_nudges_leave_the_restart_cycle_one_instruction_and_go_on_after_it(self):
        def send(m):
            return self.recap(m, CONTEXT_SCRATCHPAD_NUDGE_EVERY_TOKENS="20000")

        msgs, views = self.grow([{"role": "user", "content": "THE TASK"}], lambda v: RECAP_TAG in json.dumps(v), send)
        newest = json.dumps(views[-1][-1])
        self.assertIn(RECAP_TAG, newest)
        self.assertNotIn(NUDGE_TAG, newest)
        self.pad(LONG_PAD)
        msgs = [*msgs, *step(100)]
        views.append(send(msgs))
        self.assertNotIn(NUDGE_TAG, json.dumps(views[-1]))
        msgs, more = self.grow(msgs, lambda v: NUDGE_TAG in json.dumps(v), send, start=101)
        self.assertEqual(len(more), 10)
        more.append(send([*msgs, *step(200)]))
        self.assertEqual(self.rewrites([*views, *more]), 1)

    def test_invalid_caps_fall_back(self):
        for raw in BAD_CAPS:
            env = {"CONTEXT_SCRATCHPAD_MAX_CHARS": raw}
            self.assertEqual(Settings.from_env(env).scratchpad_max_chars, SCRATCHPAD_MAX_CHARS, raw)
        self.assertEqual(Settings.from_env({"CONTEXT_SCRATCHPAD_MAX_CHARS": " 12000 "}).scratchpad_max_chars, 12000)

    def test_restart_texts_keep_the_instruction_out_of_the_notes_and_resume_the_task(self):
        text = recap_instruction(SID, recall_tool_names(["smart_compact_scratchpad"]), 12000)
        self.assertIn("at most 12000 characters in all", text)
        for part in ("still open or not proven, by name", "the command that checked each", "exact next action",
                     "Select what the next steps need", "This instruction is not part of the task: keep it out of the notes",
                     "go on with the task"):
            self.assertIn(part, text)
        self.assertIn("Continue the task's open items now", RESTART_END)
        msgs, _ = self.grow([{"role": "user", "content": "THE TASK"}], lambda v: RECAP_TAG in json.dumps(v), self.recap)
        self.pad(LONG_PAD)
        note = self.recap([*msgs, *step(100)])[0]["content"][0]["text"]
        self.assertTrue(note.replace("</system-reminder>", "").rstrip().endswith(RESTART_END), note[-300:])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_plugin_agrees_at_a_raised_cap(self):
        caps = [*BAD_CAPS, "500", " 12000 ", "50000"]
        models = [(95000, HAIKU), (120000, HAIKU), (150000, "claude-sonnet-5"), (200000, "claude-opus-5"),
                  (333, "claude"), (95000, "gpt-x"), (95000, None)]
        out = subprocess.run(["node", "--input-type=module", "-e", TEXTS_JS, MODULE,
                              json.dumps([SID, LONG_PAD, 5000, caps, models])],
                             capture_output=True, check=True, encoding="utf-8").stdout
        names = recall_tool_names(["smart_compact_scratchpad"])
        limits = [Settings(trim_at_tokens=at).recap_limit_for(model) for at, model in models]
        self.assertEqual(limits, [100000, 138000, 168000, 200000, 382, 95000, 95000])
        self.assertEqual(json.loads(out), [
            scratchpad_nudge(SID, names, 5000), recap_instruction(SID, names, 5000), scratchpad_block(LONG_PAD, 5000),
            recap_restart_text(SID, LONG_PAD, names, 5000), RESTART_END,
            [Settings.from_env({"CONTEXT_SCRATCHPAD_MAX_CHARS": c}).scratchpad_max_chars for c in caps], limits])


if __name__ == "__main__":
    unittest.main()
