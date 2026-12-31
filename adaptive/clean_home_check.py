"""Check an isolated VDF home on the pinned offline Codex host."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import monotonic
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_check as dispatch
from invocation import require, SKILLS
import pilot


def pilot_reference(key, checksum):
    receipt = pilot.verify(pilot.benchmark.STATE, key)
    require(pilot.benchmark.digest([key, receipt]) == checksum, "pilot checksum mismatch")
    case = receipt["cases"]["D"]
    return ({"model":case["model"], "model_reasoning_effort":case["effort"],
             "service_tier":"default"}, case["observed"])


def catalog(reply, work, hashes):
    groups = reply.get("data")
    require(isinstance(groups, list) and len(groups) == 1 and groups[0].get("cwd") == work
            and groups[0].get("errors") == [], "wrong or incomplete catalog")
    found = {}
    for entry in groups[0]["skills"]:
        name = entry.get("name")
        if entry.get("scope") == "system" and name not in SKILLS:
            continue
        require(name in SKILLS and name not in found and entry.get("enabled") is True
                and entry.get("scope") == "user" and not entry.get("pluginId"), "ambiguous or disabled skill")
        path = Path(work).parent/".codex/skills"/name/"SKILL.md"
        require(entry.get("path") == str(path) and path.resolve() == path and path.is_file(),
                "wrong skill path")
        data = path.read_bytes()
        found[name] = sha256(data).hexdigest()
        require(found[name] == hashes.get(name), "changed skill definition")
        # All three pinned headers use a single JSON-quoted description.
        description, = [line.removeprefix("description: ") for line in data.decode().split("---", 2)[1].splitlines()
                        if line.startswith("description: ")]
        require(entry.get("description") == json.loads(description), "stale skill description")
    require(set(found) == set(SKILLS), "missing skill")
    return found


def check_selection(info, settings):
    require(info.get("modelProvider") == "openai" and info.get("model") == settings["model"]
            and info.get("reasoningEffort") == settings["model_reasoning_effort"]
            and info.get("serviceTier") == settings["service_tier"], "unexpected thread selection")


def check_origin(reply, config, selection=None):
    settings = reply.get("config", {})
    dispatch.check_config(settings, control=True)
    origins = reply.get("origins", {})
    expected = {"type":"user", "file":str(config), "profile":None}
    require(all(origins.get(key, {}).get("name") == expected
                for key in ("analytics.enabled", "cli_auth_credentials_store"))
            and settings.get("analytics", {}).get("enabled") is False,
            "unconfirmed temporary configuration")
    if selection is not None:
        for key, value in selection.items():
            require(settings.get(key) == value and origins.get(key, {}).get("name") == expected,
                    "unconfirmed temporary setting " + key)
    return "MATCH"


def prepare(root, files, settings=None):
    home = root / ".codex"
    home.mkdir()
    config = dispatch.BASE_CONFIG
    if settings is not None:
        for key in ("model", "model_reasoning_effort", "service_tier"):
            config += f"{key} = {json.dumps(settings[key])}\n"
    expected = {"config.toml": config.encode()}
    for name in SKILLS:
        prefix = "skills/" + name + "/"
        require(prefix + "SKILL.md" in files, "missing packaged definition")
        expected.update((p, data) for p, data in files.items() if p.startswith(prefix))
    for path, data in expected.items():
        target = home / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return expected


def check_files(root, expected):
    home = root / ".codex"
    skills = home / "skills"
    require(not home.is_symlink() and not skills.is_symlink(), "unexpected home link")
    actual = {"config.toml"}
    for name in SKILLS:
        folder = skills / name
        require(folder.is_dir() and not folder.is_symlink(), "missing or linked skill directory")
        for path in folder.rglob("*"):
            require(not path.is_symlink(), "linked package entry")
            if not path.is_dir():
                actual.add(path.relative_to(home).as_posix())
    require(actual == set(expected) and all(not (home/p).is_symlink() and (home/p).is_file()
            and (home/p).read_bytes() == data for p, data in expected.items()), "staged files changed")
    return True


def launch_plan(ambient, root):
    # The pilot reads HOME when building its arguments. Codex also uses CODEX_HOME.
    for directory, expected in ((ambient, ["mcp_servers.inline.enabled=false",
                                          "mcp_servers.quoted-name.enabled=false"]), (root, [])):
        env = {"HOME":str(directory), "CODEX_HOME":str(directory / ".codex"),
               "TMPDIR":str(directory), "PATH":"/usr/bin:/bin"}
        with patch.dict(os.environ, env):
            command = pilot.command(directory)
        require([a for a in command if a.startswith("mcp_servers.")] == expected,
                "incorrect server overrides")
    return command, env


class HomeHost(dispatch.OfflineHost):
    def __init__(self, child, config, reference=None):
        super().__init__(child, catalog=reference is not None)
        self.reference = reference
        self.config = config
        self.origin = "UNKNOWN"

    def call(self, method, params):
        reply = super().call(method, params)
        if method == "config/read":
            self.origin = check_origin(reply, self.config, self.reference[0] if self.reference else None)
            if self.reference:
                work = params["cwd"]
                listing = super().call("skills/list", {"cwds":[work], "forceReload":True})
                self.listed = catalog(listing, work, self.reference[1])
        if method == "thread/start" and self.reference:
            check_selection(reply, self.reference[0])
            self.selection = {k:reply[k] for k in ("model", "reasoningEffort", "serviceTier", "modelProvider")}
        return reply


class Activation(pilot.Host):
    """One local T03 request on the already inspected, network-denied connection."""
    def __init__(self, host, report, profile, protocol, files):
        require(report["status"] == "STOPPED_BEFORE_TURN" and host.origin == "MATCH"
                and host.reference and host.listed == host.reference[1] and host.inventory == []
                and tuple(host.sent) == dispatch.CATALOG_ROUTE and profile in protocol["profiles"],
                "unverified activation preflight")
        super().__init__(host.process)
        self.seq, self.pending, self.early = host.seq, host.pending, host.early
        self.sent, self.thread = host.sent, host.thread
        self.request = pilot.prompt(protocol, profile)
        inputs = [{"type":"text", "text":self.request, "text_elements":[]}]
        self.envelopes = {}
        for label in protocol["profiles"][profile]:
            name = label.split()[0]
            path = f"skills/{name}/SKILL.md"
            target = host.config.parent / path
            inputs.append({"type":"skill", "name":name, "path":str(target)})
            body = files[path]
            envelope = f"<skill>\n<name>{name}</name>\n<path>{target}</path>\n{body.decode()}\n</skill>"
            self.envelopes[envelope] = name, sha256(body).hexdigest()
        self.payload = {"threadId":self.thread, "input":inputs}

    def send(self, method, params, seq=None):
        require(tuple(self.sent) == dispatch.CATALOG_ROUTE and method == "turn/start"
                and params == self.payload and seq == self.seq, "unexpected activation RPC")
        self.sent.append(method)
        super().send(method, params, seq)

    def run(self):
        self.deadline = monotonic() + 12
        turn = self.call("turn/start", self.payload)["turn"]["id"]
        return self.observe(self.events(), turn)

    def observe(self, events, turn):
        require(isinstance(turn, str) and turn, "missing turn")
        remaining = self.envelopes.copy()
        observed = {}
        started = requested = user_item = False
        for event in events:
            method, params = event.get("method"), event.get("params", {})
            require("id" not in event and params.get("threadId") == self.thread, "unexpected request or thread")
            if method == "thread/status/changed":
                require(params["status"]["type"] == "active", "unexpected thread state")
                continue
            if method == "turn/started":
                require(not started and params["turn"]["id"] == turn
                        and params["turn"]["status"] == "inProgress", "wrong or duplicate turn")
                started = True
                continue
            require(started and params.get("turnId") == turn, "wrong or missing turn")
            if method == "error":
                require(params.get("willRetry") is True and params["error"]["message"].startswith("Reconnecting...")
                        and requested and not remaining, "incomplete offline observation")
                return {"status":"STOPPED_AT_RECONNECT", "observed":observed, "order":list(observed),
                        "invocation":"CONFIRMED" if observed else "UNKNOWN",
                        "turn":pilot.benchmark.digest([self.thread,turn]),
                        "request":pilot.benchmark.digest(self.request), "model_tokens":None}
            require(method in ("rawResponseItem/completed", "item/started", "item/completed"),
                    "unexpected turn activity")
            item = params["item"]
            if method != "rawResponseItem/completed":
                require(item["type"] == "userMessage" and not user_item, "unexpected action")
                user_item = method == "item/completed"
                continue
            if item["type"] == "additional_tools" and not requested:
                continue
            require(item["type"] == "message" and item["role"] in ("developer","user"), "unexpected raw action")
            if item["role"] == "developer":
                require(not requested and "<skill>" not in json.dumps(item), "unexpected instructions")
                continue
            part, = item["content"]
            text = part["text"]
            require(part["type"] == "input_text", "invalid message")
            if not requested and text.startswith("<environment_context>") and "<skill>" not in text:
                continue
            if not requested:
                require(text == self.request, "wrong prompt")
                requested = True
            else:
                require(text in remaining, "unexpected or altered skill")
                name, observed_hash = remaining.pop(text)
                observed[name] = observed_hash
        raise ValueError("missing offline stop")


def run(pilot_id=None, checksum=None, *, activate=None):
    require(activate is None or (pilot_id and checksum and activate in ("A","B","C","D")),
            "activation requires a pilot and profile")
    require(sys.platform == "darwin" and sys.version_info >= (3, 11), "requires macOS and Python 3.11+")
    sandbox = Path("/usr/bin/sandbox-exec")
    require(sha256(sandbox.read_bytes()).hexdigest() ==
            "923e196018d69109dbc10820a8bc3d68aee45efae5fae05c3f1bc161cd992744", "unreviewed launcher")
    reference = pilot_reference(pilot_id, checksum) if pilot_id is not None else None
    metadata, files = pilot.benchmark.snapshot()
    with tempfile.TemporaryDirectory(dir="/private/tmp") as first, tempfile.TemporaryDirectory(dir="/private/tmp") as second:
        ambient, root = Path(first), Path(second)
        source = ambient / ".codex/config.toml"
        source.parent.mkdir()
        source.write_text(dispatch.BASE_CONFIG + dispatch.SERVERS)
        expected = prepare(root, files, reference[0] if reference else None)
        work = root / "work"
        work.mkdir()
        command, env = launch_plan(ambient, root)
        protected = [ambient, pilot.benchmark.STATE, Path.home()/".codex",
                     Path.home()/".agents", Path.home()/"Documents"]
        policy = ('(version 1)(allow default)(deny network*)(deny file-write*)'
                  f'(allow file-write* (subpath "{root}") (literal "/dev/null"))'
                  + ''.join(f'(deny file-read* (subpath {json.dumps(str(p))}))' for p in protected))
        child = subprocess.Popen([str(sandbox), "-p", policy, *command], env=env, cwd=work,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
                                 stderr=subprocess.DEVNULL)
        host = HomeHost(child, root / ".codex/config.toml", reference)
        try:
            report = dispatch.inspect(host, str(work), control=True)
            if activate:
                check_files(root, expected)
                require(not any(work.iterdir()), "unexpected workspace contents")
                result = Activation(host, report, activate, metadata["protocol"], files).run()
        finally:
            if activate and child.poll() is None:
                child.terminate()
            child.stdin.close()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=2)
            finally:
                child.stdout.close()
        require(child.returncode in ((0, -15) if activate else (0,))
                and host.origin == "MATCH" and report["status"] == "STOPPED_BEFORE_TURN"
                and not any(work.iterdir()), "unexpected host result")
        require(not source.is_symlink() and source.read_text() == dispatch.BASE_CONFIG + dispatch.SERVERS,
                "starting configuration changed")
        check_files(root, expected)
    require(not ambient.exists() and not root.exists(), "temporary home cleanup failed")
    if reference:
        report.update(listed=host.listed, selection=host.selection, reference=checksum,
                      model_execution="NOT_RUN")
    report["invocation"] = "NOT_RUN"
    if activate:
        report.update(result, profile=activate)
    return dict(report, origin=host.origin, host=pilot.HOST_HASH, exit_code=child.returncode,
                probe=sha256(Path(__file__).read_bytes()).hexdigest(), inputs=metadata["inputs_sha256"],
                staged={n:metadata["registry"][f"skills/{n}/"] for n in SKILLS})


if __name__ == "__main__":
    activate = None
    if len(sys.argv) == 6 and sys.argv[1] == "--pilot" and sys.argv[4] == "--activate":
        activate = sys.argv[5]
    elif len(sys.argv) != 1 and not (len(sys.argv) == 4 and sys.argv[1] == "--pilot"):
        sys.exit("Usage: clean_home_check.py [--pilot ID CHECKSUM [--activate A|B|C|D]]")
    try:
        print(json.dumps(run(*sys.argv[2:4], activate=activate), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, subprocess.SubprocessError,
            KeyboardInterrupt) as error:
        sys.exit("No verified temporary home. " + type(error).__name__ + " " + str(error)[:100])
