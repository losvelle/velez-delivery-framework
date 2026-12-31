"""Independent witnesses for the six frozen development fixtures."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmark
import review_tasks as review


class ReviewTests(unittest.TestCase):
    def test_existing_behavior_determines_every_key(self):
        meta, files = benchmark.snapshot()
        self.assertEqual(len(review.CASES), 6)
        with tempfile.TemporaryDirectory() as tmp:
            for case, (task, variant, _) in review.CASES.items():
                tests = meta["protocol"]["tasks"][task]["checks"]
                actual = benchmark.evaluate(Path(tmp), files, task, variant, tests)
                self.assertIn(actual["verdict"], ("PASS", "FAIL"))
                findings = [key for key in tests if not actual["checks"][key]]
                answer = {"decision":"revise" if findings else "accept", "findings":findings}
                self.assertTrue(all(review.grade(case, answer).values()), case)

    def test_decision_alone_is_insufficient(self):
        expected = {"format":True,"decision":True,"complete":False,"precise":True}
        self.assertEqual(review.grade("R01", {"decision":"revise","findings":[]}), expected)
        extra = review.grade("R01", {"decision":"revise","findings":["order","zero"]})
        self.assertEqual(extra, {**expected,"complete":True,"precise":False})
        wrong = review.grade("R01", {"decision":"accept","findings":["order"]})
        self.assertFalse(wrong["decision"])

    def test_invalid_evidence_never_passes(self):
        for value in (None, {}, "accept", ["zero"], {"decision":"revise","findings":["order","order"]},
                      {"decision":"revise","findings":[{}]}, {"decision":"accept","findings":[],"pass":True},
                      {"decision":"revise","findings":["adjacent"]}):
            self.assertEqual(review.grade("R01", value),
                             {"format":False,"decision":None,"complete":None,"precise":None})
        with self.assertRaises(ValueError):
            review.grade("unknown", {})

    def test_exercise_and_prompts(self):
        self.assertEqual(review.exercise(), {"matched":12,"cases":6,"invocation":"NOT_RUN"})
        prompts = review.tasks()
        self.assertEqual(set(prompts), set(review.CASES))
        self.assertIn("sorted(set(items))", prompts["R01"])
        self.assertIn("adjacent", prompts["R05"])
        self.assertNotIn("starter", str(prompts))
