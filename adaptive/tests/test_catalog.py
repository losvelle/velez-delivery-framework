"""Offline skill discovery using synthetic replies. No account or host runs."""
import copy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clean_home_check as clean


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.files = clean.pilot.benchmark.snapshot()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.work = str(root/"work")
        self.config = root/".codex/config.toml"
        clean.prepare(root, self.files)
        self.settings = {"model":"example", "model_reasoning_effort":"low", "service_tier":"default"}
        self.hashes = {}
        rows = []
        for name in ("ponytail", "velez-delivery", "tdd"):
            path = self.config.parent/"skills"/name/"SKILL.md"
            self.hashes[name] = sha256(path.read_bytes()).hexdigest()
            description = next(s for s in path.read_text().splitlines() if s.startswith("description: "))
            rows.append({"name":name, "scope":"user", "enabled":True, "path":str(path),
                         "description":json.loads(description.split(": ", 1)[1])})
        self.group = {"cwd":self.work, "skills":rows, "errors":[]}
        self.info = {"model":"example", "reasoningEffort":"low", "modelProvider":"openai",
                     "serviceTier":"default"}

    def test_verified_reference_and_checksum_required(self):
        receipt = {"cases":{"D":{"model":"example", "effort":"low", "observed":self.hashes}}}
        stamp = clean.pilot.benchmark.digest(["key",receipt])
        with patch.object(clean.pilot, "verify", return_value=receipt) as verify:
            self.assertEqual(clean.pilot_reference("key", stamp), (self.settings, self.hashes))
            verify.assert_called_once_with(clean.pilot.benchmark.STATE, "key")
            with self.assertRaises(ValueError):
                clean.pilot_reference("key", "0"*64)

    def test_exact_catalog_and_system_neighbors(self):
        self.group["skills"].append({"name":"built-in", "scope":"system"})
        self.assertEqual(clean.catalog({"data":[self.group]}, self.work, self.hashes), self.hashes)

    def test_bad_catalogs_are_rejected(self):
        for change in (lambda g: g.update(cwd="/other"), lambda g: g.update(errors=["read error"]),
                       lambda g: g["skills"].pop(), lambda g: g["skills"].append(g["skills"][0]),
                       lambda g: g["skills"].append({"name":"unknown","scope":"user"}),
                       lambda g: g["skills"][0].update(scope="system"),
                       lambda g: g["skills"][0].update(enabled=1),
                       lambda g: g["skills"][0].update(enabled=False),
                       lambda g: g["skills"][0].update(path="/other/SKILL.md"),
                       lambda g: g["skills"][0].update(description="stale")):
            group = copy.deepcopy(self.group)
            change(group)
            with self.subTest(change=change), self.assertRaises(ValueError):
                clean.catalog({"data":[group]}, self.work, self.hashes)
        for groups in ([], [self.group,self.group]):
            with self.assertRaises(ValueError):
                clean.catalog({"data":groups}, self.work, self.hashes)
        Path(self.group["skills"][0]["path"]).write_text("replacement")
        with self.assertRaises(ValueError):
            clean.catalog({"data":[self.group]}, self.work, self.hashes)

    def test_thread_drift_fails(self):
        for change in ({"model":"other"}, {"reasoningEffort":None}, {"reasoningEffort":"high"},
                       {"serviceTier":None}, {"serviceTier":"fast"}, {"modelProvider":"other"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                clean.check_selection({**self.info, **change}, self.settings)
        clean.check_selection(self.info, self.settings)

    def test_temporary_settings_are_literal_and_limited(self):
        with tempfile.TemporaryDirectory() as tmp:
            injected = 'example"\n[mcp_servers.other]'
            settings = {**self.settings, "model":injected, "unrelated":"never"}
            staged = clean.prepare(Path(tmp), self.files, settings)
            text = staged["config.toml"].decode()
            self.assertIn("model = " + json.dumps(injected), text)
            self.assertNotIn("\n[mcp_servers", text)
            self.assertNotIn("unrelated", text)

    def test_catalog_route_and_ordered_stop(self):
        config = {"analytics":{"enabled":False}, **self.settings}
        source = {"name":{"type":"user","file":str(self.config),"profile":None}}
        origins = {k:source for k in ("analytics.enabled","cli_auth_credentials_store",*self.settings)}
        thread = {**self.info,"thread":{"ephemeral":True,"id":"new"},"cwd":self.work,
                  "approvalPolicy":"never","instructionSources":[],
                  "sandbox":{"type":"readOnly","networkAccess":False}}
        for fault in ("wrong-origin","wrong-setting","wrong-thread","none"):
            replies = [{}, {"config":config.copy(),"origins":origins.copy()}, {"data":[self.group]},
                       thread.copy(), {"data":[{"errors":[],"hooks":[]}]}, {"data":[],"nextCursor":None}]
            if fault == "wrong-origin":
                del replies[1]["origins"]["model_reasoning_effort"]
            elif fault == "wrong-setting":
                replies[1]["config"]["model"] = "other"
            elif fault == "wrong-thread":
                replies[3]["reasoningEffort"] = "high"
            sink = BytesIO()
            host = clean.HomeHost(Mock(stdin=sink), self.config, (self.settings, self.hashes))
            host.read = Mock(side_effect=[{"id":i,"result":r} for i,r in enumerate(replies,1)])
            if fault != "none":
                with self.subTest(fault=fault), self.assertRaises(ValueError):
                    clean.dispatch.inspect(host, self.work, control=True)
                self.assertNotIn("mcpServerStatus/list", host.sent)
                continue
            report = clean.dispatch.inspect(host, self.work, control=True)
            self.assertEqual(report["status"], "STOPPED_BEFORE_TURN")
            calls = [json.loads(line) for line in sink.getvalue().splitlines()]
            self.assertEqual([r["method"] for r in calls], ["initialize","initialized","config/read",
                             "skills/list","thread/start","hooks/list","mcpServerStatus/list"])
            self.assertEqual(calls[3]["params"], {"cwds":[self.work],"forceReload":True})
            self.assertIs(calls[4]["params"]["allowProviderModelFallback"], False)
            self.assertEqual(host.listed, self.hashes)
            for method in ("account/read","turn/start","skills/list"):
                with self.assertRaises(ValueError):
                    host.send(method, {})
            self.assertEqual(len(sink.getvalue().splitlines()), 7)
