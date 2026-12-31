"""Decision support only. Evidence and automatic invocation stay separate."""
from pathlib import Path
import tempfile
import unittest
from test_evidence import batch, encode, ev


class RoutingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.data = batch()

    def route(self, **kwargs):
        key, raw = encode(self.data)
        ev.record(self.state,key,raw)
        scope = kwargs.pop("scope", ev.digest(self.data["context"]))
        return ev.route(self.state,key,scope,**kwargs)

    def test_clear_advisory_only(self):
        result = self.route()
        self.assertEqual(result["decision"], "RECOMMEND")
        self.assertEqual(result["profile"], "C")
        self.assertEqual(result["gain"], 4)
        self.assertEqual(result["tokens"], 60)
        self.assertEqual(result["invocation"], "NOT_RUN")
        self.assertEqual(self.route(manual="B")["decision"], "MANUAL")
        self.assertEqual(self.route(manual="B")["profile"], "B")

    def test_scope_and_budget(self):
        for k in self.data["context"]:
            mismatch = ev.digest({**self.data["context"], k:"different"})
            with self.subTest(field=k):
                self.assertEqual(self.route(scope=mismatch)["decision"], "ABSTAIN")
        self.assertEqual(self.route(max_tokens=59)["decision"], "ABSTAIN")
        self.data["rows"][2]["tokens"] = None
        self.assertEqual(self.route(max_tokens=60)["decision"], "ABSTAIN")

    def test_unknown_witness_tie_and_regression(self):
        self.data["rows"][2]["witness"] = None
        self.assertEqual(self.route()["decision"], "ABSTAIN")
        self.data = batch()
        for row in self.data["rows"]:
            if row["profile"] == "B":
                row["answer"] = next(r["answer"] for r in self.data["rows"]
                                     if r["case"] == row["case"] and r["profile"] == "C")
        self.assertEqual(self.route()["decision"], "ABSTAIN")
        self.data = batch()
        self.data["rows"][6]["answer"] = {"decision":"revise","findings":["empty"]}
        self.assertEqual(self.route()["decision"], "ABSTAIN")

    def test_small_gain_is_not_enough(self):
        for row in self.data["rows"]:
            if row["case"] != "R01":
                row["answer"] = {"decision":"accept","findings":[]}
        self.assertEqual(self.route()["decision"], "ABSTAIN")
