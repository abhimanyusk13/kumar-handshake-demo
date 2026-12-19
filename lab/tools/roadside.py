"""Two local RSU processes use independent connections to one trusted SQLite WAL ledger."""
import hashlib
import json
import multiprocessing
from pathlib import Path
import sqlite3
import time

SCHEMA = """
CREATE TABLE events (
    seq INTEGER PRIMARY KEY, request TEXT UNIQUE NOT NULL, payload TEXT NOT NULL,
    previous TEXT NOT NULL, digest TEXT NOT NULL
);
CREATE TABLE vehicles (
    did TEXT PRIMARY KEY, revoked INTEGER NOT NULL DEFAULT 0, station TEXT,
    session TEXT, expires INTEGER NOT NULL DEFAULT 0
);
"""


def initialize(path):
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)


def digest(previous, payload):
    return hashlib.sha256(bytes.fromhex(previous) + payload.encode()).hexdigest()


def verify(path):
    with sqlite3.connect(path) as db:
        previous = "0" * 64
        count = 0
        for seq, parent, payload, value in db.execute(
                "SELECT seq,previous,payload,digest FROM events ORDER BY seq"):
            count += 1
            if seq != count or parent != previous or value != digest(previous, payload):
                raise ValueError("ledger chain verification failed")
            previous = value
        return count


def status(db, did):
    row = db.execute("SELECT revoked,station,session,expires FROM vehicles WHERE did=?", (did,)).fetchone()
    if row is None:
        return {"state": "unknown"}
    return dict(state="revoked" if row[0] else "active", station=row[1], session=row[2], expires=row[3])


def write(db, station, op, did, at, parent=None, session=None, ttl=0):
    request = json.dumps([op, station, did, at, parent], separators=(",", ":"))
    payload = json.dumps([op, station, did, at, parent, session, ttl], separators=(",", ":"))
    db.execute("BEGIN IMMEDIATE")
    try:
        existing = db.execute("SELECT payload FROM events WHERE request=?", (request,)).fetchone()
        if existing:
            if existing[0] != payload:
                raise ValueError("conflicting retry")
            db.commit()
            return
        current = status(db, did)
        if op == "enroll" and station == "R0":
            db.execute("INSERT INTO vehicles(did) VALUES (?)", (did,))
        elif op == "revoke" and station == "R0" and current["state"] == "active":
            db.execute("UPDATE vehicles SET revoked=1 WHERE did=?", (did,))
        elif op in ("full", "resume") and current["state"] == "active":
            if current["session"] != parent or (parent and current["station"] == station):
                raise ValueError("previous session or station changed")
            if op == "resume" and (not parent or at >= current["expires"]):
                raise ValueError("no current context to resume")
            if not session or ttl <= 0:
                raise ValueError("missing new session or expiry")
            db.execute("UPDATE vehicles SET station=?,session=?,expires=? WHERE did=?",
                       (station, session, at + ttl, did))
        else:
            raise ValueError("operation denied")
        latest = db.execute("SELECT digest FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        prev = latest[0] if latest else "0" * 64
        db.execute("INSERT INTO events(request,payload,previous,digest) VALUES(?,?,?,?)",
                   (request, payload, prev, digest(prev, payload)))
        db.commit()
    except Exception:
        db.rollback()
        raise


def serve(path, station, pipe):
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        while True:
            method, args = pipe.recv()
            if method == "stop":
                return
            try:
                if method == "lookup":
                    answer = status(db, *args)
                elif method == "write":
                    write(db, station, *args)
                    answer = time.monotonic_ns()  # after durable commit
                else:
                    raise ValueError("unknown ledger request")
                pipe.send((True, answer))
            except (ValueError, sqlite3.Error) as exc:
                pipe.send((False, str(exc)))
    except EOFError:
        pass
    finally:
        db.close()
        pipe.close()


class Roadside:
    def __init__(self, path, station):
        ctx = multiprocessing.get_context("spawn")
        self.pipe, other = ctx.Pipe()
        self.process = ctx.Process(target=serve, args=(str(Path(path).resolve()), station, other))
        self.process.start()
        other.close()

    def call(self, method, *args):
        self.pipe.send((method, args))
        if not self.pipe.poll(30):
            raise TimeoutError("roadside service timed out")
        ok, value = self.pipe.recv()
        if not ok:
            raise ValueError(value)
        return value

    def close(self):
        try:
            if self.process.is_alive():
                self.pipe.send(("stop", ()))
        finally:
            self.pipe.close()
            self.process.join(5)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join()
