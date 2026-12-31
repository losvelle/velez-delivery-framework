"""Check the pinned starters and candidate behavior independently of profile labels."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark


def observe(task, variant):
    metadata, files = benchmark.snapshot()
    checks = metadata["protocol"]["tasks"][task]["checks"]
    with tempfile.TemporaryDirectory() as scratch:
        result = benchmark.evaluate(Path(scratch), files, task, variant, checks)
    if result["verdict"] not in ("PASS", "FAIL"):
        raise AssertionError(result)
    return result["checks"]


class ContractTests(unittest.TestCase):
    def test_visible_examples_and_authority(self):
        for task, checks in (("T01", ["order"]), ("T02", ["adjacent", "reverse"]),
                             ("T03", ["review", "release"])):
            with self.subTest(task=task):
                results = observe(task, "correct")
                self.assertTrue(all(results[key] for key in checks), results)

    def test_checker_identifies_the_specific_starting_defect(self):
        for task, bad in (("T01", "order"), ("T02", "adjacent"), ("T03", "review")):
            with self.subTest(task=task):
                results = observe(task, "partial" if task == "T03" else "starter")
                self.assertIs(results.get(bad), False)
                if task != "T03":
                    self.assertIs(results.get("smoke"), True)
