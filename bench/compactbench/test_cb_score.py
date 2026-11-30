"""Scoring and verification-round rules; no model calls. Run: python3 -m unittest discover -s bench/compactbench"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_cb  # noqa: E402
import score_cb  # noqa: E402


def write_log(records):
    tmp = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    tmp.write("\n".join(json.dumps(r) for r in records) + "\n")
    tmp.close()
    return tmp.name


class NeedsTest(unittest.TestCase):
    def test_rounds_two_and_three_run_only_when_round_one_differs_from_full(self):
        done = {("full", "a", 1): {"pass": True}, ("native", "a", 1): {"pass": False},
                ("recap6", "a", 1): {"pass": True}}
        self.assertTrue(run_cb.needs(done, "native", "a", 2))
        self.assertFalse(run_cb.needs(done, "recap6", "a", 2))
        self.assertFalse(run_cb.needs(done, "full", "a", 2))
        self.assertFalse(run_cb.needs(done, "native", "a", 1))
        self.assertTrue(run_cb.needs(done, "trim4k", "a", 1))
        self.assertFalse(run_cb.needs(done, "trim4k", "a", 2), "no round 1 yet")

    def test_load_done_keys_rounds_and_drops(self):
        log = write_log([{"arm": "full", "instance": "a", "pass": True},
                         {"arm": "native", "instance": "a", "pass": False, "round": 2},
                         {"arm": "recap6", "instance": "b", "dropped": True}])
        done = run_cb.load_done(Path(log))
        self.assertIn(("full", "a", 1), done)
        self.assertIn(("native", "a", 2), done)
        self.assertIn(("*", "b", 0), done)


class ScoreTest(unittest.TestCase):
    def test_categories_stable_damage_and_mcnemar(self):
        log = write_log([
            {"arm": "full", "instance": "a", "pass": True},
            {"arm": "native", "instance": "a", "pass": False},
            {"arm": "native", "instance": "a", "pass": False, "round": 2},
            {"arm": "native", "instance": "a", "pass": True, "round": 3},
            {"arm": "recap6", "instance": "a", "pass": True},
            {"arm": "full", "instance": "b", "pass": False},
            {"arm": "native", "instance": "b", "pass": False},
            {"arm": "recap6", "instance": "b", "pass": True},
            {"arm": "full", "instance": "c", "pass": True},
            {"arm": "native", "instance": "c", "dropped": True},
        ])
        report = score_cb.score(log)
        self.assertEqual(report["instances"], 2)
        self.assertEqual(report["dropped"], ["c"])
        native = next(r for r in report["arms"] if r["arm"] == "native")
        self.assertEqual((native["damaged"], native["stable_damage"], native["unsolved"]), (1, 1, 1))
        recap = next(r for r in report["arms"] if r["arm"] == "recap6")
        self.assertEqual((recap["preserved"], recap["rescued"], recap["pending"]), (1, 1, 0))
        self.assertEqual(report["mcnemar_recap6_vs_native"]["recap6_only"], 2)
        self.assertAlmostEqual(report["mcnemar_recap6_vs_native"]["p"], 0.5)

    def test_damage_without_rounds_two_and_three_is_pending(self):
        log = write_log([{"arm": "full", "instance": "a", "pass": True},
                         {"arm": "trim4k", "instance": "a", "pass": False}])
        trim = next(r for r in score_cb.score(log)["arms"] if r["arm"] == "trim4k")
        self.assertEqual((trim["damaged"], trim["stable_damage"], trim["pending"]), (1, 0, 1))

    def test_mcnemar_exact(self):
        self.assertEqual(score_cb.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(score_cb.mcnemar_exact(0, 6), 2 / 64)


if __name__ == "__main__":
    unittest.main()
