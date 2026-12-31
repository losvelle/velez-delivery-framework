"""Personal engineering memory. Foreground only, off by default."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark
from personal_store import check, fingerprint, LearningError, session

TASKS = ("fix","feature","refactor","review","test","docs","planning","performance")
LESSONS = {
    "boundary": "Test empty values, zero and both sides of each boundary.",
    "rounding": "Check rounding, units and precision with an independent example.",
    "ordering": "Test duplicates and out-of-order inputs.",
    "scope": "Check the approved scope and inspect the final diff for unrelated edits.",
    "regression": "Reproduce the original defect and retain the failing example as a regression test.",
    "schema": "Test missing, extra and incorrectly typed fields.",
    "retry": "Check that retries cannot apply the same change twice.",
    "timezone": "Test date boundaries and time zone conversions.",
    "compatibility": "Verify existing callers and older saved data still work.",
    "privacy": "Check that logs and outputs exclude private values.",
}


def record(db, key, ref, args):
    counts = (args.tokens,args.elapsed_ms,args.fixes,args.passed,args.failed)
    check(all(v is None or 0 <= v < 2**63 for v in counts), "Use nonnegative counts.")
    check((args.passed is None) == (args.failed is None), "Give both test counts or omit both.")
    check(args.model is None or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,119}",args.model),
          "Use a short public model label without paths or spaces.")
    tags = {}
    if args.skill:
        registry = benchmark.snapshot()[0]["registry"]
        for name in args.skill:
            prefix = f"skills/{name}/"
            check(prefix in registry and name not in tags, "Use each packaged skill name once.")
            tags[name] = registry[prefix]
    values = (args.task,benchmark.encode(tags),args.model,*counts,args.lesson)
    previous = db.execute("""SELECT task,skills,model,tokens,elapsed_ms,fixes,passed,failed,lesson
                             FROM work WHERE project=? AND ref=?""", (key,ref)).fetchone()
    if previous:
        check(previous == values, "This work ID already has a different record. Use show to inspect it.")
        return "Already recorded. No change."
    db.execute("""INSERT INTO work
        (project,ref,created,task,skills,model,tokens,elapsed_ms,fixes,passed,failed,lesson)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (key,ref,datetime.now(timezone.utc).isoformat(),*values))
    return "Recorded locally. Outcome pending review. Skill invocation UNKNOWN."


def show(row):
    def value(name):
        return row[name] if row[name] is not None else "UNKNOWN"

    return (f"{row['task']} · {row['outcome']} · {row['created']}\n"
            f"Reported skills {', '.join(json.loads(row['skills'])) or 'UNKNOWN'} · Invocation UNKNOWN\n"
            f"Model {value('model')} · Tokens {value('tokens')} · Milliseconds {value('elapsed_ms')}\n"
            f"Passed {value('passed')} · Failed {value('failed')} · Corrections {value('fixes')}\n"
            f"Lesson {row['lesson'] or 'none'} · Sharing {'on' if row['shared'] else 'off'}")


def recall(db, key, task, personal):
    # Keep task text, labels, identities and arbitrary user strings out of the assistant's context.
    rows = db.execute("""SELECT outcome,lesson FROM work WHERE project=? AND task=?
                         AND outcome!='pending' ORDER BY created DESC,rowid DESC LIMIT 100""", (key,task))
    outcomes, lessons = Counter(), Counter()
    for outcome, tag in rows:
        outcomes[outcome] += 1
        if tag in LESSONS:
            lessons[tag] += 1
    lines = [f"Project {task} · No reviewed outcomes yet."]
    if outcomes:
        lines = [f"Project {task} · {outcomes['accepted']} accepted, {outcomes['rework']} rework, "
                 f"{outcomes['regression']} regression(s). Reported outcomes only."]
    for tag, _ in lessons.most_common(2):
        lines.append(f"- Project ({tag}) {LESSONS[tag]}")
    if personal:
        shared = db.execute("""SELECT lesson FROM work WHERE task=? AND shared=1 AND project!=?
                               AND outcome!='pending' GROUP BY lesson ORDER BY count(*) DESC,lesson""",
                            (task,key))
        for tag, in shared:
            if tag in LESSONS and tag not in lessons:
                lines.append(f"- Personal ({tag}) {LESSONS[tag]}")
                break
    return "\n".join(lines)


def execute(args):
    action = args.action
    if action in ("review","forget"):
        check(sys.stdin.isatty(), "This decision needs the user's terminal.")
    with session(args.project, action, getattr(args,"isolated",False)) as (db,key,isolated):
        config = db.execute("SELECT enabled,personal FROM projects WHERE id=?", (key,)).fetchone() if db else None
        if action == "enable":
            check(not (isolated and args.personal), "An isolated project cannot receive personal lessons.")
            db.execute("""INSERT INTO projects VALUES (?,1,?)
                          ON CONFLICT(id) DO UPDATE SET enabled=1, personal=excluded.personal""",
                       (key,args.personal))
            config = (1,args.personal)
        if action == "forget":
            check(args.confirm and config, "Use forget --confirm to remove this project's learning history.")
            db.execute("DELETE FROM projects WHERE id=?", (key,))
            return "Project history removed. Learning is off."
        if not config or not config[0]:
            check(action in ("status","recall","disable"), "Learning is off. Run enable for this project first.")
            return "Learning is off."
        if action == "disable":
            db.execute("UPDATE projects SET enabled=0,personal=0 WHERE id=?", (key,))
            db.execute("UPDATE work SET shared=0 WHERE project=?", (key,))
            return "Learning is off. Project history retained and sharing revoked."
        if action == "recall":
            return recall(db,key,args.task,config[1] and not isolated)
        if action in ("record","show","review"):
            check(0 < len(args.id) <= 128 and args.id.strip() == args.id, "Use a short stable work ID.")
            ref = fingerprint(key + args.id)
            if action == "record":
                return record(db,key,ref,args)
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM work WHERE project=? AND ref=?", (key,ref)).fetchone()
            check(row is not None, "Work ID not found for this project.")
            if action == "show":
                return show(row)
            check(not args.share or (not isolated and row["lesson"] in LESSONS),
                  "Sharing requires a general lesson and a non-isolated project.")
            check(args.outcome != "accepted" or not row["failed"], "Failed checks cannot be marked accepted.")
            db.execute("UPDATE work SET outcome=?,shared=? WHERE project=? AND ref=?",
                       (args.outcome,args.share,key,ref))
            return f"Outcome noted as {args.outcome}. Personal sharing {'on' if args.share else 'off'}."
        n,pending,shared = db.execute("""SELECT count(*),count(CASE WHEN outcome='pending' THEN 1 END),
                                        count(CASE WHEN shared=1 THEN 1 END) FROM work WHERE project=?""",
                                     (key,)).fetchone()
        mode = "personal lessons enabled" if config[1] else "project recall only"
        if isolated:
            mode = "isolated"
        return f"Learning is on ({mode}). {n} recorded, {pending} pending review, {shared} shared."


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--project", default=".", help="project directory, defaults to the current directory")
    commands = parser.add_subparsers(dest="action", required=True)
    enable = commands.add_parser("enable",allow_abbrev=False)
    mode = enable.add_mutually_exclusive_group()
    mode.add_argument("--isolated",action="store_true")
    mode.add_argument("--personal",action="store_true")
    commands.add_parser("status")
    commands.add_parser("disable")
    commands.add_parser("recall").add_argument("task",choices=TASKS)
    note = commands.add_parser("record",allow_abbrev=False)
    note.add_argument("task",choices=TASKS)
    note.add_argument("id",help="stable local work ID for this attempt")
    note.add_argument("--skill",action="append",help="reported packaged skill name, repeat if needed")
    note.add_argument("--lesson",choices=LESSONS)
    note.add_argument("--model")
    for flag in ("tokens","elapsed-ms","fixes","passed","failed"):
        note.add_argument("--"+flag,type=int)
    commands.add_parser("show").add_argument("id")
    decision = commands.add_parser("review",allow_abbrev=False,
                                   help="user records an independently reviewed outcome")
    decision.add_argument("id")
    decision.add_argument("outcome",choices=("accepted","rework","regression"))
    decision.add_argument("--share",action="store_true",help="allow only the fixed lesson in personal recall")
    commands.add_parser("forget",allow_abbrev=False).add_argument("--confirm",action="store_true")
    try:
        print(execute(parser.parse_args()))
    except BlockingIOError:
        sys.exit("Another learning setup is in progress. Retry shortly.")
    except LearningError as exc:
        sys.exit(str(exc))
    except (OSError,sqlite3.Error,ValueError,OverflowError,KeyboardInterrupt):
        sys.exit("Learning unavailable. Check your project and private storage, then retry. VDF still works.")


if __name__ == "__main__":
    main()
