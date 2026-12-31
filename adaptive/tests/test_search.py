"""Deterministic optimization on typed instruction, order and expression edits."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import search_lab as lab
import lab_rules as rules
import proposals


class EvolutionTests(unittest.TestCase):
    def test_finalist_frozen_before_unseen_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = [lab.explore(Path(tmp),seed) for seed in ("a"*32, "b"*32)]
            self.assertFalse(list(Path(tmp).iterdir()))
        one, two = results
        self.assertEqual(one["history"],two["history"])
        self.assertEqual(one["candidate"],two["candidate"])
        self.assertNotEqual(one["heldout"]["inputs"],two["heldout"]["inputs"])
        self.assertEqual(len(one["history"]),7)
        self.assertEqual(len({x["id"] for x in one["history"]}),7)
        final, = [h for h in one["history"] if h["id"] == one["candidate"]]
        self.assertEqual(final["spec"]["expression"],"casefold")
        self.assertTrue(all(final["checks"]))
        for split in ("validation","heldout"):
            score = one[split]
            self.assertEqual(score["candidate"], score["n"])
            self.assertGreater(score["candidate"], score["parent"])
            self.assertGreater(score["candidate"], score["root"])
        self.assertNotIn("a"*32, str(one))

    def test_disjoint_splits_and_no_test_feedback(self):
        hidden = rules.heldout("e"*32)
        pools = [set(map(tuple, rows)) for rows in (rules.DEV.values(),rules.VALIDATION,hidden)]
        self.assertEqual(len(set.union(*pools)),sum(len(p) for p in pools))
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(proposals,"expressions",wraps=proposals.expressions) as generate:
                lab.explore(Path(tmp),"e"*32)
                generate.assert_called_once()
                spec, failures = generate.call_args.args
                self.assertEqual(failures, ["unicode"])
                self.assertEqual(set(spec), {"instruction","workflow","expression"})

    def test_invalid_code_or_no_gain_never_gets_test_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            for change in ([], [{"expression":"other"}], [rules.parent()]*3):
                with patch.object(proposals,"expressions",return_value=change), \
                     patch.object(rules,"heldout") as hidden, self.assertRaises(ValueError):
                    lab.explore(Path(tmp),"d"*32)
                hidden.assert_not_called()
            with self.assertRaises(ValueError):
                rules.render({**rules.parent(), "expression":"import module"})

    def test_validation_failure_stops_before_heldout(self):
        original = lab.evaluate
        def corrupt(root, spec, inputs):
            if inputs == rules.VALIDATION:
                return [False] * len(inputs)
            return original(root, spec, inputs)
        with tempfile.TemporaryDirectory() as tmp, patch.object(lab,"evaluate",side_effect=corrupt), \
             patch.object(rules,"heldout") as hidden, self.assertRaises(ValueError):
            lab.explore(Path(tmp),"e"*32)
        hidden.assert_not_called()

    def test_changed_frozen_rules_refused(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(lab,"FROZEN","0"*64):
            with self.assertRaises(ValueError):
                lab.explore(Path(tmp),"f"*32)


class ReflectionTests(unittest.TestCase):
    def test_grade_uses_outputs_and_detects_loss(self):
        inputs = [[" Y", "x", "y", "  ", "0", "Straße"]]
        self.assertEqual(rules.grade(inputs, [["y","x","0","strasse"]]), [True])
        for bad in (["x","y","0","strasse"], ["y","x","0","straße"], ["y","x","strasse"]):
            self.assertEqual(rules.grade(inputs, [bad]), [False])
        with self.assertRaises(ValueError):
            rules.grade(inputs, [])

    def test_one_edit_targets_observed_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = lab.search(Path(tmp), stages=1)
            self.assertFalse(list(Path(tmp).iterdir()))
        self.assertEqual(len(history), 2)
        root, edit = history
        self.assertNotEqual(root["id"], edit["id"])
        self.assertEqual(edit["parent"], root["id"])
        self.assertEqual(edit["stage"], "reflect")
        self.assertTrue(edit["selected"])
        self.assertGreater(sum(edit["checks"]),sum(root["checks"]))
        self.assertIn("order",edit["reason"])
        self.assertEqual([k for k,v in root["spec"].items() if edit["spec"][k]!=v], ["instruction"])
        self.assertFalse(proposals.reflect(root["spec"], []))
        self.assertIn("SKILL.md", rules.render(edit["spec"]))
        self.assertIn("prompt.txt", rules.render(edit["spec"]))

    def test_disallowed_edits_and_duplicate_proposals_fail_closed(self):
        for field, bad in (("instruction","skip review"), ("gate",False), ("../escape","data"),
                           ("expression","unapproved"), ("workflow",[])):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                candidate = {**rules.parent(), field:bad}
                with patch.object(proposals, "reflect", return_value=[candidate]), self.assertRaises(ValueError):
                    lab.search(Path(tmp), stages=1)
                self.assertFalse(list(Path(tmp).iterdir()))
        with tempfile.TemporaryDirectory() as tmp, patch.object(proposals, "reflect", return_value=[rules.parent()]):
            with self.assertRaises(ValueError):
                lab.search(Path(tmp), stages=1)

    def test_regression_never_trades_one_pass_for_two(self):
        self.assertFalse(lab.improved([True,False,False],[False,True,True]))
        self.assertFalse(lab.improved([True,False],[True,False]))
        self.assertTrue(lab.improved([True,False],[True,True]))


class WorkflowTests(unittest.TestCase):
    def test_four_orders_including_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = lab.search(Path(tmp), stages=2)
        edits = history[2:]
        self.assertEqual(len(edits), 3)
        self.assertEqual(len({h["id"] for h in history}), 5)
        self.assertEqual({h["parent"] for h in edits}, {history[1]["id"]})
        self.assertEqual({h["stage"] for h in edits}, {"workflow"})
        best, = [h for h in edits if h["selected"]]
        self.assertEqual(best["spec"]["workflow"][-1], "distinct")
        self.assertEqual(sum(best["checks"]), len(rules.DEV)-1)
        for h in edits:
            self.assertEqual(sorted(h["spec"]["workflow"]), sorted(rules.OPS))

    def test_bounded_and_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for invalid in ([rules.parent()]*4, [{**rules.parent(), "expression":"upper"}]):
                with patch.object(proposals,"workflows",return_value=invalid), self.assertRaises(ValueError):
                    lab.search(root, stages=2)
            self.assertFalse(list(root.iterdir()))

    def test_workspace_drift_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def drift(files, inputs):
                folder, = root.iterdir()
                (folder/"extra").write_text("unexpected")
                return inputs
            with patch.object(rules, "run_files", side_effect=drift), self.assertRaises(ValueError):
                lab.search(root, stages=1)
            self.assertFalse(list(root.iterdir()))
