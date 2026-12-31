"""End-to-end checks of the trusted synthetic demonstration."""
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name) / "private"
        self.db = self.state / "evidence.sqlite3"

    def rows(self, query, *args):
        db = sqlite3.connect(self.db)
        try:
            return db.execute(query, args).fetchall()
        finally:
            db.close()

    def test_replay(self):
        status, first = benchmark.run(self.state)
        self.assertEqual(status, "MATCH")
        status, second = benchmark.run(self.state)
        self.assertEqual(status, "MATCH")
        self.assertNotEqual(first, second)
        self.assertEqual(benchmark.verify(self.state, first), benchmark.verify(self.state, second))
        rows = self.rows("SELECT profile, task, variant, evidence FROM attempts WHERE experiment=?", first)
        self.assertEqual(len(rows), 24)
        expected_bad = {"T01": ["zero"], "T02": ["empty", "reversed"], "T03": ["release", "review"]}
        seen = set()
        for profile, task, variant, data in rows:
            seen.add((profile, task, variant))
            record = json.loads(data)
            failures = sorted(k for k, passed in record["checks"].items() if not passed)
            self.assertEqual(failures, [] if variant == "correct" else expected_bad[task])
            self.assertEqual(record["verdict"], "PASS" if variant == "correct" else "FAIL")
            self.assertEqual(record["exit_code"], 0)
            self.assertGreaterEqual(record["elapsed_ms"], 0)
        self.assertEqual(seen, {(a, t, v) for a in "ABCD" for t in expected_bad
                                for v in ("correct", "partial")})
        meta = json.loads(self.rows("SELECT metadata FROM experiments WHERE id=?", first)[0][0])
        self.assertEqual(meta["invocation"], "NOT_RUN")
        self.assertIsNone(meta["model_tokens"])
        self.assertIsNone(meta["model_cost"])
        self.assertEqual(len(meta["registry"]), 51)
        self.assertNotIn(str(self.state).encode(), self.db.read_bytes())
        stdout = io.StringIO()
        with patch.object(benchmark, "STATE", self.state), patch.object(sys, "argv", ["demo", "--verify", first]):
            with contextlib.redirect_stdout(stdout), patch("benchmark.subprocess.run") as child:
                self.assertEqual(benchmark.main(), 0)
                child.assert_not_called()
        for term in ("24/24", "zero", "reversed", "release", "NOT_RUN", "NOT_MEASURED", "NOT_ESTABLISHED"):
            self.assertIn(term, stdout.getvalue())

    def test_mutated_answer_key_and_evaluator(self):
        for name in ("benchmark.json", "evaluator.py", "fixtures/T01/correct.py"):
            with self.subTest(name=name):
                original = Path.read_bytes

                def changed(path):
                    data = original(path)
                    if path == benchmark.ROOT / name:
                        return data + b" "
                    return data

                with patch.object(Path, "read_bytes", changed), patch("benchmark.subprocess.run") as start:
                    with self.assertRaisesRegex(ValueError, "INVALID"):
                        benchmark.run(self.state)
                    start.assert_not_called()

    def test_missing_malformed_and_forged_evidence(self):
        for output, status in [('{}', "INCOMPLETE"), ('bad', "INVALID"),
                               ('{"smoke":1}', "INVALID"), ('{"invoked":true}', "INVALID")]:
            with self.subTest(output=output):
                child = subprocess.CompletedProcess([], 0, stdout=output)
                with patch("benchmark.subprocess.run", return_value=child):
                    self.assertEqual(benchmark.run(self.state)[0], status)

    def test_ambiguous_or_empty_output(self):
        self.assertEqual(benchmark.grade('{"ok":false,"ok":true}', ["ok"])[0], "INVALID")
        self.assertEqual(benchmark.grade("", ["ok"])[0], "INCOMPLETE")

    def test_incomplete_matrix(self):
        metadata, _ = benchmark.snapshot()
        with self.assertRaisesRegex(ValueError, "matrix"):
            benchmark.normalized(metadata, [("A", "T01", "correct", {})] * 24)

    def test_workspace_violation(self):
        def writes_extra(*args, cwd, **kwargs):
            (cwd / "unauthorized").touch()
            return subprocess.CompletedProcess([], 0, stdout="{}")

        with patch("benchmark.subprocess.run", side_effect=writes_extra):
            self.assertEqual(benchmark.run(self.state)[0], "INVALID")

    def test_abort_is_durable(self):
        for error, reason in [(subprocess.TimeoutExpired("test", 10), "timeout"),
                              (KeyboardInterrupt(), "interrupted")]:
            with self.subTest(reason=reason):
                with patch("benchmark.subprocess.run", side_effect=error) as child:
                    status, key = benchmark.run(self.state)
                self.assertEqual(status, "INCOMPLETE")
                self.assertEqual(child.call_count, 1)
                self.assertEqual(child.call_args.kwargs["timeout"], 10)
                record, = self.rows("SELECT evidence FROM attempts WHERE experiment=?", key)
                self.assertEqual(json.loads(record[0])["reason"], reason)
                with self.assertRaises(ValueError):
                    benchmark.verify(self.state, key)

    def test_corrupted_readback(self):
        status, key = benchmark.run(self.state)
        self.assertEqual(status, "MATCH")
        db = sqlite3.connect(self.db)
        try:
            with db:
                db.execute("UPDATE attempts SET evidence='{}' WHERE profile='A'")
        finally:
            db.close()
        with self.assertRaisesRegex(ValueError, "INVALID"):
            benchmark.verify(self.state, key)

    def test_refuse_public_storage(self):
        self.state.symlink_to(benchmark.ROOT, target_is_directory=True)
        for directory in (self.state, benchmark.ROOT / "runs"):
            with self.subTest(directory=directory), patch("benchmark.sqlite3.connect") as connect:
                with self.assertRaises(ValueError):
                    benchmark.run(directory)
                connect.assert_not_called()
        self.assertFalse((benchmark.ROOT / "runs").exists())
