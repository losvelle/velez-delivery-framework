"""Transactional, project-scoped local storage. No access on module import."""
from contextlib import closing, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import sqlite3

from benchmark import STATE, REPO

APP = 0x5644464C


class LearningError(Exception):
    pass


def check(ok, reason):
    if not ok:
        raise LearningError(reason)


def fingerprint(value):
    return sha256(value.encode("utf-8")).hexdigest()


def project_root(directory):
    path = Path(directory).resolve(strict=True)
    check(path.is_dir(), "Choose a project directory.")
    return next((p for p in (path,*path.parents) if (p/".git").exists()), path)


def project_id(root):
    # A replacement checkout can have the same path. Directory mtime changes during normal work.
    identity = [os.path.normcase(str(root))]
    for path in (root,root/".git"):
        if path.exists():
            stat = path.stat()
            identity.extend((stat.st_dev,stat.st_ino,getattr(stat,"st_birthtime",None)))
    return fingerprint(repr(identity))


def private(path, directory=False):
    check(not path.is_symlink(), "Linked learning storage is unavailable.")
    if path.exists():
        info = path.stat()
        check(path.is_dir() if directory else path.is_file() and info.st_nlink == 1,
              "Unexpected learning storage. Existing files were preserved.")
        if os.name == "posix":
            check(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                  "Learning storage must be private to this user.")


def initialize(db):
    # Run each statement inside the caller's transaction, including schema changes.
    db.execute("CREATE TABLE projects (id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, personal INTEGER NOT NULL)")
    db.execute("""CREATE TABLE work (
        project TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        ref TEXT NOT NULL, task TEXT NOT NULL, created TEXT NOT NULL, skills TEXT, model TEXT,
        tokens INTEGER, elapsed_ms INTEGER, fixes INTEGER, passed INTEGER, failed INTEGER, lesson TEXT,
        outcome TEXT NOT NULL DEFAULT 'pending', shared INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(project,ref))""")
    db.execute("CREATE INDEX by_task ON work(project,task,created DESC)")
    db.execute("CREATE INDEX shared_lessons ON work(task,lesson,project) WHERE shared=1")
    db.execute(f"PRAGMA application_id={APP}")
    db.execute("PRAGMA user_version=1")


@contextmanager
def connect(file, write):
    for suffix in ("","-journal","-wal","-shm"):
        private(Path(str(file)+suffix))
    if not file.exists():
        check(write, "Learning is off.")
        try:
            os.close(os.open(file,os.O_CREAT | os.O_EXCL | os.O_WRONLY,0o600))
        except FileExistsError:
            private(file)
    mode = "rw" if write else "ro"
    with closing(sqlite3.connect(file.as_uri()+"?mode="+mode, uri=True, timeout=3)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        app = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if write and app == version == 0 and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
            initialize(db)
        else:
            check(app == APP and version == 1,
                  "Unsupported learning data. Use the matching VDF version. Nothing was reset.")
        yield db


@contextmanager
def registration_lock(state, changing):
    # SQLite locks one file. Choosing between two destinations must also be atomic.
    if os.name != "posix":
        yield
        return
    import fcntl
    handle = os.open(state,os.O_RDONLY)
    try:
        mode = fcntl.LOCK_EX if changing else fcntl.LOCK_SH
        fcntl.flock(handle,mode | fcntl.LOCK_NB)
        yield
    finally:
        os.close(handle)


def registered(file, key):
    private(file)
    if not file.exists() or file.stat().st_size == 0:
        return False
    with connect(file,False) as db:
        return db.execute("SELECT 1 FROM projects WHERE id=?", (key,)).fetchone() is not None


@contextmanager
def session(directory, action, isolated=False):
    project = project_root(directory)
    key = project_id(project)
    state = STATE.resolve()
    check(not any(p in (project,REPO) or (p/".git").exists() for p in (state,*state.parents)),
          "Learning storage must live outside project directories.")
    private(STATE, directory=True)
    if action == "enable":
        state.mkdir(mode=0o700,parents=True,exist_ok=True)
        private(state, directory=True)
    if not state.exists():
        yield None,key,isolated
        return
    with registration_lock(state,action in ("enable","forget")):
        common = state/"learning.sqlite3"
        separate = state/("isolated-"+key+".sqlite3")
        isolated = isolated or registered(separate,key)
        if isolated:
            check(os.name == "posix", "This system cannot use separate learning stores.")
            if action == "enable":
                check(not registered(common,key),
                      "This project already has a history. Isolation must be chosen on first use.")
        file = separate if isolated else common
        if action != "enable" and not file.exists():
            yield None,key,isolated
            return
        with connect(file, action not in ("status","recall","show")) as db:
            yield db,key,isolated
            check(project_id(project) == key, "Project changed during learning. Retry from the project root.")
