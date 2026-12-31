"""Measure local Codex skill injection before inference. No existing sessions are read."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import select
import sqlite3
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark

VERSION = "0.133.0"
SKILLS = ("ponytail", "tdd", "velez-delivery")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def message(event):
    item = event["payload"]
    require(event["type"] == "response_item" and item["type"] == "message"
            and item["role"] == "user", "unexpected message")
    part, = item["content"]
    require(part["type"] == "input_text", "unexpected content")
    return part["text"]


def assess(events, session, root, request, expected, files):
    """Accept one new exec turn and only exact, separate host-injected user messages."""
    work = str(root / "work")
    require(len(events) >= 5, "incomplete host record")
    meta, start = events[0]["payload"], events[1]["payload"]
    require(events[0]["type"] == "session_meta" and meta["id"] == session and session
            and meta["cwd"] == work and meta["cli_version"] == VERSION
            and meta["source"] == "exec" and meta["originator"] == "codex_exec", "wrong session")
    require(events[1]["type"] == "event_msg" and start["type"] == "task_started"
            and start["turn_id"], "missing turn start")
    i = 2
    while i < len(events) and events[i]["type"] == "response_item":
        item = events[i]["payload"]
        require(item["type"] == "message" and (item["role"] == "developer" or
                message(events[i]).startswith("<environment_context>")), "unexpected preamble")
        i += 1
    require(i + 2 < len(events), "incomplete request")
    context = events[i]["payload"]
    require(events[i]["type"] == "turn_context" and context["turn_id"] == start["turn_id"]
            and context["cwd"] == work and context["sandbox_policy"]["type"] == "read-only",
            "wrong turn or sandbox")
    action = events[i+2]["payload"]
    require(message(events[i+1]) == request and events[i+2]["type"] == "event_msg"
            and action["type"] == "user_message" and action["message"] == request, "wrong request")

    observed = {}
    for event in events[i+3:]:
        text = message(event)
        for name in expected:
            path = "skills/" + name + "/SKILL.md"
            prefix = f"<skill>\n<name>{name}</name>\n<path>{root / '.codex' / path}</path>\n"
            if text.startswith(prefix) and text.endswith("\n</skill>"):
                body = text[len(prefix):-len("\n</skill>")].encode()
                require(name not in observed and body == files[path], "duplicate or altered skill")
                observed[name] = sha256(body).hexdigest()
                break
        else:
            raise ValueError("unexpected injection or unmatched path")
    require(set(observed) == set(expected), "missing skill injection")
    return {"status": "CONFIRMED" if observed else "UNKNOWN", "observed": observed,
            "order": list(observed), "turn": benchmark.digest([session, start["turn_id"]]),
            "request_sha256": sha256(request.encode()).hexdigest()}


HOST = Path("/opt/homebrew/lib/node_modules/@openai/codex/node_modules/"
            "@openai/codex-darwin-arm64/vendor/aarch64-apple-darwin/bin/codex")
HOST_SHA256 = "531957aaf16c742232ce6ea495ddc0208d959ea156b84a89cffad3f1b4d07efc"


def check_host():
    require(sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file(),
            "macOS sandbox unavailable")
    digest = sha256()
    with HOST.open("rb") as binary:
        for chunk in iter(lambda: binary.read(1024 * 1024), b""):
            digest.update(chunk)
    require(digest.hexdigest() == HOST_SHA256, "unreviewed Codex binary")


def host_session(stream):
    require([e["type"] for e in stream] == ["thread.started", "turn.started", "error"]
            and stream[-1]["message"].startswith("Reconnecting..."), "no offline transport boundary")
    return stream[0]["thread_id"]


def capture(root, request):
    # The OS denies networking before launch. A reconnect is only a stopping point.
    profile = ('(version 1)(allow default)(deny network*)(deny file-write*)'
               f'(allow file-write* (subpath "{root}") (literal "/dev/null"))'
               f'(deny file-read* (subpath {json.dumps(str(Path.home()))}))')
    env = {"HOME": str(root), "CODEX_HOME": str(root / ".codex"),
           "TMPDIR": str(root), "PATH": "/usr/bin:/bin"}
    command = ["/usr/bin/sandbox-exec", "-p", profile, str(HOST), "exec", "--json",
               "--sandbox", "read-only", "--skip-git-repo-check",
               "-c", 'cli_auth_credentials_store="file"', "-c", "analytics.enabled=false", request]
    with subprocess.Popen(command, cwd=root / "work", env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        deadline = time.monotonic() + 12
        data = b""
        try:
            while data.count(b"\n") < 3:
                wait = deadline - time.monotonic()
                require(wait > 0 and select.select([child.stdout], [], [], wait)[0], "host timeout")
                chunk = os.read(child.stdout.fileno(), 8192)
                require(chunk and len(data) + len(chunk) <= 65536, "incomplete or oversized output")
                data += chunk
            return host_session([json.loads(line) for line in data.splitlines()])
        finally:
            if child.poll() is None:
                child.kill()


def trial(labels, files):
    names = [label.split()[0] for label in labels]
    tokens = ["$" + label for label in labels]
    request = " ".join(tokens + [f"Synthetic invocation check {uuid4().hex}. No tools or edits."])
    with tempfile.TemporaryDirectory(dir="/private/tmp") as scratch:
        root = Path(scratch)
        work = root / "work"
        work.mkdir()
        home = root / ".codex"
        copies = {}
        for name in SKILLS:
            for path, data in files.items():
                if path.startswith("skills/" + name + "/"):
                    target = home / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                    copies[target] = data

        session = capture(root, request)
        require(not any(work.iterdir()), "unexpected workspace change")
        require(all(not p.is_symlink() and p.read_bytes() == data for p, data in copies.items()),
                "skill changed during probe")
        logs = list(home.glob("sessions/**/*.jsonl"))
        require(len(logs) == 1 and not logs[0].is_symlink() and logs[0].stat().st_size < 2_000_000,
                "missing or ambiguous host record")
        events = [json.loads(line) for line in logs[0].read_bytes().splitlines()]
        return assess(events, session, root, request, names, files)


def run(state):
    metadata, files = benchmark.snapshot()
    check_host()
    profiles = metadata["protocol"]["profiles"]
    cases = {key: trial(labels, files) for key, labels in profiles.items()}
    require(len({case["turn"] for case in cases.values()}) == len(cases), "reused turn")
    receipt = {
        "schema": 1, "created": datetime.now(timezone.utc).isoformat(),
        "host": "codex exec", "version": VERSION, "host_sha256": HOST_SHA256,
        "probe_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "inputs_sha256": benchmark.INPUTS, "profiles": profiles, "cases": cases,
        "turn_result": "STOPPED_AT_OFFLINE_TRANSPORT", "model_execution": "NOT_RUN",
    }
    key = benchmark.digest(receipt)
    with closing(benchmark.database(state)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS invocation_probes (id TEXT PRIMARY KEY, receipt TEXT)")
        db.execute("INSERT INTO invocation_probes VALUES (?, ?)", (key, benchmark.encode(receipt)))
    return key


def verify(state, key):
    with closing(benchmark.database(state, read_only=True)) as db:
        row = db.execute("SELECT receipt FROM invocation_probes WHERE id=?", (key,)).fetchone()
    require(row is not None and sha256(row[0].encode()).hexdigest() == key, "unknown or altered receipt")
    receipt = json.loads(row[0])
    metadata, files = benchmark.snapshot()
    profiles = metadata["protocol"]["profiles"]
    require(receipt.get("schema") == 1 and receipt.get("host") == "codex exec"
            and receipt.get("turn_result") == "STOPPED_AT_OFFLINE_TRANSPORT"
            and receipt.get("model_execution") == "NOT_RUN", "wrong host or completion status")
    require(receipt["inputs_sha256"] == benchmark.INPUTS and receipt["host_sha256"] == HOST_SHA256
            and receipt["version"] == VERSION and receipt["profiles"] == profiles
            and receipt["probe_sha256"] == sha256(Path(__file__).read_bytes()).hexdigest()
            and set(receipt["cases"]) == set(profiles), "receipt version mismatch")
    for field in ("turn", "request_sha256"):
        fingerprints = [case.get(field) for case in receipt["cases"].values()]
        require(all(isinstance(f, str) and re.fullmatch("[0-9a-f]{64}", f) for f in fingerprints)
                and len(set(fingerprints)) == len(profiles), "missing or reused fingerprint")
    for label, skills in profiles.items():
        case = receipt["cases"][label]
        names = [s.split()[0] for s in skills]
        expected = {n: sha256(files["skills/" + n + "/SKILL.md"]).hexdigest() for n in names}
        require(case["observed"] == expected and sorted(case["order"]) == sorted(names)
                and case["status"] == ("CONFIRMED" if names else "UNKNOWN"), "invalid evidence")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", metavar="ID", help="read a private receipt without launching Codex")
    args = parser.parse_args()
    try:
        key = run(benchmark.STATE) if args.verify is None else args.verify
        receipt = verify(benchmark.STATE, key)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, sqlite3.Error,
            KeyboardInterrupt) as error:
        print("UNKNOWN | No verified probe.", type(error).__name__, file=sys.stderr)
        return 1
    print("Codex", VERSION, "| host injection only | receipt", key)
    for label, case in receipt["cases"].items():
        print(label, case["status"], ", ".join(case["order"]) or "no injection observed before stop")
    print("Network blocked. Turns stopped before inference. Model behavior and performance NOT_MEASURED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
