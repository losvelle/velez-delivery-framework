"""Manually run the 24 trusted VDF development examples. No agent execution."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import monotonic
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
STATE = Path.home() / "Library/Application Support/VDF Adaptive"
# Reviewed input set. A change needs review and a new benchmark version.
INPUTS = "27f9015f80b449afe293b88b516bed4151e3701d0746a5ca16e962df48dc3da9"


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def snapshot():
    paths = [ROOT / "benchmark.json", ROOT / "evaluator.py"]
    for folder in (ROOT / "fixtures", REPO / "skills", REPO / "agents", REPO / "settings"):
        if folder.is_symlink():
            raise ValueError("INVALID input directory")
        paths.extend(folder.rglob("*"))
    files = {}
    for path in paths:
        if path.is_symlink():
            raise ValueError("INVALID input link")
        if path.is_file():
            files[path.relative_to(REPO).as_posix()] = path.read_bytes()
    hashes = {name: sha256(data).hexdigest() for name, data in files.items()}
    if digest(hashes) != INPUTS:
        raise ValueError("INVALID benchmark or reference package drift")

    registry = {}
    for name, value in hashes.items():
        if name.endswith("/SKILL.md"):
            prefix = name[:-len("SKILL.md")]
            registry[prefix] = digest({p: h for p, h in hashes.items() if p.startswith(prefix)})
        elif name.startswith("agents/"):
            registry[name] = value
    metadata = {
        "protocol": json.loads(files["adaptive/benchmark.json"]),
        "inputs_sha256": INPUTS,
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "evaluator_sha256": hashes["adaptive/evaluator.py"],
        "registry": registry,
        "python": sys.version.split()[0],
        "mode": "offline-fixture",
        "invocation": "NOT_RUN",
        "model": None, "model_tokens": None, "model_cost": None,
        "missing_reason": "No agent or model ran",
    }
    return metadata, files


def cells(protocol):
    for profile in sorted(protocol["profiles"]):
        for task in sorted(protocol["tasks"]):
            for variant in ("correct", "partial"):
                yield profile, task, variant


def grade(output, required):
    if not output or not output.strip():
        return "INCOMPLETE", "missing output", {}

    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate check")
        return result

    try:
        checks = json.loads(output, object_pairs_hook=unique_keys)
    except (ValueError, TypeError):
        return "INVALID", "invalid JSON", {}
    if (not isinstance(checks, dict) or set(checks).difference(required)
            or any(type(value) is not bool for value in checks.values())):
        return "INVALID", "invalid check data", {}
    if set(checks) != set(required):
        return "INCOMPLETE", "missing checks", checks
    return ("PASS" if all(checks.values()) else "FAIL"), None, checks


def workspace_unchanged(base, work, expected, evaluator):
    if set(base.iterdir()) != {work, base / "evaluator.py"}:
        return False
    if work.is_symlink() or not work.is_dir() or {p.name for p in work.iterdir()} != set(expected):
        return False
    inputs = {work / name: data for name, data in expected.items()}
    inputs[base / "evaluator.py"] = evaluator
    return all(not path.is_symlink() and path.is_file() and path.read_bytes() == data
               for path, data in inputs.items())


def evaluate(state, files, task, variant, required):
    prefix = "adaptive/fixtures/" + task + "/"
    suffix = ".json" if task == "T03" else ".py"
    artifact = files[prefix + variant + suffix]
    expected = {} if task == "T03" else {
        "solution.py": artifact, "smoke.py": files[prefix + "smoke.py"],
    }
    with tempfile.TemporaryDirectory(dir=state) as scratch:
        base = Path(scratch)
        evaluator = base / "evaluator.py"
        evaluator.write_bytes(files["adaptive/evaluator.py"])
        work = base / "work"
        work.mkdir()
        for name, data in expected.items():
            (work / name).write_bytes(data)
        started = monotonic()
        code, checks = None, {}
        try:
            child = subprocess.run(
                [sys.executable, "-IB", str(evaluator), task], cwd=work, env={},
                input=artifact.decode() if task == "T03" else "",
                capture_output=True, text=True, timeout=10,
            )
            code = child.returncode
            if code:
                verdict, reason = "INCOMPLETE", "evaluator error"
            else:
                verdict, reason, checks = grade(child.stdout, required)
        except subprocess.TimeoutExpired:
            verdict, reason = "INCOMPLETE", "timeout"
        except KeyboardInterrupt:
            verdict, reason = "INCOMPLETE", "interrupted"
        except OSError:
            verdict, reason = "INCOMPLETE", "could not launch evaluator"
        elapsed = round((monotonic() - started) * 1000)
        unchanged = workspace_unchanged(base, work, expected, files["adaptive/evaluator.py"])
        if not unchanged:
            verdict, reason = "INVALID", "unauthorized workspace change"
    return {
        "artifact_sha256": sha256(artifact).hexdigest(), "exit_code": code,
        "elapsed_ms": elapsed, "verdict": verdict, "reason": reason, "checks": checks,
        "workspace_unchanged": unchanged,
    }


def database(state, read_only=False):
    state = state.resolve()
    if (state == REPO or REPO in state.parents
            or any((p / ".git").exists() for p in [state, *state.parents])):
        raise ValueError("INVALID evidence directory inside checkout")
    path = state / "evidence.sqlite3"
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError("INVALID evidence file")
    if read_only:
        return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix" and state.stat().st_mode & 0o077:
        raise ValueError("INVALID evidence directory must be private")
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS experiments (
            id TEXT PRIMARY KEY, started TEXT, status TEXT, metadata TEXT,
            evidence_sha256 TEXT, normalized_sha256 TEXT
        );
        CREATE TABLE IF NOT EXISTS attempts (
            experiment TEXT, profile TEXT, task TEXT, variant TEXT, evidence TEXT,
            PRIMARY KEY (experiment, profile, task, variant)
        );
    """)
    return db


def normalized(metadata, rows):
    protocol = metadata["protocol"]
    if [row[:3] for row in rows] != list(cells(protocol)) or len(rows) != 24:
        raise ValueError("INVALID experiment matrix")
    stable = []
    for profile, task, variant, record in rows:
        definition = protocol["tasks"][task]
        failures = [] if variant == "correct" else definition["partial_failures"]
        expected = {k: k not in failures for k in definition["checks"]}
        if (record["checks"] != expected or record["exit_code"] != 0
                or record["workspace_unchanged"] is not True
                or record["verdict"] != ("FAIL" if failures else "PASS")):
            raise ValueError("INVALID unexpected result for " + "/".join((profile, task, variant)))
        stable.append((profile, task, variant, record["artifact_sha256"], record["checks"]))
    return digest([metadata, stable])


def verify(state, key, show=False):
    metadata, _ = snapshot()
    with closing(database(state, read_only=True)) as db:
        row = db.execute(
            "SELECT status, metadata, evidence_sha256, normalized_sha256, started FROM experiments WHERE id=?",
            (key,),
        ).fetchone()
        if not row or row[0] != "MATCH":
            raise ValueError("INCOMPLETE or unknown experiment")
        rows = db.execute(
            "SELECT profile, task, variant, evidence FROM attempts WHERE experiment=? "
            "ORDER BY profile, task, variant", (key,),
        ).fetchall()
    if row[1] != encode(metadata) or row[2] != digest([key, row[4], row[1], rows]):
        raise ValueError("INVALID evidence or version mismatch")
    results = [(p, t, v, json.loads(data)) for p, t, v, data in rows]
    if row[3] != normalized(metadata, results):
        raise ValueError("INVALID normalized results")
    if show:
        report(key, row[3], results)
    return row[3]


def run(state):
    metadata, files = snapshot()
    protocol = metadata["protocol"]
    key = uuid4().hex
    started = datetime.now(timezone.utc).isoformat()
    results = []
    with closing(database(state)) as db:
        with db:
            db.execute("INSERT INTO experiments VALUES (?, ?, 'INCOMPLETE', ?, NULL, NULL)",
                       (key, started, encode(metadata)))
        for profile, task, variant in cells(protocol):
            evidence = evaluate(state, files, task, variant, protocol["tasks"][task]["checks"])
            results.append((profile, task, variant, evidence))
            with db:
                db.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, ?)",
                           (key, profile, task, variant, encode(evidence)))
                if evidence["verdict"] in ("INVALID", "INCOMPLETE"):
                    db.execute("UPDATE experiments SET status=? WHERE id=?", (evidence["verdict"], key))
                    return evidence["verdict"], key

        try:
            stable = normalized(metadata, results)
            rows = [(p, t, v, encode(record)) for p, t, v, record in results]
            with db:
                db.execute("UPDATE experiments SET status='MATCH', evidence_sha256=?, "
                           "normalized_sha256=? WHERE id=?",
                           (digest([key, started, encode(metadata), rows]), stable, key))
            verify(state, key)
        except (ValueError, sqlite3.Error, OSError):
            with db:
                db.execute("UPDATE experiments SET status='INVALID' WHERE id=?", (key,))
            raise
    return "MATCH", key


def report(key, stable, results):
    print("VDF Adaptive | offline synthetic development fixtures")
    print("Experiment", key)
    print("Normalized SHA-256", stable)
    passed = sum(record["verdict"] == "PASS" for _, _, _, record in results)
    print(f"{len(results)}/24 expected outcomes matched | {passed} PASS | {len(results)-passed} deliberate FAIL")
    print("Each of A, B, C, D reproduced the same results. Profiles are labels only.")
    for profile, task, variant, record in results:
        if profile == "A" and variant == "partial":
            failures = [k for k, ok in record["checks"].items() if not ok]
            print(task, "rejected on", ", ".join(failures))
    print("Skill invocation NOT_RUN | AI competence, tokens and cost NOT_MEASURED")
    print("Comparative AI improvement NOT_ESTABLISHED")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", metavar="ID", help="read back a completed experiment without replay")
    args = parser.parse_args()
    try:
        if args.verify is None:
            status, key = run(STATE)
            if status != "MATCH":
                print(status, key, file=sys.stderr)
                return 1
        else:
            key = args.verify
        verify(STATE, key, show=True)
    except (OSError, ValueError, sqlite3.Error, KeyboardInterrupt) as error:
        print("No verified result.", str(error), file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
