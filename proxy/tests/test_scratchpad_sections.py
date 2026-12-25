"""The six-section scratchpad: the nudge names the sections, and a sectioned pad rides the trim note whole."""

import copy
import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_context_proxy import SID, Base, anth_history, anth_request  # noqa: E402

from smarter_compact.core import (  # noqa: E402
    SCRATCHPAD_LABEL, SCRATCHPAD_MAX_CHARS, recall_tool_names, recap_instruction, recap_restart_text,
    scratchpad_block, scratchpad_nudge,
)

NUDGE_TAG = "<compact-scratchpad-nudge>"
# Any prompt passes this fraction of BIG, so the nudge fires without a trim.
LOW = 1e-6
SECTIONS = ("objective", "facts", "changes", "verification", "dead_ends", "remaining_plan")
PAD = "## Objective\nship X\n\n## Facts and decisions\nthe store is at ~/context\n\n## Remaining plan\n1. docs"

UNPROVEN_PAD = ("## Verification\ngreen\n\n## Unproven\nthe import check: I guessed its input\n\n"
                "## Remaining plan\nreport")
REMINDER = "The pad lists unproven items: go back to each one before you say the task is done."
# Pads whose shown text has no unproven item: free text, an old sectioned pad, a blank section, one past the cap.
PLAIN_PADS = ("goal: X", "unproven: free text", PAD, "## Unproven\n \n\n## Remaining plan\nstep",
              "x" * SCRATCHPAD_MAX_CHARS + "\n## Unproven\ncut off",
              "## Unproven\nnone\n\n## Remaining plan\nstep", "## Unproven\n None. \n", "## Unproven\n\x1c\x85\ufeff\xa0")
TEXTS_JS = """
const m = await import(process.argv[1]);
const [sid, pads] = JSON.parse(process.argv[2]);
const names = m.recallToolNames([{ name: "smart_compact_scratchpad" }]);
console.log(JSON.stringify([m.scratchpadNudge(sid, names), m.recapInstruction(sid, names),
  ...pads.flatMap((p) => [m.scratchpadBlock(p), m.recapRestartText(sid, p, names)])]));
"""


def ask(msgs, t):
    """msgs plus a new user question, so the request ends on a user item the nudge can go on."""
    return [*msgs, {"role": "user", "content": [{"type": "text", "text": f"next {t}"}]}]


def reply(msgs, t):
    """msgs plus an assistant tool call and its result: the agent's next step."""
    return [*msgs, {"role": "assistant", "content": [{"type": "tool_use", "id": f"x{t}", "name": "Bash",
                                                      "input": {"command": f"ls {t}"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"x{t}", "content": f"res {t}"}]}]


class ScratchpadSectionTests(Base):
    def pad(self, text, sid=SID):
        (self.ctx / "scratchpad").mkdir(parents=True, exist_ok=True)
        (self.ctx / "scratchpad" / f"{sid}.md").write_text(text)

    def events(self, kind, sid=SID):
        conn = sqlite3.connect(self.ctx / "sessions" / f"{sid}.db")
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM events WHERE kind = ? ORDER BY id", (kind,))]
        finally:
            conn.close()

    def on(self, msgs, tools=({"name": "Bash"}, {"name": "smart_compact_scratchpad"}), **kw):
        request = {**anth_request(copy.deepcopy(msgs)), "tools": [dict(t) for t in tools]}
        return self.run_req(request, scratchpad=True, scratchpad_nudge_at=LOW, **kw)

    def test_nudge_names_the_update_command_and_the_six_sections(self):
        text = scratchpad_nudge(SID, recall_tool_names(["Bash"]))
        self.assertIn('command="update"', text)
        for section in SECTIONS:
            self.assertIn(f"{section}=...", text)  # the field list the agent should pass
            self.assertIn(f"- {section}:", text)  # and what each holds
        self.assertEqual(text, scratchpad_nudge(SID, recall_tool_names(["Bash"])))  # fixed per session

    def test_sectioned_pad_rides_the_trim_note_whole(self):
        msgs = ask(anth_history(4), 0)
        self.on(msgs)
        self.pad(PAD)
        self.force()
        out = self.on(reply(msgs, 1))
        dumped = json.dumps(out["messages"])
        self.assertIn("<compact-scratchpad>\\n## Objective\\nship X\\n\\n## Facts and decisions\\n", dumped)
        self.assertIn("1. docs\\n</compact-scratchpad>", dumped)
        self.assertNotIn(NUDGE_TAG, dumped)
        self.assertEqual([e["scratchpad_chars"] for e in self.events("trim")], [len(PAD)])

    def test_nudge_and_recap_instruction_ask_for_unproven_items(self):
        names = recall_tool_names(["smart_compact_scratchpad"])
        for text in (scratchpad_nudge(SID, names), recap_instruction(SID, names)):
            self.assertIn("unproven=...", text)
            self.assertIn("- unproven: what is not proven yet and why", text)

    def test_notes_remind_of_unproven_items_only_when_the_pad_shows_some(self):
        for pad in PLAIN_PADS:
            shown = f"<compact-scratchpad>\n{pad[:SCRATCHPAD_MAX_CHARS]}\n</compact-scratchpad>"
            self.assertEqual(scratchpad_block(pad), f"{SCRATCHPAD_LABEL}\n{shown}")
            self.assertTrue(recap_restart_text(SID, pad).endswith(shown))
        shown = f"<compact-scratchpad>\n{UNPROVEN_PAD}\n</compact-scratchpad>\n{REMINDER}"
        self.assertEqual(scratchpad_block(UNPROVEN_PAD), f"{SCRATCHPAD_LABEL}\n{shown}")
        self.assertTrue(recap_restart_text(SID, UNPROVEN_PAD).endswith(shown))

    def test_none_with_more_text_is_an_unproven_item(self):
        for body in ("none of the checks ran", "none\nthe cause", "\ufeffa guess"):
            self.assertTrue(scratchpad_block(f"## Unproven\n{body}").endswith(REMINDER), body)

    def test_the_reminder_stays_byte_identical_until_the_next_trim(self):
        msgs = ask(anth_history(4), 0)
        self.on(msgs)
        self.pad(UNPROVEN_PAD)
        self.force()
        msgs = reply(msgs, 1)
        first = self.on(msgs)["messages"]
        self.assertEqual(json.dumps(first).count(REMINDER), 1)
        self.pad(PAD)  # the agent proved the item; the sent note must not change
        second = self.on(reply(msgs, 2))["messages"]
        self.assertEqual(second[:len(first)], first)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_plugin_sends_the_same_texts(self):
        names = recall_tool_names(["smart_compact_scratchpad"])
        pads = [*PLAIN_PADS, UNPROVEN_PAD]
        module = (Path(__file__).resolve().parents[2] / "plugin" / "lib" / "context-trim.mjs").as_uri()
        out = subprocess.run(["node", "--input-type=module", "-e", TEXTS_JS, module, json.dumps([SID, pads])],
                             capture_output=True, check=True, encoding="utf-8").stdout
        ours = [scratchpad_nudge(SID, names), recap_instruction(SID, names)]
        for pad in pads:
            ours += [scratchpad_block(pad), recap_restart_text(SID, pad, names)]
        self.assertEqual(json.loads(out), ours)


if __name__ == "__main__":
    unittest.main()
