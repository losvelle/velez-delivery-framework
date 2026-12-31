"""Manual, network-denied Codex dispatch check. No model requests."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot
from invocation import require

ROUTE = ("initialize", "initialized", "config/read", "thread/start", "hooks/list", "mcpServerStatus/list")
CATALOG_ROUTE = ROUTE[:3] + ("skills/list",) + ROUTE[3:]
BASE_CONFIG = """cli_auth_credentials_store = "file"
analytics.enabled = false
"""
SERVERS = """mcp_servers.inline = { command = "/nonexistent/vdf-dispatch", enabled = true }
[mcp_servers."quoted-name"]
command = "/nonexistent/vdf-dispatch"
enabled = true
"""


class StopBeforeTurn(Exception):
    pass


class OfflineHost(pilot.Host):
    def __init__(self, process, *, catalog=False):
        super().__init__(process)
        self.route = CATALOG_ROUTE if catalog else ROUTE
        self.sent = []
        self.notices = []
        self.inventory = None

    def read(self):
        event = super().read()
        if "method" in event:
            method = event["method"]
            require("id" not in event, "unexpected server request")
            if method == "remoteControl/status/changed":
                require(event["params"].get("status") == "disabled", "remote control is not disabled")
                method += "/disabled"
            else:
                require(method in ("thread/started", "thread/status/changed", "account/updated", "skills/changed"),
                        "unexpected host activity")
            self.notices.append(method)
        return event

    def send(self, method, params, seq=None):
        require(len(self.sent) < len(self.route) and method == self.route[len(self.sent)], "unexpected RPC")
        super().send(method, params, seq)
        self.sent.append(method)

    def call(self, method, params):
        if method == "turn/start":
            require(tuple(self.sent) == self.route and self.inventory == []
                    and params == {"threadId":self.thread, "input":[]},
                    "unexpected dispatch")
            raise StopBeforeTurn
        if method == "mcpServerStatus/list":
            require(params == {"threadId":self.thread}, "wrong thread")
        reply = super().call(method, params)
        if method == "mcpServerStatus/list":
            require(isinstance(reply.get("data"), list) and "nextCursor" in reply
                    and reply["nextCursor"] is None, "incomplete inventory")
            self.inventory = reply["data"]
        return reply


def check_config(config, control=False):
    servers = config.get("mcp_servers", {})
    if control:
        require(servers == {}, "unexpected server in control")
        return
    require(set(servers) == {"inline", "quoted-name"}
            and all(s.get("enabled") is False and s.get("command") == "/nonexistent/vdf-dispatch"
                    for s in servers.values()), "missing marker or unexpected server configuration")


def check_thread(info, work):
    thread = info["thread"]
    require(thread.get("id") and thread.get("ephemeral") is True and not thread.get("path")
            and info["cwd"] == work and info["approvalPolicy"] == "never"
            and info["instructionSources"] == [] and info["sandbox"]["type"] == "readOnly"
            and info["sandbox"]["networkAccess"] is False, "unsafe thread")
    return thread["id"]


def check_gate(host, thread, actual):
    host.thread = thread
    try:
        pilot.dispatch(host, thread, actual, actual, [], {})
    except StopBeforeTurn:
        return "STOPPED_BEFORE_TURN"
    except ValueError as exc:
        # A disabled registration is still a row. Keep the accepted pilot's refusal.
        if str(exc) != "unverified tool isolation" or not host.inventory:
            raise
        rows = host.inventory
        require(len(rows) == 2 and all(isinstance(x, dict) for x in rows)
                and {x.get("name") for x in rows} == {"inline", "quoted-name"}
                and all(x.get("runtimeStatus") == "disabled" and x.get("tools") == {}
                        and x.get("resources") == [] and x.get("resourceTemplates") == []
                        for x in rows), "unexpected inventory")
        return "BLOCKED_BY_PILOT"
    raise ValueError("local stop missing")


def inspect(host, work, control=False):
    host.call("initialize", {"clientInfo":{"name":"vdf_pilot","version":"1.0"},
                             "capabilities":{"experimentalApi":True}})
    host.send("initialized", {})
    config = host.call("config/read", {"includeLayers":False, "cwd":work})["config"]
    check_config(config, control)
    info = host.call("thread/start", {
        "cwd":work, "ephemeral":True, "baseInstructions":pilot.BASE, "developerInstructions":pilot.RULES,
        "environments":[], "experimentalRawEvents":True, "allowProviderModelFallback":False,
        "approvalPolicy":"never", "sandbox":"read-only",
        "config":{"web_search":"disabled", "memories.use_memories":False, "memories.generate_memories":False},
    })
    thread = check_thread(info, work)
    hooks = host.call("hooks/list", {"threadId":thread})["data"]
    require(hooks and all(x["errors"] == [] and all(h["enabled"] is False for h in x["hooks"])
                          for x in hooks), "hook isolation unavailable")
    status = check_gate(host, thread, (info["model"], info["reasoningEffort"]))
    require(not control or host.inventory == [], "unexpected inventory in control")
    inventory = [{k:row[k] for k in ("name","runtimeStatus","tools","resources","resourceTemplates")}
                 for row in host.inventory]
    return {"status":status, "sent":host.sent, "notifications":host.notices,
            "thread_sha256":sha256(thread.encode()).hexdigest(),
            "ephemeral":info["thread"]["ephemeral"], "sandbox":info["sandbox"]["type"],
            "networkAccess":info["sandbox"]["networkAccess"], "approvalPolicy":info["approvalPolicy"],
            "servers":{k:s["enabled"] for k,s in config.get("mcp_servers", {}).items()},
            "hook_groups":len(hooks), "enabled_hooks":0, "inventory":inventory, "nextCursor":None}


def run(control=False):
    require(sys.platform == "darwin" and sys.version_info >= (3, 11), "requires macOS and Python 3.11+")
    sandbox = Path("/usr/bin/sandbox-exec")
    require(sha256(sandbox.read_bytes()).hexdigest() ==
            "923e196018d69109dbc10820a8bc3d68aee45efae5fae05c3f1bc161cd992744", "unreviewed launcher")
    require(not Path("/nonexistent/vdf-dispatch").exists(), "inert marker unavailable")
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
        root = Path(tmp)
        work = root / "work"
        work.mkdir()
        config = root / ".codex/config.toml"
        config.parent.mkdir()
        text = BASE_CONFIG if control else BASE_CONFIG + SERVERS
        config.write_text(text)
        with patch.dict(os.environ, HOME=tmp):
            command = pilot.command(root)
        overrides = [arg for arg in command if arg.startswith("mcp_servers.")]
        expected = [] if control else ["mcp_servers.inline.enabled=false", "mcp_servers.quoted-name.enabled=false"]
        require(overrides == expected, "incomplete overrides")
        protected = [Path.home() / name for name in (".codex", ".agents", "Documents")]
        protected.append(pilot.benchmark.STATE)
        policy = ('(version 1)(allow default)(deny network*)(deny file-write*)'
                  f'(allow file-write* (subpath "{tmp}") (literal "/dev/null"))'
                  + ''.join(f'(deny file-read* (subpath {json.dumps(str(p))}))' for p in protected))
        env = {"HOME":tmp, "CODEX_HOME":str(config.parent), "TMPDIR":tmp, "PATH":"/usr/bin:/bin"}
        child = subprocess.Popen([str(sandbox), "-p", policy, *command], env=env, cwd=work,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
                                 stderr=subprocess.DEVNULL)
        host = OfflineHost(child)
        try:
            report = inspect(host, str(work), control)
        except BaseException:
            print("Stopped after", host.sent, file=sys.stderr)
            raise
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=2)
            finally:
                child.stdout.close()
        require(child.returncode == 0 and not any(work.iterdir()) and config.read_text() == text,
                "unclean exit, workspace or configuration change")
    require(not root.exists(), "scratch cleanup failed")
    return dict(report, control=control, host=pilot.HOST_HASH, pilot=sha256(Path(pilot.__file__).read_bytes()).hexdigest(),
                probe=sha256(Path(__file__).read_bytes()).hexdigest(), exit_code=child.returncode)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--empty-control"]):
        sys.exit("Usage: dispatch_check.py [--empty-control]")
    try:
        result = run(control=bool(sys.argv[1:]))
        print(json.dumps(result, sort_keys=True))
        if result["status"] == "BLOCKED_BY_PILOT":
            sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError,
            KeyboardInterrupt) as error:
        sys.exit("No verified dispatch result. " + type(error).__name__ + " " + str(error)[:100])
