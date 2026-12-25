"""CONTEXT_TEST_OUTCOMES: a cleared test run keeps its outcome; the newest unresolved failed run stays whole.
Run: python3 -m unittest discover -s proxy/tests"""

import json
import math
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_context_proxy import SID, Base, anth_request  # noqa: E402
from test_keep_errors import results  # noqa: E402

from smarter_compact import Settings  # noqa: E402
from smarter_compact.compress import (  # noqa: E402
    MASK_PREFIX,
    OUTCOME_MAX_CHARS,
    blob_id,
    mask_placeholder,
    run_outcome,
)
from smarter_compact.tokens import estimate_prompt_tokens, request_chars  # noqa: E402

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "test-outcomes.json"
OK = ("ls", "ok " * 1000)


def fail(command="pytest -q", n=1, size=2500):
    return command, f"Exit code 1\n{'E   assert ' * (size // 11)}\nFAILED tests/a.py::t{n} - boom\n{n} failed, 3 passed in 0.10s"


def passing(command="pytest -q"):
    return command, "." * 600 + "\n4 passed in 0.10s"


def steps(calls):
    msgs = [{"role": "user", "content": [{"type": "text", "text": "the task"}]}]
    for k, (command, out) in enumerate(calls):
        msgs.append({"role": "assistant", "content": [
            {"type": "tool_use", "id": f"t{k}", "name": "Bash", "input": {"command": command}}]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{k}", "content": out}]})
    return msgs


class OutcomeTests(unittest.TestCase):
    def test_shared_fixture(self):
        # tests/test-outcomes.test.mjs checks the same file, so both implementations give identical text.
        for case in json.loads(FIXTURE.read_text(encoding="utf-8")):
            with self.subTest(case["name"]):
                self.assertEqual(mask_placeholder(case["text"], True), case["placeholder"])

    def test_outcomes(self):
        self.assertEqual(run_outcome(passing()[1]), ("4 passed in 0.10s", False, True))
        self.assertEqual(run_outcome(fail(n=2)[1]),
                         ("Exit code 1; 2 failed, 3 passed in 0.10s; FAILED tests/a.py::t2", True, False))
        self.assertEqual(run_outcome("Ran 12 tests in 0.1s\n\nFAILED (failures=2)"),
                         ("Ran 12 tests in 0.1s; FAILED (failures=2)", True, False))

    def test_a_pass_is_never_inferred(self):
        self.assertIsNone(run_outcome("all checks passed\nOK\n"))
        for text in ("no tests ran in 0.01s", "Ran 0 tests in 0.000s\n\nNO TESTS RAN", "ok  \tx\t0.1s [no tests to run]",
                     "3 skipped in 0.01s"):
            self.assertEqual(run_outcome(text)[1:], (False, False), text)
        self.assertEqual(run_outcome("Exit code 1\n4 passed in 0.10s")[1:], (True, False))

    def test_no_summary_or_off_keeps_the_old_placeholder(self):
        old = f'{MASK_PREFIX} smart_compact_get(id="{blob_id(OK[1])}") returns it]'
        self.assertEqual(mask_placeholder(OK[1], True), old)
        self.assertNotIn("Test outcome", mask_placeholder(fail()[1]))

    def test_cap(self):
        text = "".join(f"FAILED tests/a.py::t{k}_{'x' * 90}\n" for k in range(50)) + "50 failed in 1.00s"
        outcome = run_outcome(text)[0]
        self.assertLessEqual(len(outcome), OUTCOME_MAX_CHARS)
        self.assertTrue(outcome.startswith("50 failed in 1.00s; FAILED tests/a.py::t0_"))
        self.assertTrue(outcome.endswith(" more"))

    def test_vitest_errors_line_is_a_failure(self):
        text = " Test Files  2 passed (2)\n      Tests  9 passed (9)\n     Errors  1 error\n"
        self.assertEqual(run_outcome(text), ("Test Files 2 passed (2); Tests 9 passed (9); Errors 1 error", True, False))

    def test_one_megabyte_lines_finish(self):
        # A quadratic pass over any of these takes minutes; the limit only has to tell the two apart.
        n = 1_000_000
        start = time.monotonic()
        for run in (" ", "\r", "=", "1", "0"):
            self.assertIsNone(run_outcome(f"a{run * n}x"))
            if run != "\r":
                self.assertEqual(run_outcome(f"Tests: 1 {run * n}x total")[1:], (False, False))
        many = "".join(f"ok p{k} 0.1s\n" for k in range(n // 14))
        self.assertTrue(run_outcome(f"{many}FAIL\tz\t0.1s")[0].startswith("FAIL z 0.1s; ok p0 0.1s; "))
        self.assertLess(time.monotonic() - start, 60)

    def test_setting(self):
        self.assertTrue(Settings.from_env({}).test_outcomes)
        self.assertFalse(Settings.from_env({"CONTEXT_TEST_OUTCOMES": "0"}).test_outcomes)


class TrimTests(Base):
    def settings(self, **kw):
        for key, value in {"clear_keep_results": 1, "strip_old_reasoning": False, "dedup_results": False}.items():
            kw.setdefault(key, value)
        return super().settings(**kw)

    def view(self, calls, **kw):
        data = anth_request(steps(calls))
        full = math.ceil(request_chars(data["system"], data["tools"], data["messages"]) / 2.5)
        kw.setdefault("trim_at_tokens", full)
        kw.setdefault("trim_to_tokens", full)
        return self.run_req(data, **kw)["messages"]

    def thread(self):
        state = json.loads((self.ctx / "sessions" / f"{SID}.trim.json").read_text())
        return next(iter(state["threads"].values()))

    def test_cleared_run_keeps_its_outcome_and_its_blob(self):
        r = results(self.view([passing(), OK, OK]))
        self.assertEqual(r["t0"], mask_placeholder(passing()[1]) + "\nTest outcome: 4 passed in 0.10s")
        self.assertEqual((self.ctx / "blobs" / f"{blob_id(passing()[1])}.txt").read_text(), passing()[1])

    def test_newest_failed_run_stays_whole_and_earlier_messages_do_not_change(self):
        calls = [fail(n=1), fail(n=2), OK, OK]
        view = self.view(calls)
        r = results(view)
        self.assertEqual(r["t1"], calls[1][1])
        self.assertEqual(r["t0"], mask_placeholder(calls[0][1], True))
        self.assertEqual(self.thread()["keep_test"], "t1")
        # A pass between trims changes nothing already sent.
        again = self.view(calls + [passing()], trim_at_tokens=10_000_000)
        self.assertEqual(json.dumps(again[:len(view)]), json.dumps(view))

    def test_kept_until_the_same_command_passes(self):
        for command, whole in (("pytest -q tests/b.py", True), ("pytest  -q", False)):
            with self.subTest(command):
                self.ctx = self.ctx.with_name(f"ctx-{whole}")
                self.view([fail(), OK, OK])
                self.assertEqual(self.thread()["keep_test"], "t0")
                r = results(self.view([fail(), OK, OK, passing(command), OK, OK], trim_at_tokens=3000,
                                      trim_to_tokens=10_000))
                self.assertEqual(r["t3"], mask_placeholder(passing()[1], True))  # the second trim ran
                self.assertEqual(r["t0"], fail()[1] if whole else mask_placeholder(fail()[1], True))
                self.assertEqual(self.thread().get("keep_test"), "t0" if whole else None)

    def test_only_a_shell_test_command_is_kept(self):
        for command, whole in (("cat old.log", False), ("grep -n pytest old.log", False), ("cd a && pytest -q", True)):
            with self.subTest(command):
                self.ctx = self.ctx.with_name(f"ctx-shell-{len(command)}")
                calls = [fail(command, size=600), OK, OK]
                self.assertEqual(results(self.view(calls))["t0"] == calls[0][1], whole)
                self.assertEqual(self.thread().get("keep_test"), "t0" if whole else None)
        # A log shown after the run does not hide the run that can still pass.
        self.ctx = self.ctx.with_name("ctx-shell-both")
        calls = [fail(), fail("cat old.log", n=2), OK, OK]
        self.assertEqual(results(self.view(calls))["t0"], calls[0][1])
        self.assertEqual(self.thread()["keep_test"], "t0")

    def test_short_superseded_failures_keep_only_their_outcome(self):
        # CONTEXT_KEEP_ERRORS alone would keep all three whole.
        calls = [fail(n=1, size=600), fail(n=2, size=600), fail(n=3, size=600), OK, OK]
        r = results(self.view(calls))
        self.assertEqual([r[f"t{k}"] == calls[k][1] for k in range(3)], [False, False, True])
        self.ctx = self.ctx.with_name("ctx-off")
        r = results(self.view(calls, test_outcomes=False))
        self.assertEqual([r[f"t{k}"] == calls[k][1] for k in range(3)], [True, True, True])

    def test_off_gives_the_old_placeholder(self):
        r = results(self.view([fail(), OK, OK], test_outcomes=False))
        self.assertEqual(r["t0"], mask_placeholder(fail()[1]))

    def test_target_still_reached(self):
        for fill in (False, True):
            for size, whole in ((2500, True), (30000, False)):
                with self.subTest(fill=fill, size=size):
                    self.ctx = self.ctx.with_name(f"ctx-{fill}-{size}")
                    calls = [fail(size=size)] + [OK] * 12
                    data = anth_request(steps(calls))
                    context = request_chars(data["system"], data["tools"])
                    target = 6000
                    view = self.view(calls, trim_to_tokens=target, clear_fill=fill)
                    self.assertEqual(results(view)["t0"] == calls[0][1], whole)
                    self.assertEqual("keep_test" in self.thread(), whole)
                    note = len(self.thread()["note"])
                    tokens = estimate_prompt_tokens(context + request_chars(view) - note, None, "", 2.5)
                    self.assertLess(tokens, target)


if __name__ == "__main__":
    unittest.main()
