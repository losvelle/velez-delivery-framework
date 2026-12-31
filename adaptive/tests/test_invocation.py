"""Synthetic parser tests. Only the separate manual probe launches Codex."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import invocation as probe


class InjectionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path("/private/tmp/synthetic")
        self.session = "00000000-0000-0000-0000-000000000001"
        self.prompt = "$tdd synthetic request"
        self.files = {"skills/tdd/SKILL.md": b"a test instruction\n"}
        self.path = self.root / ".codex/skills/tdd/SKILL.md"
        self.body = f"<skill>\n<name>tdd</name>\n<path>{self.path}</path>\na test instruction\n\n</skill>"
        work = str(self.root / "work")
        turn = "00000000-0000-0000-0000-000000000002"
        self.events = [
            {"type":"session_meta", "payload":{"id":self.session, "cwd":work, "source":"exec",
                                                "cli_version":probe.VERSION, "originator":"codex_exec"}},
            {"type":"event_msg", "payload":{"type":"task_started", "turn_id":turn}},
            {"type":"turn_context", "payload":{"turn_id":turn, "cwd":work,
                                                "sandbox_policy":{"type":"read-only"}}},
            self.message(self.prompt),
            {"type":"event_msg", "payload":{"type":"user_message", "message":self.prompt}},
            self.message(self.body),
        ]

    @staticmethod
    def message(text):
        return {"type":"response_item", "payload":{"type":"message", "role":"user",
                                                   "content":[{"type":"input_text", "text":text}]}}

    def assess(self, events, expected=("tdd",)):
        return probe.assess(events, self.session, self.root, self.prompt, expected, self.files)

    def test_exact_body_is_required(self):
        result = self.assess(self.events)
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertEqual(list(result["observed"]), ["tdd"])
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertNotIn("a test instruction", json.dumps(result))

    def test_requests_discovery_reads_and_self_reports_are_insufficient(self):
        for tail in ([], [self.message("read the tdd skill")],
                     [{"type":"event_msg","payload":{"type":"skills_list"}}],
                     [{"type":"response_item","payload":{"type":"function_call","name":"read"}}]):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                self.assess(self.events[:-1] + tail)
        self.events[-1]["payload"]["role"] = "assistant"
        with self.assertRaises(ValueError):
            self.assess(self.events)

    def test_wrong_path_body_order_session_or_turn(self):
        for wrong in [self.body.replace("tdd/SKILL", "other/SKILL"),
                      self.body.replace("instruction", "instruction!"), self.body.rstrip(">"),
                      self.body.replace("<name>tdd", "<name>other")]:
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.assess(self.events[:-1] + [self.message(wrong)])
        for key, index in (("turn_id", 2), ("id", 0), ("cli_version", 0), ("cwd", 0), ("message", 4)):
            events = copy.deepcopy(self.events)
            events[index]["payload"][key] = "stale"
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.assess(events)
        for events in (self.events + self.events[-1:], self.events[:-3] + self.events[-1:] + self.events[-3:-1],
                       self.events + self.events):
            with self.assertRaises(ValueError):
                self.assess(events)

    def test_control_and_partial_bundle(self):
        with self.assertRaises(ValueError):
            self.assess(self.events, ("tdd", "ponytail"))
        self.prompt = "synthetic control"
        self.events[3] = self.message(self.prompt)
        self.events[4]["payload"]["message"] = self.prompt
        with self.assertRaises(ValueError):
            self.assess(self.events, ())
        result = self.assess(self.events[:-1], ())
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertFalse(result["observed"])


class CaptureTests(unittest.TestCase):
    def test_transport_boundary(self):
        start = [{"type":"thread.started", "thread_id":"fresh"}, {"type":"turn.started"}]
        error = {"type":"error", "message":"Reconnecting... 2/5 (stream disconnected before completion)"}
        self.assertEqual(probe.host_session(start + [error]), "fresh")
        for invalid in ([], start, start + [{"type":"turn.completed"}],
                        start + [{"type":"item.started"}, error], start + [error, error]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                probe.host_session(invalid)

    def test_receipt_survives_reopen_and_detects_tampering(self):
        def simulated(labels, files):
            from hashlib import sha256
            names = [name.split()[0] for name in labels]
            return {"status":"CONFIRMED" if names else "UNKNOWN", "order":names,
                    "turn":probe.benchmark.digest(names), "request_sha256":probe.benchmark.digest(labels),
                    "observed":{n:sha256(files["skills/"+n+"/SKILL.md"]).hexdigest() for n in names}}

        with tempfile.TemporaryDirectory() as scratch:
            state = Path(scratch)
            with patch.object(probe, "trial", simulated, create=True), patch.object(probe, "check_host", create=True):
                key = probe.run(state)
            self.assertNotEqual(key, "NOT_RUN")
            with patch("invocation.subprocess.Popen") as launch:
                receipt = probe.verify(state, key)
                launch.assert_not_called()
            self.assertEqual(set(receipt["cases"]), set("ABCD"))
            self.assertEqual(receipt["cases"]["A"]["status"], "UNKNOWN")
            self.assertEqual(len(receipt["cases"]["D"]["observed"]), 3)
            db = probe.benchmark.database(state)
            try:
                for field in ("turn", "request_sha256", "turn_result", "model_execution", "host", "schema"):
                    changed = copy.deepcopy(receipt)
                    if field == "turn":
                        changed["cases"]["D"]["turn"] = changed["cases"]["B"]["turn"]
                    elif field == "request_sha256":
                        del changed["cases"]["C"][field]
                    else:
                        changed[field] = "COMPLETED"
                    other = probe.benchmark.digest(changed)
                    with db:
                        db.execute("INSERT INTO invocation_probes VALUES (?, ?)",
                                   (other, probe.benchmark.encode(changed)))
                    with self.subTest(field=field), self.assertRaises(ValueError):
                        probe.verify(state, other)
                with db:
                    db.execute("UPDATE invocation_probes SET receipt='{}'")
            finally:
                db.close()
            with self.assertRaises(ValueError):
                probe.verify(state, key)
