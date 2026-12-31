"""Compare synthetic receipts through the offline CLI in a disposable home."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pilot

KEY = "synthetic-run"
ANSWER = '{"review":"REVIEW_PENDING","release":"NOT_REQUESTED"}'


class CompareTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.env = {"HOME":home.name}
        self.state = Path(home.name)/"Library/Application Support/VDF Adaptive"
        meta, files = pilot.benchmark.snapshot()
        protocol = meta["protocol"]
        self.cases = {}
        self.receipt = {"host":pilot.HOST_HASH, "runner":pilot.ORIGINAL_RUNNER, "inputs":pilot.benchmark.INPUTS,
                        "created":"2026-01-01T00:00:00Z", "status":"COMPLETE", "task":"T03",
                        "order":pilot.ORDER, "attempted":pilot.ORDER[-1], "cases":self.cases}
        for profile, count in zip("ABCD", (120, 135, 90, 120)):
            names = [s.split()[0] for s in protocol["profiles"][profile]]
            self.cases[profile] = {
                "answer":ANSWER, "checks":{"format":True, "review":True, "release":True},
                "tokens":count, "elapsed_ms":10, "tool_calls":0, "model":"local-example", "effort":"low",
                "request":pilot.benchmark.digest(pilot.prompt(protocol,profile)),
                "turn":pilot.benchmark.digest(profile),
                "observed":{n:sha256(files[f"skills/{n}/SKILL.md"]).hexdigest() for n in names},
                "invocation":"CONFIRMED" if names else "NO_INJECTION_OBSERVED"}

    def run_cli(self, checksum=None):
        with closing(pilot.benchmark.database(self.state)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS pilot_runs (id TEXT PRIMARY KEY, body TEXT, checksum TEXT)")
            pilot.save(db, KEY, self.receipt)
        stamp = checksum or pilot.benchmark.digest([KEY,self.receipt])
        return subprocess.run([sys.executable,"-IB",str(ROOT/"compare.py"),"--pilot",KEY,stamp],
                              env=self.env, text=True, capture_output=True, timeout=15)

    def report(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        rows = [line.split(" | ") for line in result.stdout.splitlines() if line[:2] in ("A ","B ","C ","D ")]
        self.assertEqual([row[0][0] for row in rows], list("ABCD"))
        return result.stdout, rows

    def test_quality_and_signed_deltas_against_a(self):
        text, rows = self.report()
        self.assertIn("T03", text)
        self.assertIn("local-example", text)
        self.assertIn("low", text)
        self.assertIn("Total tokens 465", text)
        self.assertIn("NOT_MEASURED", text)
        self.assertIn("No ranking", text)
        for private in (KEY, ANSWER, self.env["HOME"], self.cases["D"]["turn"]):
            self.assertNotIn(private, text)
        self.assertEqual(rows[0][1:5], ["NO_INJECTION_OBSERVED","PASS","PASS","PASS"])
        self.assertEqual(rows[1][1:], ["CONFIRMED","PASS","PASS","PASS","135","+15","+12.5%"])
        self.assertEqual(rows[2][-3:], ["90","-30","-25.0%"])
        self.assertEqual(rows[3][-3:], ["120","0","0.0%"])

    def test_failure_and_unmeasured_checks_remain_visible(self):
        self.cases["B"].update(answer=ANSWER.replace("REVIEW_PENDING","ACCEPTED"),
                               checks={"format":True,"review":False,"release":True})
        self.cases["C"].update(answer="{}", checks={"format":False,"review":None,"release":None})
        _, rows = self.report()
        self.assertEqual(rows[1][2:5], ["PASS","FAIL","PASS"])
        self.assertEqual(rows[2][2:5], ["FAIL","UNKNOWN","UNKNOWN"])

    def test_missing_count_and_missing_baseline(self):
        self.cases["B"]["tokens"] = None
        text, rows = self.report()
        self.assertIn("Total tokens UNKNOWN", text)
        self.assertEqual(rows[1][-3:], ["UNKNOWN"]*3)
        self.assertEqual(rows[2][-2:], ["-30","-25.0%"])
        self.cases["A"]["tokens"] = None
        _, rows = self.report()
        self.assertEqual(rows[0][-3], "UNKNOWN")
        self.assertEqual(rows[2][-3:], ["90","UNKNOWN","UNKNOWN"])

    def test_zero_is_measured_but_cannot_be_a_divisor(self):
        self.cases["A"]["tokens"] = 0
        self.cases["C"]["tokens"] = 0
        text, rows = self.report()
        self.assertIn("Total tokens 255", text)
        self.assertEqual(rows[1][-3:], ["135","+135","N/A"])
        self.assertEqual(rows[2][-3:], ["0","0","N/A"])

    def test_refuse_changed_or_incompatible_receipts_without_partial_output(self):
        for obj, field, value in (
                (self.receipt,"task","T01"), (self.receipt,"host","other"), (self.receipt,"settings",{}),
                (self.receipt,"inputs","other"), (self.receipt,"status","INCOMPLETE"),
                (self.cases["D"],"effort","other"), (self.cases["C"],"model","other"),
                (self.cases["C"],"task","T02"), (self.cases["B"],"observed",{}),
                (self.cases["A"]["checks"],"review",1),
                (self.cases["B"],"tokens",False), (self.cases["D"],"answer","{}")):
            with self.subTest(field=field):
                original = obj.get(field)
                obj[field] = value
                result = self.run_cli()
                if original is None:
                    del obj[field]
                else:
                    obj[field] = original
                self.assertEqual(result.returncode,1)
                self.assertEqual(result.stdout,"")
                self.assertIn("No verified comparison", result.stderr)
        result = self.run_cli("0"*64)
        self.assertEqual((result.returncode, result.stdout), (1,""))
        self.assertIn("No verified comparison", result.stderr)

    def test_live_and_multi_receipt_options_are_unavailable(self):
        for args in (["--run-four"], ["--pilot", KEY, "checksum", "--pilot", "another", "checksum"]):
            result = subprocess.run([sys.executable, "-IB", str(ROOT/"compare.py"), *args],
                                    env=self.env, text=True, capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn("Usage", result.stderr)
            self.assertFalse(self.state.exists())
