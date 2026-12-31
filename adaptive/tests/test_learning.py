"""Foreground personal memory, entirely in disposable homes."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

COMMAND = str(Path(__file__).resolve().parents[1]/"learn.py")


class LearningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root/"home"
        self.home.mkdir()
        self.a = self.root/"alpha-private"
        self.b = self.root/"beta-private"
        for p in (self.a,self.b):
            (p/".git").mkdir(parents=True)
        self.state = self.home/"Library/Application Support/VDF Adaptive"
        self.file = self.state/"learning.sqlite3"

    def cli(self, *args, project=None, fail=False, terminal=False):
        if terminal:
            import pty
            master, slave = pty.openpty()
            self.addCleanup(os.close,master)
            self.addCleanup(os.close,slave)
        result = subprocess.run([sys.executable, "-IB", COMMAND, *args], env={"HOME":str(self.home)},
                                stdin=slave if terminal else subprocess.DEVNULL, cwd=project or self.a,
                                capture_output=True, text=True, timeout=12)
        self.assertEqual(result.returncode == 0, not fail, (args,result.stdout,result.stderr))
        self.assertNotIn("Traceback",result.stderr)
        if fail:
            self.assertEqual(result.stdout,"")
            return result.stderr
        self.assertEqual(result.stderr,"")
        return result.stdout

    def test_no_effect_until_enabled_then_single_store(self):
        self.assertIn("off",self.cli("status"))
        self.assertIn("off",self.cli("recall","fix"))
        self.cli("record","fix","one",fail=True)
        self.assertFalse(self.state.exists())
        for p in (self.a,self.a,self.b):
            self.assertIn("on", self.cli("enable",project=p))
            self.assertEqual(list(p.iterdir()),[p/".git"])
        self.assertEqual(list(self.state.iterdir()),[self.file])
        if os.name == "posix":
            for p in (self.state,self.file):
                self.assertFalse(p.stat().st_mode & 0o077)

    def test_subdirectory_and_nested_repo_are_scoped(self):
        self.cli("enable")
        sub = self.a/"src"
        sub.mkdir()
        self.assertIn("on", self.cli("status",project=sub))
        (sub/".git").write_text("gitdir: elsewhere")
        self.assertIn("off", self.cli("status",project=sub))
        self.assertIn("on", self.cli("--project",str(self.a),"status",project=self.b))
        self.assertIn("off", self.cli("status",project=self.b))

    def test_isolation_is_explicit_and_cannot_silently_split_history(self):
        self.cli("enable")
        self.cli("enable","--isolated",fail=True)
        self.assertIn("isolated",self.cli("enable","--isolated",project=self.b))
        self.assertIn("isolated",self.cli("status",project=self.b))
        self.assertEqual(len(list(self.state.glob("*.sqlite3"))),2)
        self.cli("enable","--personal",project=self.b,fail=True)

    def test_fail_closed_in_project_and_unsafe_storage(self):
        (self.home/".git").mkdir()
        self.cli("enable",fail=True)
        self.assertFalse(self.file.exists())
        (self.home/".git").rmdir()
        self.state.mkdir(parents=True,mode=0o700)
        other = self.root/"other"
        other.write_text("intact")
        self.file.symlink_to(other)
        self.cli("enable",fail=True)
        self.assertEqual(other.read_text(),"intact")
        self.file.unlink()
        self.state.rmdir()
        self.state.symlink_to(self.a,target_is_directory=True)
        self.cli("enable",fail=True)
        self.assertEqual(list(self.a.iterdir()),[self.a/".git"])

    def test_newer_or_unrelated_storage_is_never_reset(self):
        self.cli("enable")
        db = sqlite3.connect(self.file)
        db.execute("PRAGMA user_version=999")
        db.close()
        before = self.file.read_bytes()
        self.cli("enable",fail=True)
        self.assertEqual(before,self.file.read_bytes())
        self.file.unlink()
        db = sqlite3.connect(self.file)
        db.execute("CREATE TABLE unrelated (data)")
        db.close()
        self.file.chmod(0o600)
        before = self.file.read_bytes()
        self.cli("enable",fail=True)
        self.assertEqual(before,self.file.read_bytes())

    def test_reported_work_is_idempotent_private_and_not_verified(self):
        self.cli("enable")
        args = ("record","fix","SECRET-17","--skill","tdd","--lesson","boundary",
                "--passed","12","--failed","0","--tokens","0","--model","local-example",
                "--elapsed-ms","30","--fixes","2")
        self.assertIn("pending",self.cli(*args))
        self.cli(*args)
        self.assertIn("1 recorded",self.cli("status"))
        self.cli("record","docs","SECRET-17",fail=True)
        info = self.cli("show","SECRET-17")
        self.assertIn("UNKNOWN",info)
        self.assertIn("tdd",info)
        self.assertIn("local-example",info)
        self.assertIn("Tokens 0",info)
        self.assertNotIn("SECRET-17",info)
        self.assertNotIn("SECRET-17".encode(),self.file.read_bytes())
        self.assertNotIn(str(self.a).encode(),self.file.read_bytes())
        self.assertNotIn("boundary",self.cli("recall","fix"))
        self.cli("record","fix","sample")
        self.assertIn("Tokens UNKNOWN",self.cli("show","sample"))

    def test_unsafe_or_incomplete_inputs_leave_no_rows(self):
        self.cli("enable")
        for args in (("--skill","made-up"), ("--lesson","anything free-form"),
                     ("--passed","1"), ("--failed","2"), ("--tokens","-1"),
                     ("--tokens","9999999999999999999999"), ("--model","private prompt text"),
                     ("--skill","tdd","--skill","tdd")):
            with self.subTest(args=args):
                self.cli("record","fix","item",*args,fail=True)
        self.assertIn("0 recorded",self.cli("status"))

    def test_parallel_replays_increment_once(self):
        self.cli("enable")
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda key:self.cli("record","fix",key), ["one","one","one","two"]))
        self.assertIn("2 recorded",self.cli("status"))

    def test_local_takeaways_and_regression_correction(self):
        self.cli("enable")
        self.cli("record","fix","abc","--lesson","boundary","--passed","10","--failed","0")
        self.cli("review","abc","accepted",fail=True)
        self.cli("review","abc","accepted",terminal=True)
        output = self.cli("recall","fix")
        self.assertIn("boundary",output)
        self.assertIn("1 accepted",output)
        self.assertNotIn("boundary",self.cli("recall","docs"))
        self.cli("review","abc","regression",terminal=True)
        self.assertIn("1 regression",self.cli("recall","fix"))
        self.cli("record","fix","bad","--passed","0","--failed","2")
        self.cli("review","bad","accepted",terminal=True,fail=True)
        self.cli("review","bad","rework","--share",terminal=True,fail=True)

    def test_sharing_needs_both_ends_and_exposes_no_metadata(self):
        self.cli("enable")
        self.cli("enable","--personal",project=self.b)
        self.cli("record","fix","private-tag","--lesson","rounding","--model","secret-model")
        self.cli("review","private-tag","accepted",terminal=True)
        self.assertNotIn("rounding", self.cli("recall","fix",project=self.b))
        self.cli("show","private-tag",project=self.b,fail=True)
        self.cli("review","private-tag","accepted","--share",terminal=True)
        self.assertNotIn("Personal", self.cli("recall","fix"))
        tip = self.cli("recall","fix",project=self.b)
        self.assertIn("rounding",tip)
        for token in ("secret-model","private-tag",self.a.name,"1 accepted"):
            self.assertNotIn(token,tip)
        self.cli("enable",project=self.b)
        self.assertNotIn("rounding",self.cli("recall","fix",project=self.b))
        self.cli("enable","--personal",project=self.b)
        self.cli("review","private-tag","rework",terminal=True)
        self.assertNotIn("rounding",self.cli("recall","fix",project=self.b))
        self.cli("review","private-tag","rework","--share",terminal=True)
        self.cli("disable")
        self.assertNotIn("rounding",self.cli("recall","fix",project=self.b))
        self.cli("enable")
        self.assertNotIn("rounding",self.cli("recall","fix",project=self.b))

    def test_disable_and_forget_are_scoped(self):
        for p in (self.a,self.b):
            self.cli("enable",project=p)
            self.cli("record","fix","item",project=p)
        self.cli("disable")
        self.assertIn("off",self.cli("recall","fix"))
        self.cli("record","fix","next",fail=True)
        self.cli("show","item",fail=True)
        self.cli("forget",terminal=True,fail=True)
        self.cli("forget","--confirm",fail=True)
        self.cli("forget","--confirm",terminal=True)
        self.assertIn("off",self.cli("status"))
        self.assertIn("0 recorded",self.cli("enable"))
        self.assertIn("1 recorded",self.cli("status",project=self.b))

    def test_isolated_records_never_shared(self):
        self.cli("enable","--isolated")
        self.cli("record","review","one","--lesson","scope")
        self.cli("review","one","accepted","--share",terminal=True,fail=True)
        self.cli("review","one","accepted",terminal=True)
        self.assertIn("scope",self.cli("recall","review"))
        self.assertFalse(self.file.exists())

    def test_bounded_summary(self):
        self.cli("enable")
        for tag in ("boundary","rounding","scope","ordering"):
            self.cli("record","fix",tag,"--lesson",tag)
            self.cli("review",tag,"rework",terminal=True)
        result = self.cli("recall","fix")
        self.assertLessEqual(len(result),600)
        self.assertLessEqual(result.count("- "),3)

    def test_status_distinguishes_shared_records_and_personal_recall(self):
        self.cli("enable","--personal")
        self.assertIn("personal lessons enabled",self.cli("status"))
        self.cli("record","fix","one","--lesson","boundary")
        self.cli("review","one","rework","--share",terminal=True)
        self.assertIn("1 shared",self.cli("status"))
        self.cli("enable")
        self.assertIn("1 shared",self.cli("status"))
        self.cli("review","one","rework",terminal=True)
        self.assertIn("0 shared",self.cli("status"))

    def test_an_empty_model_is_not_a_measurement(self):
        self.cli("enable")
        self.cli("record","fix","one","--model","",fail=True)
        self.assertIn("No reviewed",self.cli("recall","fix"))

    def test_interrupt_rolls_back_and_leaves_other_records(self):
        sys.path.insert(0,str(Path(COMMAND).parent))
        try:
            import personal_store
        finally:
            sys.path.pop(0)
        self.cli("enable")
        self.cli("record","review","one")
        with self.assertRaises(KeyboardInterrupt):
            with personal_store.connect(self.file,True) as db:
                db.execute("DELETE FROM projects")
                raise KeyboardInterrupt
        self.assertIn("1 recorded",self.cli("status"))

    def test_insecure_permissions_and_linked_journal_refused(self):
        self.cli("enable")
        if os.name == "posix":
            self.file.chmod(0o644)
            self.cli("record","fix","one",fail=True)
            self.file.chmod(0o600)
        extra = self.root/"extra"
        extra.write_text("protected")
        Path(str(self.file)+"-journal").symlink_to(extra)
        self.cli("record","fix","two",fail=True)
        self.assertEqual(extra.read_text(),"protected")

    def test_replacement_repo_cannot_inherit_consent_or_history(self):
        self.cli("enable")
        self.cli("record","fix","prior")
        moved = self.root/"moved"
        self.a.rename(moved)
        (self.a/".git").mkdir(parents=True)
        self.assertIn("off",self.cli("status"))
        self.cli("forget","--confirm",terminal=True,fail=True)
        self.cli("enable")
        self.cli("show","prior",fail=True)
        self.a.rename(self.root/"replacement")
        moved.rename(self.a)
        self.assertIn("1 recorded",self.cli("status"))
        (self.a/".git").rename(self.a/"old-marker")
        (self.a/".git").mkdir()
        self.assertIn("off",self.cli("status"))

    def test_model_paths_are_refused(self):
        self.cli("enable")
        for value in ("file:///Users/example/private/model","somedir/path","C:/models/local"):
            self.cli("record","docs","first","--model",value,fail=True)
        self.assertNotIn(b"private/model",self.file.read_bytes())

    def test_forget_resets_isolated_mode(self):
        self.cli("enable","--isolated")
        self.cli("record","fix","one")
        self.cli("forget","--confirm",terminal=True)
        self.assertIn("0 recorded",self.cli("enable","--personal"))
        self.cli("show","one",fail=True)

    @unittest.skipUnless(os.name=="posix","separate stores require POSIX locking")
    def test_mode_changes_cannot_race_the_first_registration(self):
        import fcntl
        self.state.mkdir(mode=0o700,parents=True)
        handle = os.open(self.state,os.O_RDONLY)
        try:
            fcntl.flock(handle,fcntl.LOCK_EX)
            self.cli("enable","--isolated",fail=True)
            self.cli("enable",fail=True)
            self.assertFalse(list(self.state.iterdir()))
        finally:
            os.close(handle)
        self.cli("enable")
        self.cli("enable","--isolated",fail=True)
