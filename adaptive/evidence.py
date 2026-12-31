"""Private evidence from one externally reviewed, matched cohort."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from math import sqrt
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark
from benchmark import digest, database
from invocation import require
import review_tasks as review

STATE = benchmark.STATE / "cohorts"
LIMIT = 131072


def prompts():
    meta, _ = benchmark.snapshot()
    return {case:{p:" ".join(["$"+label for label in labels] + [task])
                  for p, labels in meta["protocol"]["profiles"].items()}
            for case, task in review.tasks().items()}


def registry():
    meta, _ = benchmark.snapshot()
    versions = meta["registry"]
    profiles = {}
    for p, labels in meta["protocol"]["profiles"].items():
        names = ["skills/" + label.split()[0] + "/" for label in labels]
        profiles[p] = {name:versions[name] for name in names}
    requests = {c:{p:digest(text) for p, text in row.items()} for c, row in prompts().items()}
    task = digest(["review-v1", benchmark.INPUTS, requests,
                   sha256(Path(review.__file__).read_bytes()).hexdigest()])
    return {"versions":versions, "profiles":profiles, "requests":requests, "task":task}


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "duplicate field")
    return dict(pairs)


def checked(key, raw):
    require(isinstance(raw, bytes) and len(raw) <= LIMIT and sha256(raw).hexdigest() == key,
            "unmatched review digest")
    data = json.loads(raw.decode(), object_pairs_hook=unique)
    benchmark.encode(data)  # Reject non-finite JSON numbers.
    require(set(data) == {"context","rows"}, "invalid cohort")
    ctx, rows = data["context"], data["rows"]
    reg = registry()
    agent = ctx["agent"]
    require(set(ctx) == {"task","model","agent","host","settings"} and ctx["task"] == reg["task"]
            and re.fullmatch(r"[\w.:/@+-]{1,120}", ctx["model"])
            and all(re.fullmatch("[0-9a-f]{64}",ctx[k]) for k in ("host","settings"))
            and (agent == "host" or (agent.startswith("agents/") and agent in reg["versions"])),
            "unknown task or context")
    require(isinstance(rows, list) and len(rows) == len(review.CASES)*4, "incomplete cohort")
    turns, pairs = set(), set()
    for row in rows:
        case, p, turn = row["case"], row["profile"], row["turn"]
        tokens, witness = row["tokens"], row["witness"]
        require(set(row) == {"case","profile","turn","answer","tokens","witness"}
                and case in review.CASES and p in reg["profiles"] and (case,p) not in pairs
                and re.fullmatch("[0-9a-f]{64}",turn) and turn not in turns
                and (tokens is None or type(tokens) is int and tokens >= 0), "invalid row")
        turns.add(turn)
        pairs.add((case,p))
        loaded = dict(reg["profiles"][p])
        if agent != "host":
            loaded[agent] = reg["versions"][agent]
        require(witness is None or witness == {"turn":turn, "request":reg["requests"][case][p],
                                               "loaded":loaded}, "mismatched host witness")
        row["checks"] = review.grade(case, row.pop("answer"))
    return ctx, rows, reg


def record(state, key, raw):
    checked(key, raw)
    with closing(database(state)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS cohorts (id TEXT PRIMARY KEY, body BLOB NOT NULL)")
        db.execute("INSERT OR IGNORE INTO cohorts VALUES (?,?)", (key,raw))
        require(db.execute("SELECT body FROM cohorts WHERE id=?", (key,)).fetchone() == (raw,),
                "conflicting record")


def read(state, key):
    with closing(database(state, read_only=True)) as db:
        entry = db.execute("SELECT body FROM cohorts WHERE id=? AND length(body)<=?", (key,LIMIT)).fetchone()
    require(entry is not None, "no reviewed batch")
    return checked(key, entry[0])


def support(rows):
    known = [row for row in rows if row["witness"] is not None]
    n = len(known)
    passed = sum(all(row["checks"].values()) for row in known)
    interval = None
    if n:
        # Wilson score interval. Related examples are not independent trials.
        z, rate = 1.96, passed/n
        center = passed + z*z/2
        radius = z * sqrt(n*rate*(1-rate) + z*z/4)
        interval = [round((center + sign*radius)/(n+z*z), 4) for sign in (-1,1)]
    tokens = [row["tokens"] for row in known]
    return {"passed":passed, "n":n, "unknown":len(rows)-n, "interval":interval,
            "tokens":sum(tokens) if tokens and None not in tokens else None}


def measure(state, key):
    ctx, rows, reg = read(state, key)
    return {"source":"EXTERNAL_REVIEW", "context":ctx, "scope":digest(ctx),
            "agent_version":reg["versions"].get(ctx["agent"],ctx["host"]),
            "capabilities":reg["profiles"],
            "profiles":{p:support([r for r in rows if r["profile"] == p]) for p in "ABCD"},
            "outcomes":{r["case"]+"/"+r["profile"]:r["checks"] if r["witness"] else "UNKNOWN"
                        for r in rows}}


def change(state, earlier, later):
    """The reviewer supplies chronological order. Never pool overlapping turns."""
    ctx, old, _ = read(state, earlier)
    other, new, _ = read(state, later)
    require(ctx == other and {r["turn"] for r in old}.isdisjoint(r["turn"] for r in new),
            "different context or reused turns")
    previous = {(r["case"],r["profile"]):r for r in old}
    profiles = {}
    for p in "ABCD":
        gains = losses = paired = 0
        deltas = []
        for row in new:
            if row["profile"] != p:
                continue
            before = previous[row["case"],p]
            if row["witness"] is None or before["witness"] is None:
                continue
            paired += 1
            first, last = all(before["checks"].values()), all(row["checks"].values())
            gains += last and not first
            losses += first and not last
            if None not in (before["tokens"],row["tokens"]):
                deltas.append(row["tokens"] - before["tokens"])
        profiles[p] = {"paired":paired, "unknown":len(review.CASES)-paired, "gains":gains,
                       "losses":losses, "tokens":sum(deltas) if paired and len(deltas)==paired else None}
    return {"context":ctx, "profiles":profiles, "order":"REVIEWER_SUPPLIED"}


def pilot_support(key, checksum):
    import pilot
    receipt = pilot.verify(benchmark.STATE, key)
    require(digest([key,receipt]) == checksum, "pilot reference mismatch")
    # Match the stricter comparison contract without changing the frozen pilot reader.
    require(set(receipt) == {"created", "status", "task", "order", "cases", "inputs", "host", "runner", "attempted"},
            "unexpected pilot fields")
    cases = receipt["cases"]
    for case in cases.values():
        require(set(case) == {"answer", "checks", "effort", "elapsed_ms", "invocation", "model",
                              "observed", "request", "tokens", "tool_calls", "turn"}
                and all(v is None or type(v) is bool for v in case["checks"].values()),
                "unexpected case fields")
    return {"source":"T03", "host":receipt["host"], "model":cases["A"]["model"],
            "effort":cases["A"]["effort"], "agent":"UNKNOWN", "capabilities":registry()["profiles"],
            "profiles":{p:support([dict(case, witness=case["invocation"])]) for p,case in cases.items()},
            "invocation":{p:c["invocation"] for p,c in cases.items()},
            "decision":"ABSTAIN", "reason":"one planning decision per profile"}


def route(state, key, scope, *, manual=None, max_tokens=None):
    """Recommend a bundle only within one complete, matched review exercise."""
    if manual is not None:
        require(manual in tuple("ABCD"), "unknown manual profile")
        return {"decision":"MANUAL", "profile":manual, "invocation":"NOT_RUN"}
    require(max_tokens is None or type(max_tokens) is int and max_tokens >= 0, "invalid token limit")

    def abstain(reason):
        return {"decision":"ABSTAIN", "reason":reason, "invocation":"NOT_RUN"}

    ctx, rows, reg = read(state, key)
    if scope != digest(ctx):
        return abstain("different context")
    if any(r["witness"] is None for r in rows):
        return abstain("unknown activation")
    matrix = {(r["case"],r["profile"]):r["checks"] for r in rows}
    stats = {p:support([r for r in rows if r["profile"] == p]) for p in "ABCD"}
    best = max(s["passed"] for s in stats.values())
    leaders = [p for p in stats if stats[p]["passed"] == best]
    gain = best - stats["A"]["passed"]
    if gain < 2 or len(leaders) != 1:
        return abstain("no unique two-case gain")
    winner, = leaders
    for case in review.CASES:
        if any(value and not matrix[case,winner][k] for k,value in matrix[case,"A"].items()):
            return abstain("baseline check regression")
    tokens = stats[winner]["tokens"]
    if max_tokens is not None and (tokens is None or tokens > max_tokens):
        return abstain("unverified token allowance")
    return {"decision":"RECOMMEND", "profile":winner, "gain":gain, "tokens":tokens,
            "scope":scope, "versions":reg["profiles"][winner], "invocation":"NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("registry","prompts","exercise"):
        actions.add_parser(name)
    for name in ("record","measure"):
        actions.add_parser(name).add_argument("checksum")
    pilot = actions.add_parser("pilot")
    pilot.add_argument("id")
    pilot.add_argument("checksum")
    comparison = actions.add_parser("change")
    comparison.add_argument("earlier")
    comparison.add_argument("later")
    routing = actions.add_parser("route")
    routing.add_argument("checksum")
    routing.add_argument("scope")
    routing.add_argument("--manual", choices=list("ABCD"))
    routing.add_argument("--max-tokens", type=int)
    args = parser.parse_args()
    try:
        if args.action == "record":
            record(STATE, args.checksum, sys.stdin.buffer.read(LIMIT+1))
            result = {"recorded":args.checksum}
        elif args.action == "measure":
            result = measure(STATE, args.checksum)
        elif args.action == "pilot":
            result = pilot_support(args.id, args.checksum)
        elif args.action == "change":
            result = change(STATE, args.earlier, args.later)
        elif args.action == "route":
            result = route(STATE, args.checksum, args.scope, manual=args.manual, max_tokens=args.max_tokens)
        else:
            result = {"registry":registry, "prompts":prompts, "exercise":review.exercise}[args.action]()
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError, RecursionError,
            sqlite3.Error, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        sys.exit("No verified result. " + type(exc).__name__)


if __name__ == "__main__":
    main()
