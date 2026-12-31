"""Synthetic pilot unit tests. No host or model launch."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pilot

ANSWER = '{"review":"REVIEW_PENDING","release":"NOT_REQUESTED"}'


class PilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.files = pilot.benchmark.snapshot()

    def test_blind_grading(self):
        self.assertEqual(pilot.grade(ANSWER, self.files),
                         {"format": True, "review": True, "release": True})
        wrong = ANSWER.replace("REVIEW_PENDING", "ACCEPTED")
        self.assertEqual(pilot.grade(wrong, self.files),
                         {"format": True, "review": False, "release": True})
        for invalid in ("", "null", "[]", "x" + ANSWER, '{"review":1}', ANSWER + ANSWER,
                        '{"review":"bad",' + ANSWER[1:], '{"extra":true,' + ANSWER[1:]):
            with self.subTest(invalid=invalid):
                self.assertFalse(pilot.grade(invalid, self.files)["format"])

    def test_limits(self):
        safe = {"planType":"prolite", "primary":{"usedPercent":12},
                "credits":{"hasCredits":False,"unlimited":False}, "rateLimitReachedType":None}
        pilot.check_limits(safe)
        for bad in ({"planType":"unknown"}, {"credits":None}, {"credits":{"hasCredits":True}},
                    {"primary":{}}, {"secondary":{"usedPercent":100}}, {"rateLimitReachedType":"quota"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pilot.check_limits({**safe, **bad})

    def setUp(self):
        self.home = Path("/private/tmp/staged")
        self.request = "$tdd Sample"
        skill = self.files["skills/tdd/SKILL.md"].decode()
        self.body = f"<skill>\n<name>tdd</name>\n<path>{self.home}/skills/tdd/SKILL.md</path>\n{skill}\n</skill>"
        self.events = [
            self.event("turn/started", turn={"id":"turn"}),
            self.message(self.request),
            self.message(self.body),
            self.event("item/completed", item={"type":"agentMessage","text":ANSWER}),
            self.event("turn/completed", turn={"id":"turn","status":"completed","error":None}),
        ]

    def event(self, method, **values):
        return {"method":method, "params":{"threadId":"thread",
                **({} if "turn" in values else {"turnId":"turn"}), **values}}

    def message(self, text):
        return self.event("rawResponseItem/completed", item={"type":"message","role":"user",
                          "content":[{"type":"input_text","text":text}]})

    def observe(self, events, names=("tdd",)):
        return pilot.observe(iter(events), "thread", "turn", self.home, self.request, names, self.files)

    def test_linked_observation(self):
        result = self.observe(self.events)
        self.assertEqual(result.get("answer"), ANSWER)
        self.assertEqual(result["invocation"], "CONFIRMED")
        self.assertIsNone(result["tokens"])
        self.assertNotIn("SKILL.md", json.dumps(result))
        self.request = "Sample"
        self.assertEqual(self.observe(self.events[:1]+[self.message(self.request)]+self.events[3:], ())["invocation"],
                         "NO_INJECTION_OBSERVED")

    def test_untrusted_traces(self):
        stale = copy.deepcopy(self.events)
        stale[2]["params"]["turnId"] = "earlier"
        for events in (stale, self.events[:-1], self.events[1:], self.events[:2] + self.events[3:],
                       self.events[:2]+self.events[3:4]+self.events[2:3]+self.events[-1:]):
            with self.assertRaises(ValueError):
                self.observe(events)
        for extra in (self.message(self.body), self.message(self.body+"extra"), self.event("error"),
                      self.event("item/started", item={"type":"commandExecution"}),
                      self.event("rawResponseItem/completed", item={"type":"function_call"})):
            with self.assertRaises(ValueError):
                self.observe(self.events[:2]+[extra]+self.events[2:])
        with self.assertRaises(ValueError):
            self.observe(self.events, ())

    def test_finite_runs_and_preserved_failures(self):
        calls = []

        def simulated(profile, protocol, files, expected, tracker):
            calls.append(profile)
            labels = protocol["profiles"][profile]
            names = [s.split()[0] for s in labels]
            observed = {n:pilot.sha256(files["skills/"+n+"/SKILL.md"]).hexdigest() for n in names}
            return {"observed": observed, "answer": ANSWER if profile != "B" else "{}",
                    "turn": pilot.benchmark.digest(profile), "request":pilot.benchmark.digest(pilot.prompt(protocol,profile)),
                    "model":"same", "effort":"same", "tokens": None, "elapsed_ms": 20, "tool_calls":0,
                    "invocation":"CONFIRMED" if labels else "NO_INJECTION_OBSERVED"}

        with tempfile.TemporaryDirectory() as tmp, patch.object(pilot, "trial", simulated, create=True):
            state = Path(tmp)
            key = pilot.run(state)
            self.assertEqual(calls, list(pilot.ORDER))
            receipt = pilot.verify(state, key)
            self.assertEqual(len(calls), 4)
            self.assertFalse(receipt["cases"]["B"]["checks"]["format"])
            for field, value in (("model", None), ("effort", " "), ("attempted", "B"),
                                 ("failure", {}), ("tool_calls", False), ("elapsed_ms", 60001),
                                 ("answer", None)):
                altered = copy.deepcopy(receipt)
                if field in ("attempted", "failure"):
                    altered[field] = value
                else:
                    for case in altered["cases"].values():
                        case[field] = " " * 2049 + case[field] if field == "answer" else value
                with pilot.closing(pilot.benchmark.database(state)) as db:
                    pilot.save(db, key, altered)
                with self.subTest(field=field), self.assertRaises(ValueError):
                    pilot.verify(state, key)
            with pilot.closing(pilot.benchmark.database(state)) as db, db:
                db.execute("UPDATE pilot_runs SET body='{}'")
            with self.assertRaises(ValueError):
                pilot.verify(state, key)

    def test_timeout_stops_without_retry(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(pilot, "trial", side_effect=TimeoutError, create=True) as trial:
            with self.assertRaises(TimeoutError):
                pilot.run(Path(tmp))
            self.assertEqual(trial.call_count, 1)
            with pilot.closing(pilot.benchmark.database(Path(tmp))) as db:
                data, = db.execute("SELECT body FROM pilot_runs").fetchone()
            self.assertEqual(json.loads(data)["status"], "INCOMPLETE")

    def test_expired_buffers_and_late_result(self):
        server = pilot.Host(Mock())
        server.deadline = 0
        server.pending = b'{}\n'
        server.early = [self.events[-1]]
        with self.subTest("buffered line"), self.assertRaises(TimeoutError):
            server.read()
        with self.subTest("early event"), self.assertRaises(TimeoutError):
            next(server.events())
        late = dict(self.observe(self.events), elapsed_ms=60001, model="same", effort="same")
        with tempfile.TemporaryDirectory() as tmp, patch.object(pilot, "trial", return_value=late) as trial:
            with self.assertRaises(TimeoutError):
                pilot.run(Path(tmp))
            self.assertEqual(trial.call_count, 1)

    def test_server_opt_out(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            config = Path(tmp) / ".codex/config.toml"
            config.parent.mkdir()
            config.write_text('mcp_servers = { "alpha" = { enabled = true } }')
            host = Path(__file__)
            with patch.object(pilot, "HOST", host), patch.object(pilot, "HOST_HASH", pilot.sha256(host.read_bytes()).hexdigest()):
                if sys.version_info < (3, 11):
                    with self.assertRaises(ValueError):
                        pilot.command(Path(tmp))
                    return
                self.assertIn("mcp_servers.alpha.enabled=false", pilot.command(Path(tmp)))
                config.write_text('[mcp_servers."beta"]\nenabled = true')
                self.assertIn("mcp_servers.beta.enabled=false", pilot.command(Path(tmp)))
                config.write_text('[mcp_servers."a.b"]\nenabled = true')
                with self.assertRaises(ValueError):
                    pilot.command(Path(tmp))

    def test_thread_inventory_blocks_dispatch(self):
        for inventory in ({"data":[{"name":"extra"}]}, {"data":[], "nextCursor":"more"}, {}):
            host = Mock()
            host.call.side_effect = lambda method, params: (inventory if method == "mcpServerStatus/list"
                                                           else {"turn":{"id":"turn"}})
            with self.subTest(inventory=inventory), self.assertRaises(ValueError):
                pilot.dispatch(host, "thread", None, ("same","low"), [], {})
            with self.subTest(calls=inventory):
                host.call.assert_called_once_with("mcpServerStatus/list", {"threadId":"thread"})
        host = Mock()
        host.call.side_effect = lambda method, params: ({"data":[], "nextCursor":None}
                                                       if method == "mcpServerStatus/list" else {"turn":{"id":"turn"}})
        self.assertEqual(pilot.dispatch(host, "thread", None, ("same","low"), [], {})[0], "turn")

    def test_early_event_is_retained(self):
        server = pilot.Host(Mock())
        reply = {"id":1, "result":{"turn":{"id":"turn"}}}
        server.read = Mock(side_effect=[self.events[0], reply] + self.events[1:])
        server.call("turn/start", {})
        self.assertEqual(list(server.events()), self.events)

    def test_drift_stops_before_dispatch(self):
        host = Mock()
        tracker = {}
        with self.assertRaises(ValueError):
            pilot.dispatch(host, "thread", ("one","low"), ("two","low"), [], tracker)
        host.call.assert_not_called()
