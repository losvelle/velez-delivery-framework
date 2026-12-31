"""Synthetic turn streams only. Never start the host or read a real receipt."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clean_home_check as clean


def event(method, **params):
    return {"method":method, "params":{"threadId":"thread", **params}}


def raw(text, role="user"):
    return event("rawResponseItem/completed", turnId="turn", item={
        "type":"message", "role":role, "content":[{"type":"input_text","text":text}]})


class ActivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        meta, cls.files = clean.pilot.benchmark.snapshot()
        cls.protocol = meta["protocol"]
        cls.home = Path("/scratch/.codex")
        cls.hashes = {name:sha256(cls.files[f"skills/{name}/SKILL.md"]).hexdigest()
                      for name in clean.SKILLS}

    def setUp(self):
        self.sink = BytesIO()
        self.host = clean.HomeHost(Mock(stdin=self.sink), self.home/"config.toml", ({},self.hashes))
        self.host.thread = "thread"
        self.host.sent = list(clean.dispatch.CATALOG_ROUTE)
        self.host.seq = 6
        self.host.origin = "MATCH"
        self.host.listed = self.hashes
        self.host.inventory = []
        self.report = {"status":"STOPPED_BEFORE_TURN"}
        self.start = event("turn/started", turn={"id":"turn", "status":"inProgress"})
        self.stop = event("error", turnId="turn", willRetry=True, error={"message":"Reconnecting... 1/5"})

    def turn(self, profile):
        return clean.Activation(self.host, self.report, profile, self.protocol, self.files)

    def injection(self, name, suffix="", home=None):
        path = f"skills/{name}/SKILL.md"
        body = self.files[path].decode() + suffix
        return raw(f"<skill>\n<name>{name}</name>\n<path>{(home or self.home)/path}</path>\n{body}\n</skill>")

    def test_missing_reference_or_bad_profile_refused_before_setup(self):
        with patch.object(clean, "pilot_reference") as reference, patch.object(clean.subprocess, "Popen") as start:
            for args in ((None,None,"D"), ("key",None,"A"), ("key","stamp",""), ("key","stamp","X")):
                with self.subTest(args=args), self.assertRaisesRegex(ValueError,"activation requires"):
                    clean.run(*args[:2], activate=args[2])
            reference.assert_not_called()
            start.assert_not_called()

    def test_observed_message_sequence_and_buffered_reply(self):
        self.host.pending = b'{"id":7,"result":{"turn":{"id":"turn"}}}\n'
        self.host.early = [event("thread/status/changed",status={"type":"active"}), self.start]
        turn = self.turn("B")
        events = [
            event("rawResponseItem/completed",turnId="turn",item={"type":"additional_tools","role":"developer"}),
            raw("options","developer"), raw("<environment_context>\n</environment_context>"),
            raw(clean.pilot.prompt(self.protocol,"B")),
            event("item/started",turnId="turn",item={"type":"userMessage"}),
            event("item/completed",turnId="turn",item={"type":"userMessage"}),
            self.injection("ponytail"), self.stop]
        turn.pending += b"".join((json.dumps(row)+"\n").encode() for row in events)
        result = turn.run()
        self.assertEqual(result["status"], "STOPPED_AT_RECONNECT")
        self.assertEqual(result["order"], ["ponytail"])
        self.assertIsNone(result["model_tokens"])
        self.assertEqual(turn.pending,b"")
        self.assertEqual(turn.early,[])

    def test_only_one_bound_request_after_complete_preflight(self):
        for key, bad in (("origin","UNKNOWN"), ("inventory",[{}]), ("listed",{}), ("sent",[]),
                         ("reference",None)):
            original = getattr(self.host, key)
            setattr(self.host, key, bad)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.turn("B")
            setattr(self.host, key, original)
        with self.assertRaises(ValueError):
            self.turn("other")
        self.report["status"] = "BLOCKED_BY_PILOT"
        with self.assertRaises(ValueError):
            self.turn("A")
        self.report["status"] = "STOPPED_BEFORE_TURN"
        turn = self.turn("D")
        for method in ("account/read","turn/start","skills/list"):
            with self.assertRaises(ValueError):
                turn.send(method, {"threadId":"thread","input":[]}, 7)
        self.assertEqual(self.sink.getvalue(), b"")
        prompt = clean.pilot.prompt(self.protocol, "D")
        self.assertIn("$velez-delivery $tdd $ponytail full", prompt)
        turn.read = Mock(side_effect=[self.start, {"id":7,"result":{"turn":{"id":"turn"}}},
                                      raw(prompt), *(self.injection(n) for n in clean.SKILLS), self.stop])
        result = turn.run()
        self.assertEqual(result["observed"], self.hashes)
        self.assertEqual(result["invocation"], "CONFIRMED")
        with self.assertRaises(ValueError):
            turn.run()
        with self.assertRaises(ValueError):
            self.turn("A")
        sent = json.loads(self.sink.getvalue())
        self.assertEqual((sent["method"],sent["id"]), ("turn/start",7))
        self.assertEqual(sent["params"], {"threadId":"thread", "input":[
            {"type":"text","text":prompt,"text_elements":[]},
            *({"type":"skill","name":n,"path":str(self.home/f"skills/{n}/SKILL.md")}
              for n in ("velez-delivery","tdd","ponytail"))]})

    def test_baseline_absence_is_limited_to_observation_window(self):
        turn = self.turn("A")
        prefix = [self.start, raw("<environment_context>\n</environment_context>"),
                  raw(clean.pilot.prompt(self.protocol,"A"))]
        result = turn.observe(iter(prefix+[self.stop]), "turn")
        self.assertEqual((result["observed"],result["invocation"]), ({},"UNKNOWN"))
        with self.assertRaises(ValueError):
            turn.observe(iter(prefix+[self.injection("tdd"),self.stop]), "turn")

    def test_refuse_incomplete_misattributed_or_modified_evidence(self):
        turn = self.turn("C")
        request = raw(clean.pilot.prompt(self.protocol,"C"))
        skill = self.injection("tdd")
        valid = [self.start, request, skill, self.stop]
        result = turn.observe(iter(valid), "turn")
        self.assertEqual(result["observed"], {"tdd":self.hashes["tdd"]})
        for i in range(len(valid)):
            with self.subTest(missing=i), self.assertRaises(ValueError):
                turn.observe(iter(valid[:i]+valid[i+1:]), "turn")
        for wrong in (raw("wrong"), self.injection("ponytail"), self.injection("tdd"," "),
                      self.injection("tdd", home=Path("/elsewhere")),
                      {**skill,"params":{**skill["params"],"threadId":"other"}},
                      {**skill,"params":{**skill["params"],"turnId":"other"}}):
            with self.assertRaises(ValueError):
                turn.observe(iter([self.start,request,wrong,self.stop]), "turn")
        with self.assertRaises(ValueError):
            turn.observe(iter(valid), "wrong")

    def test_reject_actions_and_extra_events_even_after_expected_skill(self):
        turn = self.turn("B")
        prefix = [self.start, raw(clean.pilot.prompt(self.protocol,"B")), self.injection("ponytail")]
        for bad in (self.start, prefix[1], prefix[2], self.injection("tdd"), raw("output","assistant"),
                    event("thread/tokenUsage/updated"), event("hook/started"), event("model/rerouted"),
                    event("item/started",turnId="turn",item={"type":"commandExecution"}),
                    event("turn/completed",turn={"id":"turn","status":"completed"}),
                    event("error",turnId="turn",willRetry=True,error={"message":"other"}),
                    {**self.stop,"id":1}):
            with self.subTest(method=bad["method"]), self.assertRaises(ValueError):
                turn.observe(iter(prefix+[bad,self.stop]), "turn")
