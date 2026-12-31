"""Synthetic controls for the offline T01 check. No sandbox or model launch."""
import errno
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark
import isolation


class IsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.metadata, cls.files = benchmark.snapshot()

    def setUp(self):
        self.calls = []
        host = patch.object(isolation, "host", return_value={"runtime": "synthetic"})
        host.start()
        self.addCleanup(host.stop)

    def sample(self, variant, items):
        self.calls.append((variant, items))
        result = list(dict.fromkeys(items))
        if variant == "partial" and 0 in result:
            result.remove(0)
        return {
            "source": sha256(self.files[f"adaptive/fixtures/T01/{variant}.py"]).hexdigest(),
            "input": items, "after": items.copy(), "result": result,
            "denied": {k: errno.EPERM for k in ("read", "write", "edit", "create", "bind", "fork")},
        }

    def test_original_outcomes_and_call_count(self):
        scores = isolation.assess(self.metadata, self.files, self.sample)
        good = dict(smoke=True, order=True, unchanged=True, empty=True, zero=True)
        self.assertEqual(scores, {"correct":good, "partial":{**good, "zero":False}})
        self.assertEqual(len(self.calls), 8)

    def test_bad_evidence_stops_before_the_next_fixture(self):
        for change in (lambda r: r.update(input=[]), lambda r: r.update(source="wrong"),
                       lambda r: r.update(result=[True, 2]), lambda r: r.update(result=[2, 1]),
                       lambda r: r.update(passed=True), lambda r: r["denied"].pop("read"),
                       lambda r: r["denied"].update(edit=errno.ENOENT),
                       lambda r: r["denied"].update(bind=True),
                       lambda r: r["denied"].update(fork=0)):
            def broken(variant, items):
                row = self.sample(variant, items)
                change(row)
                return row

            self.calls.clear()
            with self.subTest(change=change), self.assertRaises(ValueError):
                isolation.assess(self.metadata, self.files, broken)
            self.assertLessEqual(len(self.calls), 4)

    def test_mutation_and_false_positive_are_detected(self):
        def altered(variant, items):
            row = self.sample(variant, items)
            row["after"].reverse()
            return row

        def always_correct(variant, items):
            return {**self.sample(variant, items), "result": list(dict.fromkeys(items))}

        for observe in (altered, always_correct):
            with self.subTest(observe=observe), self.assertRaises(ValueError):
                isolation.assess(self.metadata, self.files, observe)

    def test_write_check_does_not_depend_on_read_access(self):
        # Stop at the first attempted write, before any filesystem action or fixture.
        class WriteAttempt(Exception):
            pass

        def attempt(path, mode):
            if mode == "rb":
                raise PermissionError(errno.EPERM, "denied")
            if mode == "r+b":
                self.fail("a read denial could be mistaken for a write denial")
            if mode == os.O_WRONLY:
                raise WriteAttempt
            self.fail("unexpected file operation")

        with patch("os.environ", {}), patch("resource.setrlimit"), patch("os.open", attempt):
            with self.assertRaises(WriteAttempt):
                exec(isolation.WORKER, {"open":attempt})

    def test_receipt_replays_only_complete_original_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(isolation, "trial", create=True,
                side_effect=lambda files, variant, items: self.sample(variant, items)) as child:
            state = Path(tmp)
            key = isolation.run(state)
            self.assertIsNotNone(key)
            saved = isolation.verify(state, key)
            self.assertEqual(child.call_count, 8)
            self.assertEqual(len(saved["rows"]), 8)
            for mutate in (lambda r: r.update(status="INCOMPLETE"), lambda r: r.update(host={}),
                           lambda r: r["rows"][0].update(after=[]), lambda r: r.update(created=None),
                           lambda r: r["rows"][0]["denied"].update(read=0),
                           lambda r: r["rows"].append(r["rows"][0]), lambda r: r["rows"].pop(),
                           lambda r: r["checks"]["partial"].update(zero=True)):
                bad = json.loads(json.dumps(saved))
                mutate(bad)
                with closing(benchmark.database(state)) as db, db:
                    db.execute("UPDATE isolation_probes SET body=?, checksum=?",
                               (benchmark.encode(bad), benchmark.digest([key, bad])))
                with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                    isolation.verify(state, key)
            self.assertEqual(child.call_count, 8)

    def test_timeout_or_missing_sandbox_never_retries(self):
        for error in (TimeoutError, FileNotFoundError, KeyboardInterrupt):
            with tempfile.TemporaryDirectory() as tmp, patch.object(isolation, "trial", create=True,
                    side_effect=error) as child:
                state = Path(tmp)
                with self.assertRaises(error):
                    isolation.run(state)
                self.assertEqual(child.call_count, 1)
                with closing(benchmark.database(state)) as db:
                    key, body = db.execute("SELECT id,body FROM isolation_probes").fetchone()
                self.assertEqual(json.loads(body)["status"], "INCOMPLETE")
                with self.assertRaises(ValueError):
                    isolation.verify(state, key)

    def test_output_is_strict_and_bounded(self):
        for data in (b"", b'{"v":1,"v":2}', b"{}\n{}", b"[" + b"0," * 1100 + b"0]"):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                isolation.collect(data)
