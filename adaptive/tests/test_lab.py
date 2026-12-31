"""Private study and human-gate rehearsals in disposable directories only."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lab


class LabTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.result = lab.run(self.state)
        self.key = self.result["id"]
        self.candidate = self.result["report"]["candidate"]
        self.root = self.result["report"]["history"][0]["id"]

    def decide(self, action, actor, target=None):
        return lab.decide(self.state,self.key,actor,f"{action} {self.key} {target or self.candidate}")

    def test_reopen_replay_and_no_auto_selection(self):
        self.assertEqual(self.result, lab.verify(self.state,self.key))
        self.assertEqual(self.result, lab.run(self.state))
        self.assertEqual(self.result["active"],self.root)
        self.assertEqual(self.result["status"],"REVIEW_PENDING")
        self.assertEqual(self.result["report"]["restored"],self.root)
        self.assertNotIn("seed", json.dumps(self.result))
        self.assertFalse(any(p.is_dir() for p in self.state.iterdir()))
        with self.assertRaises(ValueError):
            lab.verify(self.state, "0"*64)

    def test_roles_exact_target_replay_and_rollback(self):
        for action, actor, target in (("APPROVE","owner",None),("VERIFIED","generator",None),
                                      ("VERIFIED","evaluator",None),("VERIFIED","reviewer",self.root),
                                      ("VERIFIED"," ",None),("ROLLBACK","owner",self.root)):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.decide(action,actor,target)
        with self.assertRaises(ValueError):
            lab.decide(self.state,self.key,"reviewer",f"VERIFIED wrong {self.candidate}")
        reviewed = self.decide("VERIFIED","reviewer")
        self.assertEqual(reviewed["active"],self.root)
        self.assertEqual(reviewed["status"],"AWAITING_HUMAN_ACCEPTANCE")
        with self.assertRaisesRegex(ValueError, "reviewer cannot approve"):
            self.decide("APPROVE","reviewer")
        for action, actor in (("APPROVE","Reviewer"),("VERIFIED","second")):
            with self.assertRaises(ValueError):
                self.decide(action,actor)
        approved = self.decide("APPROVE","owner")
        self.assertEqual(approved["active"],self.candidate)
        self.assertEqual(lab.verify(self.state,self.key),approved)
        for actor, target in (("reviewer",self.root),("other",self.root),("owner",self.candidate)):
            with self.assertRaises(ValueError):
                self.decide("ROLLBACK",actor,target)
        previous = self.decide("ROLLBACK","owner",self.root)
        self.assertEqual(previous["active"],self.root)
        self.assertEqual(previous["status"],"ROLLED_BACK")
        self.assertEqual(len(previous["events"]),3)
        self.assertEqual(lab.run(self.state),previous)
        with self.assertRaises(ValueError):
            self.decide("APPROVE","owner")

    def test_rejection_is_final(self):
        state = self.decide("REJECT","owner")
        self.assertEqual(state["status"],"REJECTED")
        self.assertEqual(state["active"],self.root)
        with self.assertRaises(ValueError):
            self.decide("VERIFIED","reviewer")

    def test_materialized_files_follow_private_selection(self):
        self.assertEqual(lab.digest(self.result["active_files"]),self.root)
        self.assertEqual(lab.digest(self.result["proposed_files"]),self.candidate)
        self.decide("VERIFIED","reviewer")
        self.decide("APPROVE","owner")
        selected = lab.verify(self.state,self.key)
        self.assertEqual(selected["active_files"],self.result["proposed_files"])
        restored = self.decide("ROLLBACK","owner",self.root)
        self.assertEqual(restored["active_files"],self.result["active_files"])

    def test_missing_end_event_and_build_drift(self):
        self.decide("VERIFIED","reviewer")
        with patch.object(lab,"build",return_value="unknown"), self.assertRaises(ValueError):
            lab.verify(self.state,self.key)
        with closing(lab.database(self.state)) as db, db:
            db.execute("DELETE FROM decisions")
        with self.assertRaises(ValueError):
            lab.verify(self.state,self.key)

    def test_corrupt_study_cannot_authorize_even_after_review(self):
        self.decide("VERIFIED","reviewer")
        with closing(lab.database(self.state)) as db, db:
            db.execute("UPDATE studies SET report='{}'")
        with self.assertRaises(ValueError):
            self.decide("APPROVE","owner")

    def test_history_tamper_blocked(self):
        self.decide("VERIFIED","reviewer")
        with closing(lab.database(self.state)) as db, db:
            db.execute("UPDATE decisions SET actor='other'")
        with self.assertRaises(ValueError):
            lab.verify(self.state,self.key)

    def test_interruption_requires_explicit_resume_same_split(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with patch.object(lab.search_lab,"explore",side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    lab.run(path)
            with self.assertRaises(ValueError):
                lab.run(path)
            with closing(lab.database(path, read_only=True)) as db:
                seed, marker = db.execute("SELECT seed,report FROM studies").fetchone()
            self.assertIsNone(marker)
            result = lab.run(path,resume=True)
            self.assertEqual(result["status"],"REVIEW_PENDING")
            with closing(lab.database(path, read_only=True)) as db:
                self.assertEqual(db.execute("SELECT seed FROM studies").fetchall(),[(seed,)])
            with self.assertRaises(ValueError):
                lab.run(path,resume=True)

    def test_noninteractive_decisions_never_write(self):
        with tempfile.TemporaryDirectory() as home:
            state = Path(home)/"Library/Application Support/VDF Adaptive/label-lab"
            packet = lab.run(state)
            key = packet["id"]
            proc = subprocess.run([sys.executable,"-IB",str(Path(lab.__file__)),"decide",key,"reviewer"],
                                  env={"HOME":home},text=True,capture_output=True,timeout=10,
                                  input=f'VERIFIED {key} {packet["report"]["candidate"]}\n')
            self.assertNotEqual(proc.returncode,0)
            self.assertEqual(lab.verify(state,key),packet)
