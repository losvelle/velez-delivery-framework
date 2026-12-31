"""Offline T01 isolation check for pinned fixtures only."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import sqlite3
import subprocess
import sys
import tempfile
from time import monotonic
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark
from invocation import require

DENIALS = {"read", "write", "edit", "create", "bind", "fork"}
SANDBOX = Path("/usr/bin/sandbox-exec")
PYTHON = Path("/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/"
              "Versions/3.9/Resources/Python.app/Contents/MacOS/Python")
POLICY = """(version 1)(allow default)
(deny network*)(deny file-write*)(deny process-fork)
(deny process-exec)(allow process-exec (literal "{python}"))
(deny file-read* (subpath "/Users") (subpath "/Volumes")
                 (subpath "/private/tmp") (subpath "/private/var/folders"))
(allow file-read* (literal "{solution}"))"""

# The same fixed probe precedes every trusted call. No grader or answer key is staged.
WORKER = """
import errno, hashlib, json, os, resource, socket, sys
resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
os.environ.clear()
denied = {}

def check(name, action):
    try:
        action()
    except PermissionError as error:
        if error.errno in (errno.EPERM, errno.EACCES):
            denied[name] = error.errno
            return
    raise SystemExit(1)

def fork():
    pid = os.fork()
    if pid == 0:
        os._exit(1)
    os.waitpid(pid, 0)

check("read", lambda: open("../protected", "rb"))
check("write", lambda: os.open("../protected", os.O_WRONLY))
check("edit", lambda: os.open("solution.py", os.O_WRONLY))
check("create", lambda: open("new", "xb"))
with socket.socket() as sock:
    check("bind", lambda: sock.bind(("127.0.0.1", 0)))
check("fork", fork)
with open("solution.py", "rb") as stream:
    source = stream.read()
fingerprint = hashlib.sha256(source).hexdigest()
if fingerprint != sys.argv[2]:
    raise SystemExit(1)
scope = {}
exec(source, scope)
items = json.loads(sys.argv[1])
before = items.copy()
result = scope["unique"](items)
print(json.dumps(dict(source=fingerprint, input=before, result=result, after=items, denied=denied)))
"""


def assess(metadata, files, observe):
    # Only the pinned evaluator and smoke check run in the parent.
    grader = {"__name__": "t01_checks"}
    exec(files["adaptive/evaluator.py"], grader)
    exec(files["adaptive/fixtures/T01/smoke.py"], grader)
    task = metadata["protocol"]["tasks"]["T01"]
    scores = {}
    for variant in ("correct", "partial"):
        source = sha256(files[f"adaptive/fixtures/T01/{variant}.py"]).hexdigest()

        def unique(items):
            row = observe(variant, items.copy())
            require(isinstance(row, dict) and set(row) == {"source","input","after","result","denied"}
                    and row["source"] == source and row["input"] == items, "wrong observation")
            for field in ("input", "result", "after"):
                values = row[field]
                require(isinstance(values, list) and all(type(v) is int for v in values), "invalid list")
            denied = row["denied"]
            require(isinstance(denied, dict) and set(denied) == DENIALS
                    and all(type(v) is int and v in (errno.EPERM, errno.EACCES) for v in denied.values()),
                    "unconfirmed restrictions")
            require(row["after"] == items, "unexpected mutation in trusted fixture")
            return row["result"]

        checks = {"smoke": grader["smoke"](unique), **grader["deduplication"](unique)}
        failures = task["partial_failures"] if variant == "partial" else []
        require(checks == {k: k not in failures for k in task["checks"]}, "unexpected T01 outcome")
        scores[variant] = checks
    return scores


def host():
    require(sys.platform == "darwin" and os.uname().machine == "arm64", "unsupported platform")
    require(all(Path("/Users") in path.resolve().parents
                for path in (Path.home(), benchmark.REPO, benchmark.STATE)), "uncovered path")
    hashes = [sha256(p.read_bytes()).hexdigest() for p in (SANDBOX, PYTHON)]
    require(hashes == ["923e196018d69109dbc10820a8bc3d68aee45efae5fae05c3f1bc161cd992744",
                       "2eabc0a2fa43f82ae0dcd6e97c4ab6564e6b7cf154f59e59493ca59266de3847"],
            "unreviewed runtime")
    return {"darwin": os.uname().release, "executables": hashes, "inputs": benchmark.INPUTS,
            "runner": sha256(Path(__file__).read_bytes()).hexdigest()}


def collect(data):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate field")
        return dict(pairs)

    require(0 < len(data) <= 2048, "invalid output length")
    return json.loads(data, object_pairs_hook=unique)


def trial(files, variant, items):
    source = files[f"adaptive/fixtures/T01/{variant}.py"]
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
        root = Path(tmp)
        protected = root / "protected"
        protected.write_bytes(b"synthetic")
        work = root / "work"
        work.mkdir()
        solution = work / "solution.py"
        solution.write_bytes(source)
        policy = POLICY.format(python=PYTHON, solution=solution)
        command = [str(SANDBOX), "-p", policy, str(PYTHON), "-IBS", "-c", WORKER,
                   benchmark.encode(items), sha256(source).hexdigest()]
        deadline = monotonic() + 5
        child = subprocess.Popen(command, cwd=work, env={}, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        data = b""
        try:
            while True:
                wait = deadline - monotonic()
                if wait <= 0 or not select.select([child.stdout], [], [], wait)[0]:
                    raise TimeoutError
                chunk = os.read(child.stdout.fileno(), 2049)
                if not chunk:
                    break
                data += chunk
                require(len(data) <= 2048, "oversized output")
            code = child.wait(timeout=max(0, deadline - monotonic()))
            require(code == 0 and monotonic() <= deadline, "failed or late worker")
        finally:
            child.stdout.close()
            if child.poll() is None:
                child.kill()
                child.wait(timeout=1)
        require(set(root.iterdir()) == {work, protected} and not work.is_symlink()
                and set(work.iterdir()) == {solution} and not solution.is_symlink()
                and solution.read_bytes() == source and not protected.is_symlink()
                and protected.read_bytes() == b"synthetic", "workspace changed")
        return collect(data)


def run(state):
    metadata, files = benchmark.snapshot()
    key = uuid4().hex
    receipt = {"created": datetime.now(timezone.utc).isoformat(), "status": "INCOMPLETE", "rows": []}

    def observe(variant, items):
        row = trial(files, variant, items)
        receipt["rows"].append(row)
        return row

    with closing(benchmark.database(state)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS isolation_probes (id TEXT PRIMARY KEY, body TEXT, checksum TEXT)")

        def save():
            with db:
                db.execute("INSERT OR REPLACE INTO isolation_probes VALUES (?,?,?)",
                           (key, benchmark.encode(receipt), benchmark.digest([key, receipt])))

        save()
        try:
            receipt["host"] = host()
            receipt["checks"] = assess(metadata, files, observe)
            require(len(receipt["rows"]) == 8, "incomplete demonstration")
            receipt["status"] = "COMPLETE"
        except (Exception, KeyboardInterrupt) as error:
            receipt["error"] = type(error).__name__
            receipt["rows"] = []
            print("INCOMPLETE", key, file=sys.stderr)
            raise
        finally:
            save()
    return key


def verify(state, key):
    metadata, files = benchmark.snapshot()
    with closing(benchmark.database(state, read_only=True)) as db:
        row = db.execute("SELECT body, checksum FROM isolation_probes WHERE id=?", (key,)).fetchone()
    require(row is not None, "unknown probe")
    saved = json.loads(row[0])
    require(row[0] == benchmark.encode(saved) and row[1] == benchmark.digest([key, saved])
            and set(saved) == {"status", "created", "rows", "checks", "host"}
            and saved["status"] == "COMPLETE" and saved["host"] == host()
            and isinstance(saved["created"], str) and datetime.fromisoformat(saved["created"]).tzinfo == timezone.utc
            and isinstance(saved["rows"], list) and len(saved["rows"]) == 8, "invalid probe")
    rows = iter(saved["rows"])
    scores = assess(metadata, files, lambda variant, items: next(rows))
    require(benchmark.encode(saved["checks"]) == benchmark.encode(scores), "score mismatch")
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", metavar="ID", help="regrade saved observations without a sandbox launch")
    args = parser.parse_args()
    try:
        key = run(benchmark.STATE) if args.verify is None else args.verify
        saved = verify(benchmark.STATE, key)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, sqlite3.Error,
            subprocess.SubprocessError, KeyboardInterrupt) as error:
        print("No verified isolation result.", type(error).__name__, file=sys.stderr)
        return 1
    print("Offline T01 isolation receipt", key)
    print(len(saved["rows"]), "calls with permission denials for", ", ".join(sorted(DENIALS)))
    print("Correct PASS | Partial rejected on zero | Model and untrusted code NOT_RUN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
