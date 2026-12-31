"""Synthetic dispatch checks. No server, account, network or model."""
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dispatch_check as check


class DispatchTests(unittest.TestCase):
    def test_never_send_a_turn_or_account_request(self):
        for method in ("turn/start", "account/read", "account/rateLimits/read", "thread/start",
                       "command/exec", "mcpServerStatus/list"):
            host = check.OfflineHost(Mock(stdin=BytesIO()))
            with self.subTest(method=method), self.assertRaises(ValueError):
                host.send(method, {})
            self.assertEqual(host.process.stdin.getvalue(), b"")

    def test_host_must_report_both_overrides(self):
        servers = {k: {"enabled": False, "command":"/nonexistent/vdf-dispatch"}
                   for k in ("inline", "quoted-name")}
        for bad in ({}, {"inline": servers["inline"]}, {**servers, "extra": {}},
                    {k:{"enabled":False} for k in servers},
                    {**servers, "inline": {"enabled": 0}}, {**servers, "quoted-name": {"enabled": True}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check.check_config({"mcp_servers":bad})
        check.check_config({"mcp_servers": servers})

    def test_refuse_unsafe_thread(self):
        info = {"thread":{"id":"t", "ephemeral":True, "path":None}, "cwd":"/work",
                "approvalPolicy":"never", "instructionSources":[],
                "sandbox":{"type":"readOnly", "networkAccess":False}}
        for bad in ({"thread":{"id":"t","ephemeral":False}}, {"cwd":"/elsewhere"},
                    {"approvalPolicy":"on-request"}, {"instructionSources":["personal"]},
                    {"sandbox":{"type":"readOnly", "networkAccess":True}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check.check_thread({**info, **bad}, "/work")
        self.assertEqual(check.check_thread(info, "/work"), "t")

    def test_only_the_matching_inventory_crosses_the_local_gate(self):
        for reply in ({"data":[], "nextCursor":None}, {}, {"data":[]},
                      {"data":[], "nextCursor":"more"}, {"data":[{}], "nextCursor":None}):
            host = check.OfflineHost(Mock(stdin=BytesIO()))
            host.sent = list(check.ROUTE[:-1])
            host.read = Mock(return_value={"id":1, "result":reply})
            with self.subTest(reply=reply):
                if reply == {"data":[], "nextCursor":None}:
                    self.assertEqual(check.check_gate(host, "t", ("example", "low")), "STOPPED_BEFORE_TURN")
                else:
                    with self.assertRaises(ValueError):
                        check.check_gate(host, "t", ("example", "low"))
                self.assertEqual(json.loads(host.process.stdin.getvalue()),
                                 {"method":"mcpServerStatus/list","params":{"threadId":"t"},"id":1})

    def test_pilot_rejects_even_disabled_rows_without_sending_a_turn(self):
        def entry(name):
            return {"name":name, "runtimeStatus":"disabled", "tools":{},
                    "resources":[], "resourceTemplates":[]}

        for change in ({}, {"name":"unknown"}, {"runtimeStatus":"ready"},
                       {"tools":{"test":{}}}, {"resources":[{}]}, {"resourceTemplates":[{}]}):
            host = check.OfflineHost(Mock(stdin=BytesIO()))
            host.sent = list(check.ROUTE[:-1])
            rows = [entry("inline"), {**entry("quoted-name"), **change}]
            host.read = Mock(return_value={"id":1, "result":{"data":rows, "nextCursor":None}})
            with self.subTest(change=change):
                if change:
                    with self.assertRaises(ValueError):
                        check.check_gate(host, "t", ("example", "low"))
                else:
                    self.assertEqual(check.check_gate(host, "t", ("example", "low")), "BLOCKED_BY_PILOT")
                self.assertEqual(json.loads(host.process.stdin.getvalue())["method"], "mcpServerStatus/list")

    def test_empty_control_requires_no_configured_servers(self):
        check.check_config({"mcp_servers":{}}, control=True)
        with self.assertRaises(ValueError):
            check.check_config({"mcp_servers":{"extra":{"enabled":False}}}, control=True)

    def test_inspect_blocks_hooks_and_sends_only_setup(self):
        for hooks in ([], [{"hooks":[{"enabled":True}],"errors":[]}],
                      [{"hooks":[],"errors":["unavailable"]}], [{"hooks":[],"errors":[]}]):
            host = check.OfflineHost(Mock(stdin=BytesIO()))
            info = {"thread":{"id":"fresh","ephemeral":True,"path":None}, "cwd":"/work",
                    "model":"test", "modelProvider":"openai", "reasoningEffort":"low",
                    "approvalPolicy":"never", "instructionSources":[],
                    "sandbox":{"type":"readOnly","networkAccess":False}}
            servers = {k: {"enabled": False, "command":"/nonexistent/vdf-dispatch"}
                       for k in ("inline", "quoted-name")}
            results = [{}, {"config":{"mcp_servers":servers}}, info, {"data":hooks},
                       {"data":[],"nextCursor":None}]
            host.read = Mock(side_effect=[{"result":r, "id":n} for n,r in enumerate(results, 1)])
            with self.subTest(hooks=hooks):
                if hooks != [{"hooks":[],"errors":[]}]:
                    with self.assertRaises(ValueError):
                        check.inspect(host, "/work")
                    self.assertNotIn("mcpServerStatus/list", host.sent)
                else:
                    report = check.inspect(host, "/work")
                    self.assertEqual(report["status"], "STOPPED_BEFORE_TURN")
                    sent = [json.loads(x) for x in host.process.stdin.getvalue().splitlines()]
                    self.assertEqual([x["method"] for x in sent], ["initialize", "initialized",
                                     "config/read", "thread/start", "hooks/list", "mcpServerStatus/list"])
                    self.assertEqual(sent[-2]["params"], sent[-1]["params"])
                    self.assertEqual(sent[3]["params"]["environments"], [])
                    self.assertFalse(sent[3]["params"]["allowProviderModelFallback"])

    def test_unsolicited_actions_abort_setup(self):
        for method in ("turn/started", "item/completed", "hook/started", "mcpServer/status/updated"):
            host = check.OfflineHost(Mock())
            host.pending = json.dumps({"method":method,"params":{}}).encode()+b"\n"
            with self.subTest(method=method), self.assertRaises(ValueError):
                host.read()

    def test_remote_control_must_be_disabled(self):
        for status in ("connected", None, "disabled"):
            host = check.OfflineHost(Mock())
            note = {"method":"remoteControl/status/changed","params":{"status":status}}
            host.pending = json.dumps(note).encode()+b"\n"
            with self.subTest(status=status):
                if status == "disabled":
                    self.assertEqual(host.read(), note)
                else:
                    with self.assertRaises(ValueError):
                        host.read()

    @unittest.skipUnless(sys.platform == "darwin" and sys.version_info >= (3, 11),
                         "Launcher validation follows the macOS and Python checks")
    def test_unreviewed_launcher_stops_before_launch(self):
        with patch.object(Path, "read_bytes", return_value=b"unreviewed launcher"), \
                patch("subprocess.Popen") as start:
            with self.assertRaisesRegex(ValueError, "unreviewed launcher"):
                check.run()
            start.assert_not_called()

    def test_incomplete_disable_flags_stop_before_launch(self):
        # Reach the override check without requiring the pinned OS binary on the test machine.
        with patch.object(Path, "read_bytes", return_value=b"synthetic launcher"), \
                patch.object(check, "sha256") as digest, \
                patch.object(check.pilot, "command", return_value=["codex"]), \
                patch("subprocess.Popen") as start:
            digest.return_value.hexdigest.return_value = "923e196018d69109dbc10820a8bc3d68aee45efae5fae05c3f1bc161cd992744"
            reason = ("incomplete overrides" if sys.platform == "darwin" and sys.version_info >= (3, 11)
                      else "requires macOS")
            with self.assertRaisesRegex(ValueError, reason):
                check.run()
            start.assert_not_called()
