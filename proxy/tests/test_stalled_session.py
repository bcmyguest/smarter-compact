"""Stalled sessions (CONTEXT_STALL_TRIMS, CONTEXT_STALL_STOP): trims in a row whose new tool results all repeat earlier
ones warn the agent in the trim note, or stop the session until a new user message."""

import asyncio
import copy
import json
import os
import shutil
import sqlite3
import subprocess
import types
import unittest
from contextlib import closing
from unittest import mock

from pad_writes import pad_exchange  # noqa: E402
from test_context_proxy import BIG, SID, Base, headers
from test_live_shape import _hook_module
from test_note_placement import REPO

from smarter_compact import Settings, process_request
from smarter_compact.core import SessionStopped, recall_tool_names, stall_text

WARNING = "You are repeating yourself: the last"
FILES = ("a", "b", "c")
ROUTES = {"anthropic": "anthropic_messages", "chat": "acompletion", "responses": "aresponses"}


def body(name):
    return f"file {name}\n" + f"{name} line\n" * 1000


def user(fmt, text):
    return {"role": "user", "content": [{"type": "text", "text": text}] if fmt == "anthropic" else text}


def exchanges(fmt, start, calls):
    """One tool exchange per (tool, args, result text[, is_error]); its call ids number from start."""
    out = []
    for i, (tool, args, text, *error) in enumerate(calls, start):
        cid = f"call_{i}"
        if fmt == "anthropic":
            out += [{"role": "assistant", "content": [{"type": "tool_use", "id": cid, "name": tool, "input": args}]},
                    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": cid, "content": text,
                                                  "is_error": bool(error)}]}]
        elif fmt == "chat":
            out += [{"role": "assistant", "content": None, "tool_calls": [
                        {"id": cid, "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}]},
                    {"role": "tool", "tool_call_id": cid, "content": text}]
        else:
            out += [{"type": "function_call", "call_id": cid, "name": tool, "arguments": json.dumps(args)},
                    {"type": "function_call_output", "call_id": cid, "output": text}]
    return out


def reads(fmt, start, names):
    return exchanges(fmt, start, [("read", {"n": name}, body(name)) for name in names])


def edit(path, text="ok", *error):
    return ("Edit", {"file_path": path, "old_string": "a", "new_string": "b"}, text, *error)


def bash(command, text=""):
    return ("bash", {"command": command}, text)


class Session:
    """A client that resends its whole history; each turn adds enough to force a trim."""

    def __init__(self, test, fmt="anthropic", **settings):
        self.test, self.fmt, self.calls = test, fmt, 0
        self.settings = {"trim_at_tokens": 8000, "trim_to_tokens": 4000, "dedup_results": False, **settings}
        self.tools = self.settings.pop("tools", [])
        self.items = [user(fmt, "Fix the build.")]

    def read(self, names=FILES):
        self.items += reads(self.fmt, self.calls, names)
        self.calls += len(names)
        return self

    def call(self, *calls):
        self.items += exchanges(self.fmt, self.calls, calls)
        self.calls += len(calls)
        return self

    def send(self, **settings):
        key = "input" if self.fmt == "responses" else "messages"
        data = {"model": "m", "tools": self.tools, key: copy.deepcopy(self.items), **headers()}
        out = process_request(data, ROUTES[self.fmt], self.test.settings(**{**self.settings, **settings}))
        return json.dumps(out[key])

    def stalled(self, trims, **settings):
        """The first trim and `trims` stalled ones; returns the last view."""
        view = self.read().read().send(**settings)
        for _ in range(trims):
            view = self.read().send(**settings)
        return view


class StallTests(Base):
    def events(self, kind):
        with closing(sqlite3.connect(self.ctx / "sessions" / f"{SID}.db")) as db:
            return db.execute("SELECT dropped FROM events WHERE kind = ?", (kind,)).fetchall()

    def test_warns_at_the_third_stalled_trim_in_every_format(self):
        for fmt in ROUTES:
            with self.subTest(fmt):
                self.setUp()
                s = Session(self, fmt)
                self.assertNotIn(WARNING, s.stalled(2))
                self.assertEqual(self.events("stall"), [])
                self.assertIn(f"{WARNING} 3 trims", s.read().send())
                self.assertEqual(len(self.events("trim")), 4)
                self.assertEqual(self.events("stall"), [(3,)])

    def test_new_content_resets(self):
        s = Session(self)
        s.stalled(2)
        self.assertNotIn(WARNING, s.read(("a", "new", "c")).send())
        s.read().send()
        self.assertNotIn(WARNING, s.read().send())
        self.assertIn(WARNING, s.read().send())

    def test_a_user_turn_resets_but_a_reminder_does_not(self):
        for text, warned in (("Try the other file.", False), ("<system-reminder>\nhook\n</system-reminder>", True)):
            with self.subTest(text):
                self.setUp()
                s = Session(self)
                s.stalled(2)
                s.items.append(user("anthropic", text))
                self.assertEqual(WARNING in s.read().send(), warned)

    def test_rewind_resets(self):
        s = Session(self)
        s.stalled(2)
        s.items = s.items[:-2] + reads("anthropic", 90, ("a",))
        self.assertNotIn(WARNING, s.read().send())

    def test_no_added_results_leaves_the_count(self):
        s = Session(self)
        s.stalled(2)
        s.items.append({"role": "assistant", "content": [{"type": "text", "text": "thinking aloud " * 4000}]})
        s.send(trim_at_tokens=6000, trim_to_tokens=3000)
        self.assertIn(f"{WARNING} 3 trims", s.read().send())

    def test_forced_trims_do_not_count(self):
        s = Session(self)
        s.stalled(2)
        self.force()
        self.assertNotIn(WARNING, s.read().send())
        self.assertIn(f"{WARNING} 3 trims", s.read().send())

    def test_images_count_as_new(self):
        s = Session(self)
        s.stalled(2)
        s.read()
        s.items[-1]["content"][0]["content"] = [{"type": "image", "source": {"type": "base64", "data": "AAAA"}}]
        self.assertNotIn(WARNING, s.send())

    def after(self, first, then, fmt="anthropic"):
        """Whether the third trim warns when the calls `then` follow two stalled trims and `first` opened the session."""
        self.setUp()
        s = Session(self, fmt).call(*first)
        s.stalled(2)
        return WARNING in s.call(*then).read().send()

    def test_a_new_successful_edit_resets_in_every_format(self):
        patch = "*** Begin Patch\n*** Update File: {}\n+x\n*** End Patch"
        cases = {"edit": (edit("/r/a"), edit("/r/b")),
                 "sed": (bash("sed -i s/a/b/ a.py"), bash("sed -i s/a/b/ b.py")),
                 "patch": tuple(("apply_patch", {"input": patch.format(p)}, "Done!") for p in ("a", "b"))}
        for fmt in ROUTES:
            for name, (old, new) in cases.items():
                with self.subTest(fmt, case=name):
                    self.assertFalse(self.after([old], [new], fmt))
                    self.assertTrue(self.after([old], [old], fmt))

    def test_a_new_read_only_or_unknown_call_with_known_text_does_not_reset(self):
        text = "one\ntwo"
        for new in (bash("sed -n 1,2p f", text), bash("head -n 2 f | cat", text), ("Read", {"file_path": "f", "limit": 2}, text),
                    ("mcp__x__update", {"id": 2}, text)):
            with self.subTest(new):
                self.assertTrue(self.after([bash("cat f", text)], [new]))

    def test_a_failed_edit_with_a_known_error_does_not_reset(self):
        self.assertTrue(self.after([edit("/r/a", "String not found", True)], [edit("/r/b", "String not found", True)]))
        for fmt in ROUTES:  # Chat and Responses carry no error flag: the text tells
            with self.subTest(fmt):
                self.assertTrue(self.after([edit("/r/a", "Error: no match")], [edit("/r/b", "Error: no match")], fmt))

    def test_zero_turns_it_off(self):
        self.assertNotIn(WARNING, Session(self, stall_trims=0).stalled(5))
        self.assertEqual(self.events("stall"), [])

    def test_note_is_byte_identical_between_trims(self):
        s = Session(self)
        first = s.stalled(3)
        s.items += [{"role": "assistant", "content": "ok"}, user("anthropic", "go on")]
        self.assertTrue(s.send(trim_at_tokens=BIG).startswith(first[:-1]))
        self.assertIn(WARNING, first)
        self.assertEqual(len(self.events("stall")), 1)

    def test_stop_refuses_until_a_user_message_in_every_format(self):
        for fmt in ROUTES:
            with self.subTest(fmt):
                self.setUp()
                s = Session(self, fmt, stall_stop=3)
                s.stalled(2)
                s.read()
                for _ in range(2):
                    with self.assertRaisesRegex(SessionStopped, r"CONTEXT_STALL_STOP=3\). Send a new user message"):
                        s.send()
                s.items.append(user(fmt, "Read d instead."))
                self.assertIn("Read d instead.", s.send())
                self.assertIn("d line", s.read(("d",)).send())
                s.read().send()
                self.assertEqual(self.events("stall_stop"), [(3,)])
                self.assertEqual(self.events("fail_open"), [])

    def test_stop_lifts_when_the_client_merges_the_user_text_into_the_tool_results(self):
        s = Session(self, stall_stop=1)
        with self.assertRaises(SessionStopped):
            s.stalled(1)
        s.items[-1]["content"].append({"type": "text", "text": "Read d instead."})
        self.assertIn("Read d instead.", s.send())

    def test_stop_works_with_the_warning_off(self):
        with self.assertRaises(SessionStopped):
            Session(self, stall_trims=0, stall_stop=2).stalled(2)

    def test_hook_answers_400(self):
        class HTTPException(Exception):
            def __init__(self, status_code, detail):
                self.status_code, self.detail = status_code, detail

        hook = _hook_module(self.tmp.name)
        env = {"SMARTER_COMPACT_STATE_DIR": self.tmp.name, "CONTEXT_STALL_STOP": "1", "CONTEXT_TRIM_AT_TOKENS": "8000",
               "CONTEXT_TRIM_TO_TOKENS": "4000", "CONTEXT_TRIM_MIN_GAIN_TOKENS": "0", "CONTEXT_DEDUP_RESULTS": "0",
               "CONTEXT_COMPRESS_OVER_TOKENS": "0"}
        s = Session(self)

        def call():
            data = {"model": "m", "messages": copy.deepcopy(s.items), **headers()}
            return asyncio.run(hook.handler.async_pre_call_hook(
                types.SimpleNamespace(request_route="/v1/messages"), None, data, "anthropic_messages"))

        fastapi = types.SimpleNamespace(HTTPException=HTTPException)
        with mock.patch.dict(os.environ, env), mock.patch.dict("sys.modules", fastapi=fastapi):
            s.read().read()
            call()
            s.read()
            with self.assertRaises(HTTPException) as raised:
                call()
        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("CONTEXT_STALL_STOP=1", raised.exception.detail)

    def test_the_count_survives_a_recap_restart(self):
        s = Session(self, stall_trims=1, recap_restart=True, scratchpad=True, tools=[{"name": "smart_compact_scratchpad"}])
        pad = "## Objective\nfix the build\n"
        s.items += pad_exchange(pad, "pad0")  # the same write again is no progress
        s.stalled(0)
        (self.ctx / "scratchpad").mkdir(parents=True, exist_ok=True)
        (self.ctx / "scratchpad" / f"{SID}.md").write_text(pad)
        s.items += pad_exchange(pad)
        self.assertIn("Your context restarted", s.read(("a",)).send())
        self.assertIn(f"{WARNING} 1 trims", s.read().read().read().read().send())

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_plugin_writes_the_same_warning(self):
        tools = [[], ["mcp__sc__smart_compact_search"], ["ToolSearch"]]
        script = ("import { recallToolNames, stallText } from './plugin/lib/context-trim.mjs';"
                  f"console.log(JSON.stringify({json.dumps(tools)}.map((t) => stallText('s1', 3, recallToolNames(t)))));")
        out = subprocess.run(["node", "--input-type=module", "-e", script], cwd=REPO, capture_output=True, text=True,
                             check=True, timeout=60)
        self.assertEqual(json.loads(out.stdout), [
            stall_text("s1", 3, recall_tool_names([{"name": n} for n in t])) for t in tools])

    def test_settings(self):
        read = lambda **env: (Settings.from_env(env).stall_trims, Settings.from_env(env).stall_stop)  # noqa: E731
        self.assertEqual(read(), (3, 0))
        self.assertEqual(read(CONTEXT_STALL_TRIMS="0", CONTEXT_STALL_STOP="5"), (0, 5))
        self.assertEqual(read(CONTEXT_STALL_TRIMS="-1", CONTEXT_STALL_STOP="x"), (0, 0))


if __name__ == "__main__":
    unittest.main()
