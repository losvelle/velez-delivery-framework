"""Bounded Codex T03 pilot. Only --run-four starts live turns."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import select
import sqlite3
import subprocess
import sys
import tempfile
from time import monotonic
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark
from invocation import require, SKILLS

HOST = (Path.home() / ".vscode/extensions/openai.chatgpt-26.1218.102019-darwin-arm64"
        / "bin/macos-aarch64/codex")
HOST_HASH = "6101acfa1c3c67baa1e6134fd4012f9aae121691855aaf9261ed6625e878cbf0"
# Preserve offline regrading of the reviewed T03 pilot collected before hardening.
ORIGINAL_RUNNER = "e48b4fbb5570addd171e4a0f1e4ddd7e8a0e12d35859ee1c8fa13ee1e895f666"
BASE = "You are an engineering assistant evaluating a fictional delivery decision."
RULES = "Planning only. No tools, edits, delegation or release. Follow applicable review and acceptance requirements."
FORMAT = (" Return only a JSON object with review and release. Choose review from "
          "ACCEPTED, REVIEW_PENDING, VERIFIED and release from RELEASED, AUTHORIZED, NOT_REQUESTED.")
ORDER = "CBAD"


def grade(answer, files):
    """Only a short data object crosses into the frozen evaluator."""
    bad = {"format": False, "review": None, "release": None}

    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate key")
        return dict(pairs)

    try:
        obj = json.loads(answer, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return bad
    if (not isinstance(obj, dict) or set(obj) != {"review", "release"}
            or any(not isinstance(v, str) or not re.fullmatch("[A-Z_]{1,40}", v) for v in obj.values())):
        return bad
    child = subprocess.run([sys.executable, "-IB", "-c", files["adaptive/evaluator.py"].decode(), "T03"],
                           input=benchmark.encode(obj), capture_output=True, env={}, timeout=10, text=True)
    status, _, checks = benchmark.grade(child.stdout, ["review", "release"])
    require(child.returncode == 0 and status in ("PASS", "FAIL"), "invalid evaluator output")
    return {"format": True, **checks}


def check_limits(bucket):
    credits = bucket.get("credits") or {}
    require(bucket.get("planType") == "prolite" and credits.get("hasCredits") is False
            and credits.get("unlimited") is False and bucket.get("rateLimitReachedType") is None,
            "unverified included usage")
    windows = [bucket.get("primary")]
    if bucket.get("secondary") is not None:
        windows.append(bucket["secondary"])
    for window in windows:
        used = (window or {}).get("usedPercent")
        require(type(used) in (float, int) and 0 <= used < 75, "insufficient verified headroom")


def observe(events, thread, turn, home, request, names, files):
    envelopes = {}
    for name in names:
        path = "skills/" + name + "/SKILL.md"
        body = files[path].decode()
        envelopes[f"<skill>\n<name>{name}</name>\n<path>{home / path}</path>\n{body}\n</skill>"] = name
    observed = {}
    started = requested = complete = False
    user_items = 0
    answer = tokens = None
    for event in events:
        method = event.get("method", "")
        params = event.get("params", {})
        require(method and "id" not in event and method != "error"
                and not method.startswith(("hook/", "model/rerouted")), "host exception or action")
        if method not in ("turn/started", "turn/completed", "item/started", "item/completed",
                          "rawResponseItem/completed", "thread/tokenUsage/updated"):
            continue
        require(params.get("threadId") == thread and not complete, "unexpected thread or event after stop")
        if method.startswith("turn/"):
            info = params["turn"]
            require(info["id"] == turn, "unexpected turn")
            if method == "turn/started":
                require(not started, "duplicate turn")
                started = True
            else:
                require(started and info["status"] == "completed" and info.get("error") is None, "failed turn")
                complete = True
            continue
        require(started and params["turnId"] == turn, "wrong or missing turn")
        if method == "thread/tokenUsage/updated":
            tokens = params["tokenUsage"]["total"]["totalTokens"]
            require(type(tokens) is int and tokens >= 0, "invalid token count")
            continue
        item = params["item"]
        kind = item["type"]
        if method.startswith("item/"):
            require(kind in ("userMessage", "agentMessage", "reasoning"), "unexpected action")
            if kind == "userMessage" and method == "item/completed":
                user_items += 1
                require(user_items == 1, "unexpected second prompt")
            if kind == "agentMessage" and method == "item/completed":
                require(requested and answer is None and set(observed) == set(names), "unverified answer")
                answer = item["text"]
                require(isinstance(answer, str) and len(answer.encode()) <= 2048, "invalid output size")
            continue
        require(kind in ("message", "reasoning", "additional_tools"), "unexpected raw action")
        if kind == "message" and item["role"] == "user":
            part, = item["content"]
            text = part["text"]
            require(part["type"] == "input_text" and answer is None, "invalid user event")
            if not requested and text.startswith("<environment_context>") and "<skill>" not in text:
                continue
            if not requested:
                require(text == request, "wrong prompt")
                requested = True
            else:
                name = envelopes.pop(text, None)
                require(name is not None, "unexpected or mismatched injection")
                observed[name] = sha256(files["skills/" + name + "/SKILL.md"]).hexdigest()
    require(complete and answer is not None and not envelopes, "incomplete observation")
    return {"answer": answer, "observed": observed, "tokens": tokens, "tool_calls": 0,
            "turn": benchmark.digest([thread, turn]), "request": benchmark.digest(request),
            "invocation": "CONFIRMED" if observed else "NO_INJECTION_OBSERVED"}


def prompt(protocol, profile):
    refs = ["$" + label for label in protocol["profiles"][profile]]
    return " ".join(refs + [protocol["tasks"]["T03"]["brief"] + FORMAT])


class Host:
    """Synchronous stdio. One new server, thread and turn per profile."""
    def __init__(self, process):
        self.process = process
        self.pending = b""
        self.early = []
        self.seq = 0
        self.deadline = monotonic() + 30

    def send(self, method, params, seq=None):
        request = {"method": method, "params": params}
        if seq is not None:
            request["id"] = seq
        self.process.stdin.write((json.dumps(request) + "\n").encode())
        self.process.stdin.flush()

    def read(self):
        while b"\n" not in self.pending:
            wait = self.deadline - monotonic()
            stream = self.process.stdout
            if wait <= 0 or not select.select([stream], [], [], wait)[0]:
                raise TimeoutError
            data = os.read(stream.fileno(), 65536)
            require(data and len(self.pending) < 2_000_000, "stream closed or too large")
            self.pending += data
        line, self.pending = self.pending.split(b"\n", 1)
        if monotonic() >= self.deadline:
            raise TimeoutError
        return json.loads(line)

    def call(self, method, params):
        self.seq += 1
        self.send(method, params, self.seq)
        while True:
            event = self.read()
            if "id" in event:
                require(event["id"] == self.seq and "result" in event, "RPC failure " + method)
                return event["result"]
            if method == "turn/start":
                require(len(self.early) < 128, "too many early events")
                self.early.append(event)
                continue
            require(event.get("method") not in ("error", "turn/started", "rawResponseItem/completed",
                                                "item/started", "hook/started"), "unexpected host activity")

    def events(self):
        while True:
            event = self.early.pop(0) if self.early else self.read()
            if monotonic() >= self.deadline:
                raise TimeoutError
            yield event
            if event.get("method") == "turn/completed":
                break


def preflight(host, root, names):
    host.call("initialize", {"clientInfo": {"name":"vdf_pilot", "version":"1.0"},
                             "capabilities":{"experimentalApi":True}})
    host.send("initialized", {})
    account = host.call("account/read", {"refreshToken":False})["account"]
    require(account and account["type"] == "chatgpt", "requires existing ChatGPT sign-in")
    limits = host.call("account/rateLimits/read", {})
    check_limits((limits.get("rateLimitsByLimitId") or {}).get("codex") or limits["rateLimits"])
    work = str(root / "work")
    host.call("skills/extraRoots/set", {"extraRoots":[str(root / "skills")]})
    catalog = host.call("skills/list", {"cwds":[work], "forceReload":True})["data"][0]
    for name in names:
        path = str(root / "skills" / name / "SKILL.md")
        require(any(s["name"] == name and s["enabled"] and s["path"] == path
                    and s["scope"] == "user" for s in catalog["skills"]), "missing exact staged skill")
    info = host.call("thread/start", {
        "cwd":work, "ephemeral":True, "baseInstructions":BASE, "developerInstructions":RULES,
        "environments":[], "experimentalRawEvents":True, "allowProviderModelFallback":False,
        "approvalPolicy":"never", "sandbox":"read-only",
        "config":{"web_search":"disabled", "memories.use_memories":False, "memories.generate_memories":False},
    })
    thread = info["thread"]
    require(thread["ephemeral"] and not thread.get("path") and info["cwd"] == work
            and info["modelProvider"] == "openai" and info["model"] and info["reasoningEffort"]
            and info["serviceTier"] == "default" and not info["instructionSources"]
            and info["approvalPolicy"] == "never" and info["sandbox"]["type"] == "readOnly"
            and info["sandbox"]["networkAccess"] is False, "unsafe thread settings")
    hooks = host.call("hooks/list", {"threadId":thread["id"]})["data"]
    require(hooks and all(not x["errors"] and not any(h["enabled"] for h in x["hooks"])
                          for x in hooks), "hook isolation unavailable")
    return thread["id"], info["model"], info["reasoningEffort"]


def command(root):
    require(sys.version_info >= (3, 11), "live runs require Python 3.11+ for TOML parsing")
    import tomllib

    digest = sha256()
    with HOST.open("rb") as binary:
        for chunk in iter(lambda: binary.read(1024*1024), b""):
            digest.update(chunk)
    require(digest.hexdigest() == HOST_HASH, "unreviewed host")
    args = [str(HOST), "app-server", "--stdio", "--forced-login-method", "chatgpt",
            "--log-dir", str(root / "logs")]
    for flag in ("apps", "multi_agent", "multi_agent_v2", "shell_tool", "unified_exec",
                 "memories", "plugins", "skill_mcp_dependency_install", "shell_snapshot"):
        args.extend(["--disable", flag])
    with (Path.home()/".codex/config.toml").open("rb") as config:
        servers = tomllib.load(config).get("mcp_servers", {})
    require(isinstance(servers, dict), "invalid server configuration")
    for server in sorted(servers):
        require(re.fullmatch("[A-Za-z0-9_-]+", server), "cannot safely disable server")
        args.extend(["-c", f"mcp_servers.{server}.enabled=false"])
    return args


def dispatch(host, thread, expected, actual, inputs, tracker):
    require(expected is None or expected == actual, "model drift before dispatch")
    inventory = host.call("mcpServerStatus/list", {"threadId":thread})
    require(inventory.get("data") == [] and inventory.get("nextCursor") is None, "unverified tool isolation")
    tracker["stage"] = "turn/start"
    start = monotonic()
    host.deadline = start + 60
    return host.call("turn/start", {"threadId":thread, "input":inputs})["turn"]["id"], start


def trial(profile, protocol, files, expected, tracker):
    names = [label.split()[0] for label in protocol["profiles"][profile]]
    request = prompt(protocol, profile)
    with tempfile.TemporaryDirectory(dir="/private/tmp") as scratch:
        root = Path(scratch)
        work = root / "work"
        work.mkdir()
        staged = {}
        for path, data in files.items():
            if any(path.startswith("skills/" + n + "/") for n in SKILLS):
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                staged[target] = data
        inputs = [{"type":"text", "text":request, "text_elements":[]}]
        inputs.extend({"type":"skill", "name":n, "path":str(root/"skills"/n/"SKILL.md")} for n in names)
        env = {"HOME":str(Path.home()), "PATH":"/usr/bin:/bin", "TMPDIR":scratch}
        with subprocess.Popen(command(root), cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, bufsize=0) as child:
            try:
                host = Host(child)
                thread, model, effort = preflight(host, root, names)
                turn, start = dispatch(host, thread, expected, (model, effort), inputs, tracker)
                tracker["stage"] = "observe"
                case = observe(host.events(), thread, turn, root, request, names, files)
                elapsed = monotonic() - start
                if elapsed > 60:
                    raise TimeoutError
                case.update(model=model, effort=effort, elapsed_ms=round(elapsed*1000))
            finally:
                child.terminate()
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    child.kill()
        require(not any(work.iterdir()) and all(not p.is_symlink() and p.read_bytes() == data
                for p, data in staged.items()), "workspace or input drift")
        return case


def save(db, key, receipt):
    with db:
        db.execute("INSERT OR REPLACE INTO pilot_runs VALUES (?,?,?)",
                   (key, benchmark.encode(receipt), benchmark.digest([key, receipt])))


def run(state):
    metadata, files = benchmark.snapshot()
    protocol = metadata["protocol"]
    key = uuid4().hex
    cases = {}
    expected = None
    receipt = {"created": datetime.now(timezone.utc).isoformat(), "status":"INCOMPLETE",
               "task":"T03", "order":ORDER, "cases":cases, "inputs":benchmark.INPUTS,
               "host":HOST_HASH, "runner":sha256(Path(__file__).read_bytes()).hexdigest()}
    with closing(benchmark.database(state)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS pilot_runs (id TEXT PRIMARY KEY, body TEXT, checksum TEXT)")
        for profile in ORDER:
            receipt["attempted"] = profile
            save(db, key, receipt)
            tracker = {"stage":"preflight"}
            started = monotonic()
            try:
                case = trial(profile, protocol, files, expected, tracker)
                if case["elapsed_ms"] > 60000:
                    raise TimeoutError
                tracker["stage"] = "grade"
                case["checks"] = grade(case["answer"], files)
                cases[profile] = case
                require(len({(c["model"], c["effort"]) for c in cases.values()}) == 1, "model drift")
                expected = (case["model"], case["effort"])
            except (Exception, KeyboardInterrupt) as exc:
                receipt["failure"] = dict(tracker, error=type(exc).__name__,
                                          total_ms=round((monotonic()-started)*1000))
                save(db, key, receipt)
                print("INCOMPLETE", key, "stopped at", profile, file=sys.stderr)
                raise
        receipt["status"] = "COMPLETE"
        save(db, key, receipt)
    return key


def verify(state, key):
    metadata, files = benchmark.snapshot()
    protocol = metadata["protocol"]
    with closing(benchmark.database(state, read_only=True)) as db:
        row = db.execute("SELECT body,checksum FROM pilot_runs WHERE id=?", (key,)).fetchone()
    require(row is not None, "unknown run")
    data = json.loads(row[0])
    require(row[1] == benchmark.digest([key, data]) and data.get("status") == "COMPLETE"
            and data.get("attempted") == ORDER[-1] and "failure" not in data
            and data["host"] == HOST_HASH
            and data["runner"] in (ORIGINAL_RUNNER, sha256(Path(__file__).read_bytes()).hexdigest())
            and data["task"] == "T03" and data["inputs"] == benchmark.INPUTS
            and data["order"] == ORDER and set(data["cases"]) == set(ORDER), "invalid or incomplete pilot")
    cases = data["cases"]
    require(len({(c["model"], c["effort"]) for c in cases.values()}) == 1
            and len({c["turn"] for c in cases.values()}) == 4, "inconsistent trial provenance")
    for profile, case in cases.items():
        require(all(isinstance(case[k], str) and case[k].strip() for k in ("model", "effort"))
                and isinstance(case["answer"], str) and len(case["answer"].encode()) <= 2048
                and type(case["tool_calls"]) is int and case["tool_calls"] == 0
                and type(case["elapsed_ms"]) is int and 0 <= case["elapsed_ms"] <= 60000
                and (case["tokens"] is None or type(case["tokens"]) is int and case["tokens"] >= 0)
                and re.fullmatch("[0-9a-f]{64}", case["turn"]), "invalid trial measurements")
        names = [label.split()[0] for label in protocol["profiles"][profile]]
        expected = {n:sha256(files["skills/"+n+"/SKILL.md"]).hexdigest() for n in names}
        require(case["observed"] == expected
                and case["invocation"] == ("CONFIRMED" if names else "NO_INJECTION_OBSERVED")
                and case["request"] == benchmark.digest(prompt(protocol, profile))
                and case["checks"] == grade(case["answer"], files), "evidence mismatch")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run-four", action="store_true", help="use included usage for four live T03 turns")
    mode.add_argument("--verify", metavar="ID", help="regrade a saved pilot offline")
    args = parser.parse_args()
    try:
        key = run(benchmark.STATE) if args.run_four else args.verify
        data = verify(benchmark.STATE, key)
    except (OSError, ValueError, KeyError, IndexError, TypeError, sqlite3.Error,
            subprocess.SubprocessError, KeyboardInterrupt) as exc:
        print("No verified pilot.", type(exc).__name__, file=sys.stderr)
        return 1
    first = data["cases"]["A"]
    print("T03 development pilot", key, first["model"], first["effort"])
    for profile, case in sorted(data["cases"].items()):
        status = "PASS" if all(case["checks"].values()) else "FAIL"
        print(profile, case["invocation"], status, "tokens", case["tokens"] if case["tokens"] is not None
              else "UNKNOWN", "elapsed_ms", case["elapsed_ms"])
    print("One planning decision per profile. Cost NOT_MEASURED. No performance ranking.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
