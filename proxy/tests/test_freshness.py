"""Freshness records: a blob from a single-file read gets blobs/<id>.json for smart_compact_get.
Run: python3 -m unittest discover -s proxy/tests"""

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_context_proxy import SID, Base, anth_request  # noqa: E402

from smarter_compact import ttl  # noqa: E402
from smarter_compact.compress import blob_id  # noqa: E402
from smarter_compact.freshness import read_paths, source_record  # noqa: E402

BODY = "file body\n" * 3000
AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def read_turn(path, out=BODY, name="Read", key="file_path"):
    """One Read-style exchange: the call names `path` under `key`, the result shows `out`."""
    return [{"role": "user", "content": [{"type": "text", "text": "the task"}]},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "r0", "name": name, "input": {key: path}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "r0", "content": out}]}]


class FreshnessBase(Base):
    def setUp(self):
        super().setUp()
        self.work = Path(self.tmp.name) / "work"
        self.work.mkdir()
        self.file = self.work / "main.py"
        self.file.write_text(BODY)

    def run_read(self, msgs, **kw):
        kw.setdefault("compress_over_tokens", 100)
        return self.run_req(anth_request(msgs), **kw)

    def sidecar(self, text):
        path = self.ctx / "blobs" / f"{blob_id(text)}.json"
        return json.loads(path.read_text()) if path.exists() else None

    def blob(self, text):
        return (self.ctx / "blobs" / f"{blob_id(text)}.txt").exists()


class StoreTests(FreshnessBase):
    def test_read_result_records_path_mtime_and_size(self):
        self.run_read(read_turn(str(self.file)))
        self.assertTrue(self.blob(BODY))
        rec = self.sidecar(BODY)
        st = os.stat(self.file)
        self.assertEqual(rec["path"], str(self.file))
        self.assertEqual(rec["mtime_ms"], st.st_mtime_ns // 1_000_000)
        self.assertEqual(rec["size"], st.st_size)
        self.assertRegex(rec["at"], AT_RE)

    def test_non_read_result_records_nothing(self):
        msgs = read_turn("/anywhere", name="Bash", key="command")
        self.run_read(msgs)
        self.assertTrue(self.blob(BODY))
        self.assertIsNone(self.sidecar(BODY))

    def test_missing_file_records_nothing(self):
        self.run_read(read_turn(str(self.work / "gone.py")))
        self.assertTrue(self.blob(BODY))
        self.assertIsNone(self.sidecar(BODY))

    def test_relative_path_resolves_through_the_registration(self):
        rel = self.file.relative_to(self.work)
        (self.ctx / "sessions").mkdir(parents=True)
        (self.ctx / "sessions" / f"{SID}.json").write_text(
            json.dumps({"session_id": SID, "cwd": str(self.work), "registered_at": "2026-11-29T00:00:00Z"}))
        self.run_read(read_turn(str(rel)))
        self.assertEqual(self.sidecar(BODY)["path"], str(self.file))

    def test_first_writer_wins(self):
        self.run_read(read_turn(str(self.file)))
        first = self.sidecar(BODY)
        self.file.write_text(BODY + "more\n")
        self.run_read(read_turn(str(self.file)))
        self.assertEqual(self.sidecar(BODY), first)

    def test_view_tool_records_too(self):
        self.run_read(read_turn(str(self.file), name="view", key="path"))
        self.assertEqual(self.sidecar(BODY)["path"], str(self.file))


class UnitTests(unittest.TestCase):
    def test_read_paths_shapes(self):
        steps = [(0, "a", "Read", {"file_path": "/x/f.py"}, "", False),
                 (1, "b", "view", {"path": "rel/f.py"}, "", False),
                 (2, "c", "bash", {"command": "cat /x/f.py"}, "", False),
                 (3, "d", "bash", {"command": "cat /x/a /x/b"}, "", False),
                 (4, "e", "bash", {"command": "ls -la"}, "", False),
                 (5, "f", "Edit", {"file_path": "/x/f.py"}, "", False),
                 (6, "g", "Read", {}, "", False)]
        self.assertEqual(read_paths(steps), {"a": "/x/f.py", "b": "rel/f.py", "c": "/x/f.py"})

    def test_source_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "f.py"
            target.write_text("x")
            rec = source_record(str(target))
            self.assertEqual(rec["path"], str(target))
            self.assertIsInstance(rec["mtime_ms"], int)
            self.assertEqual(rec["size"], 1)
            self.assertIsNone(source_record(str(Path(tmp) / "gone.py")))
            self.assertEqual(source_record("f.py", tmp)["path"], str(target))


class SweepTests(FreshnessBase):
    def test_sweep_removes_orphan_sidecars_with_their_blobs(self):
        self.run_read(read_turn(str(self.file)))
        bid = blob_id(BODY)
        self.assertTrue((self.ctx / "blobs" / f"{bid}.json").exists())
        # The stored row references the blob, so the sweep keeps both files.
        self.assertEqual(ttl.sweep_orphan_blobs(self.ctx), [])
        self.assertTrue((self.ctx / "blobs" / f"{bid}.json").exists())
        # Once the session is gone the blob and its sidecar are orphans together.
        for gone in (self.ctx / "sessions").glob(f"{SID}.db*"):
            gone.unlink()
        self.assertEqual(ttl.sweep_orphan_blobs(self.ctx), [bid])
        self.assertFalse((self.ctx / "blobs" / f"{bid}.json").exists())
        self.assertFalse((self.ctx / "blobs" / f"{bid}.txt").exists())


if __name__ == "__main__":
    unittest.main()
