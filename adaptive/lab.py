"""Offline label study and local candidate decisions. Never installs or publishes."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark
from benchmark import database, digest, encode
from invocation import require
import lab_rules
import search_lab

STATE = benchmark.STATE / "label-lab"


def build():
    benchmark.snapshot()
    modules = ("lab.py","lab_rules.py","search_lab.py","proposals.py","benchmark.py","invocation.py")
    return digest([benchmark.INPUTS, {p:sha256(Path(__file__).with_name(p).read_bytes()).hexdigest()
                                      for p in modules}])


def replay(state, seed):
    with tempfile.TemporaryDirectory(dir=state) as work:
        report = search_lab.explore(Path(work), seed)
        root = report["history"][0]
        candidate, = [v for v in report["history"] if v["id"] == report["candidate"]]
        # Exercise byte restoration in a disposable copy before requesting review.
        for version in (root, candidate, root):
            for name, text in lab_rules.render(version["spec"]).items():
                (Path(work)/name).write_bytes(text.encode())
            actual = {p.name:p.read_bytes().decode() for p in Path(work).iterdir()}
            require(digest(actual) == version["id"], "failed materialization")
        report["restored"] = digest(actual)
    require(not Path(work).exists(), "unclean rollback")
    return report


def run(state, resume=False):
    engine = build()
    with closing(database(state)) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS studies (
                engine TEXT PRIMARY KEY, seed TEXT NOT NULL, id TEXT UNIQUE, report TEXT, head TEXT);
            CREATE TABLE IF NOT EXISTS decisions (
                study TEXT, seq INTEGER, actor TEXT, action TEXT, target TEXT, created TEXT, stamp TEXT,
                PRIMARY KEY(study,seq));
        """)
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT seed,id FROM studies WHERE engine=?", (engine,)).fetchone()
            if row is None:
                require(not resume, "nothing to resume")
                seed = secrets.token_hex(16)
                db.execute("INSERT INTO studies (engine,seed) VALUES (?,?)", (engine,seed))
            else:
                seed, key = row
                if key is not None:
                    require(not resume, "already complete")
                    return load(db, state, key, engine)
                require(resume, "incomplete study requires explicit resume")
        # Persist the split before evaluation. A failed attempt cannot draw another one.
        with db:
            db.execute("BEGIN IMMEDIATE")
            report = replay(state, seed)
            key = digest([engine,seed,report])
            saved = db.execute("UPDATE studies SET id=?,report=?,head=? "
                               "WHERE engine=? AND seed=? AND id IS NULL",
                               (key,encode(report),key,engine,seed))
            require(saved.rowcount == 1, "study changed")
    return verify(state,key)


def transition(packet, action, actor, target):
    require(re.fullmatch("[a-z][a-z0-9_-]{0,39}",actor) and actor not in ("generator","evaluator"),
            "invalid role")
    status = packet["status"]
    root = packet["report"]["restored"]
    candidate = packet["report"]["candidate"]
    require(target == (root if action == "ROLLBACK" else candidate), "wrong version")
    if action == "VERIFIED" and status == "REVIEW_PENDING":
        packet["status"] = "AWAITING_HUMAN_ACCEPTANCE"
    elif action == "REJECT" and status in ("REVIEW_PENDING","AWAITING_HUMAN_ACCEPTANCE"):
        packet["status"] = "REJECTED"
    elif action == "APPROVE" and status == "AWAITING_HUMAN_ACCEPTANCE":
        require(actor != packet["events"][0]["actor"], "reviewer cannot approve")
        packet.update(active=candidate, status="APPROVED_IN_LAB")
    elif action == "ROLLBACK" and status == "APPROVED_IN_LAB":
        require(actor == packet["events"][-1]["actor"], "wrong authority")
        packet.update(active=root, status="ROLLED_BACK")
    else:
        raise ValueError("invalid decision")


def load(db, state, key, engine):
    row = db.execute("SELECT seed,report,head FROM studies WHERE id=? AND engine=?", (key,engine)).fetchone()
    require(row is not None, "unknown or changed study")
    seed, body, head = row
    report = replay(state, seed)
    require(encode(report) == body and digest([engine,seed,report]) == key, "evidence mismatch")
    packet = {"id":key, "build":engine, "report":report, "events":[], "active":report["restored"],
              "status":"REVIEW_PENDING", "scope":"SYNTHETIC_ONLY", "release":"NOT_REQUESTED"}
    previous = key
    for seq, actor, action, target, created, stamp in db.execute(
            "SELECT seq,actor,action,target,created,stamp FROM decisions WHERE study=? ORDER BY seq", (key,)):
        require(seq == len(packet["events"]) + 1
                and stamp == digest([previous,seq,actor,action,target,created]), "changed decision")
        transition(packet, action, actor, target)
        packet["events"].append(dict(actor=actor,action=action,target=target,created=created,stamp=stamp))
        previous = stamp
    require(previous == head, "incomplete history")
    versions = {v["id"]:v["spec"] for v in report["history"]}
    packet["active_files"] = lab_rules.render(versions[packet["active"]])
    packet["proposed_files"] = lab_rules.render(versions[report["candidate"]])
    return packet


def verify(state, key):
    with closing(database(state, read_only=True)) as db, db:
        db.execute("BEGIN")
        return load(db, state, key, build())


def decide(state, key, actor, phrase):
    action, study, target = phrase.split(" ")
    require(study == key, "wrong study")
    with closing(database(state)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        engine = build()
        packet = load(db, state, key, engine)
        transition(packet, action, actor, target)
        events = packet["events"]
        previous = events[-1]["stamp"] if events else key
        seq = len(events) + 1
        created = datetime.now(timezone.utc).isoformat()
        stamp = digest([previous,seq,actor,action,target,created])
        db.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?)", (key,seq,actor,action,target,created,stamp))
        db.execute("UPDATE studies SET head=? WHERE id=?", (stamp,key))
        return load(db,state,key,engine)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("run")
    commands.add_parser("resume")
    commands.add_parser("verify").add_argument("id")
    decision = commands.add_parser("decide")
    decision.add_argument("id")
    decision.add_argument("actor")
    args = parser.parse_args()
    try:
        if args.cmd == "decide":
            require(sys.stdin.isatty() and sys.stdout.isatty(), "interactive decisions only")
            packet = verify(STATE,args.id)
            print(json.dumps(packet,sort_keys=True,indent=2))
            phrase = input("Enter authorized action, full study ID and target version separated by spaces\n")
            result = decide(STATE,args.id,args.actor,phrase)
        elif args.cmd == "verify":
            result = verify(STATE,args.id)
        else:
            result = run(STATE,resume=args.cmd == "resume")
        print(json.dumps(result,sort_keys=True,indent=2))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, EOFError, sqlite3.Error,
            KeyboardInterrupt) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        sys.exit("No verified study or decision. " + reason[:100])


if __name__ == "__main__":
    main()
