"""Private, synthetic externally witnessed batches. No host or live execution."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence as ev
import review_tasks as review


def batch():
    reg = ev.registry()
    agent = "agents/delivery-reviewer.agent.md"
    context = {"task":reg["task"], "host":"1"*64, "settings":"2"*64,
               "model":"local-example", "agent":agent}
    rows = []
    for case, (_, _, failures) in review.CASES.items():
        for profile in "ABCD":
            findings = list(failures) if profile == "C" else []
            turn = ev.digest([case, profile])
            rows.append({"case":case, "profile":profile, "turn":turn, "tokens":10,
                         "answer":{"decision":"revise" if findings else "accept", "findings":findings},
                         "witness":{"turn":turn, "request":reg["requests"][case][profile],
                                    "loaded":{agent:reg["versions"][agent], **reg["profiles"][profile]}}})
    return {"context":context, "rows":rows}


def encode(data):
    raw = json.dumps(data).encode()
    return sha256(raw).hexdigest(), raw


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.data = batch()

    def test_pinned_registry_and_exposure(self):
        reg = ev.registry()
        self.assertEqual(len(reg["versions"]), 51)
        self.assertEqual(reg["profiles"]["A"], {})
        self.assertEqual(len(reg["profiles"]["D"]), 3)
        self.assertEqual(len(set(v for p in reg["requests"].values() for v in p.values())), 24)
        key, raw = encode(self.data)
        ev.record(self.state, key, raw)
        ev.record(self.state, key, raw)
        result = ev.measure(self.state, key)
        self.assertEqual(result["context"], self.data["context"])
        self.assertEqual(result["agent_version"], reg["versions"][self.data["context"]["agent"]])
        self.assertEqual(result["profiles"]["A"]["passed"], 2)
        tdd = result["profiles"]["C"]
        self.assertEqual((tdd["passed"],tdd["n"],tdd["tokens"]), (6,6,60))
        self.assertAlmostEqual(tdd["interval"][0], .61, places=2)
        self.assertEqual(tdd["interval"][1], 1)
        self.assertNotIn("answer", json.dumps(result))

    def test_unknown_invocation_excluded_and_missing_tokens_visible(self):
        for row in self.data["rows"]:
            if row["profile"] == "B":
                row["witness"] = None
        self.data["rows"][2]["tokens"] = None
        key, raw = encode(self.data)
        ev.record(self.state, key, raw)
        profiles = ev.measure(self.state,key)["profiles"]
        self.assertEqual(profiles["B"]["n"],0)
        self.assertEqual(profiles["B"]["unknown"],6)
        self.assertIsNone(profiles["B"]["interval"])
        self.assertIsNone(profiles["C"]["tokens"])

    def test_refuse_bad_evidence_even_with_fresh_digest(self):
        for change in (lambda d:d["context"].update(task="other"),
                       lambda d:d["context"].update(model=" "),
                       lambda d:d["context"].update(agent="other"),
                       lambda d:d["rows"].pop(),
                       lambda d:d["rows"][0].update(profile="B"),
                       lambda d:d["rows"][0].update(model="other"),
                       lambda d:d["rows"][0].update(turn=d["rows"][1]["turn"]),
                       lambda d:d["rows"][1]["witness"].update(turn="3"*64),
                       lambda d:d["rows"][1]["witness"].update(loaded={}),
                       lambda d:d["rows"][1]["witness"].update(request="0"*64),
                       lambda d:d["rows"][1].update(tokens=True)):
            data = batch()
            change(data)
            with self.subTest(change=change), self.assertRaises(ValueError):
                ev.record(self.state,*encode(data))
        with self.assertRaises(ValueError):
            ev.record(self.state,"0"*64,encode(self.data)[1])

    def test_regrade_and_corruption(self):
        self.data["rows"][2]["answer"] = {"self_grade":"pass"}
        key, raw = encode(self.data)
        ev.record(self.state,key,raw)
        self.assertEqual(ev.measure(self.state,key)["profiles"]["C"]["passed"], 5)
        with closing(ev.database(self.state)) as db, db:
            db.execute("UPDATE cohorts SET body=?", (b"{}",))
        with self.assertRaises(ValueError):
            ev.measure(self.state,key)

    def test_compare_only_pairs_observed_in_both_batches(self):
        earlier = batch()
        for row in earlier["rows"]:
            row["turn"] = row["witness"]["turn"] = ev.digest(["earlier",row["turn"]])
            if row["profile"] == "C":
                row["answer"] = {"decision":"accept","findings":[]}
                row["tokens"] = 11
        earlier["rows"][2]["witness"] = None
        earlier["rows"][3]["tokens"] = None
        for data in (earlier,self.data):
            ev.record(self.state,*encode(data))
        view = ev.change(self.state,encode(earlier)[0],encode(self.data)[0])
        self.assertEqual(view["profiles"]["C"], {"paired":5,"unknown":1,"gains":3,"losses":0,"tokens":-5})
        self.assertIsNone(view["profiles"]["D"]["tokens"])
        self.assertEqual(view["profiles"]["B"]["gains"],0)

    def test_cannot_compare_different_settings_or_reuse_a_turn(self):
        first, raw = encode(self.data)
        ev.record(self.state,first,raw)
        for mismatch in (False,True):
            later = batch()
            later["rows"][1]["tokens"] = 11
            if mismatch:
                later["context"]["settings"] = "4"*64
                for row in later["rows"]:
                    row["turn"] = row["witness"]["turn"] = ev.digest(["next",row["turn"]])
            key, raw = encode(later)
            ev.record(self.state,key,raw)
            with self.assertRaises(ValueError):
                ev.change(self.state,first,key)

    def test_pilot_summary_rejects_extra_fields_and_numeric_checks(self):
        # Use the existing synthetic pilot fixture, never the operator's actual receipt.
        import test_compare
        sample = test_compare.CompareTests()
        sample.setUp()
        self.addCleanup(sample.doCleanups)

        def summary():
            return ev.pilot_support(test_compare.KEY, ev.digest([test_compare.KEY,sample.receipt]))

        with patch.object(ev.benchmark,"STATE",sample.state):
            sample.run_cli()
            self.assertEqual(summary()["decision"],"ABSTAIN")
            for obj, key, value in ((sample.receipt,"settings",{}), (sample.cases["C"],"task","T01"),
                                    (sample.cases["A"]["checks"],"format",1)):
                original = obj.copy()
                obj[key] = value
                self.assertEqual(sample.run_cli().returncode,1)
                with self.subTest(field=key), self.assertRaises(ValueError):
                    summary()
                obj.clear()
                obj.update(original)
