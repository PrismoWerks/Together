"""Shared, parent-approved repeating overnight schedule.

The regular rotation is a baseline. One-off changes remain separate requests;
agreement to a request never silently rewrites this pattern.
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import date, timedelta


PARENTS = ("parent_one", "parent_two")
FIELDS = ("id", "author", "effective_day", "weeks", "overnights", "status",
          "decided_by", "created_at", "updated_at")


def ensure(db: sqlite3.Connection) -> None:
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS together_rotations (
            id INTEGER PRIMARY KEY,
            author TEXT NOT NULL CHECK(author IN ('parent_one','parent_two')),
            effective_day TEXT NOT NULL,
            weeks INTEGER NOT NULL CHECK(weeks IN (1,2)),
            overnights TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('proposed','agreed','declined','superseded')),
            decided_by TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS together_rotation_events (
            id INTEGER PRIMARY KEY,
            rotation_id INTEGER NOT NULL REFERENCES together_rotations(id),
            actor TEXT NOT NULL CHECK(actor IN ('parent_one','parent_two')),
            action TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS together_rotations_effective ON together_rotations(effective_day,status)")


def _day(value: object) -> date:
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("Choose the Monday when this rotation starts.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Choose a valid start date.") from exc
    if parsed.isoformat() != value or parsed.weekday() != 0:
        raise ValueError("Start the rotation on a Monday.")
    return parsed


def _row(db: sqlite3.Connection, rotation_id: int) -> dict | None:
    values = db.execute(f"SELECT {','.join(FIELDS)} FROM together_rotations WHERE id=?",
                        (rotation_id,)).fetchone()
    if not values:
        return None
    row = dict(zip(FIELDS, values))
    row["overnights"] = json.loads(row["overnights"])
    return row


def _event(db: sqlite3.Connection, rotation_id: int, actor: str,
           action: str, note: str = "") -> None:
    db.execute("""INSERT INTO together_rotation_events(rotation_id,actor,action,note,created_at)
        VALUES(?,?,?,?,?)""", (rotation_id, actor, action, note, int(time.time())))


def propose(db: sqlite3.Connection, actor: str, payload: dict) -> int:
    if actor not in PARENTS or not isinstance(payload, dict):
        raise ValueError("Parent sign-in required.")
    effective = _day(payload.get("effective_day"))
    weeks = payload.get("weeks")
    if type(weeks) is not int or weeks not in (1, 2):
        raise ValueError("Choose a one- or two-week rotation.")
    overnights = payload.get("overnights")
    if (not isinstance(overnights, list) or len(overnights) != weeks * 7
            or any(owner not in PARENTS for owner in overnights)):
        raise ValueError("Choose an overnight parent for every day of the rotation.")
    ensure(db)
    now = int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM together_rotations WHERE status='proposed'").fetchone():
            raise ValueError("Answer the pending rotation before proposing another.")
        latest = db.execute("""SELECT MAX(effective_day) FROM together_rotations
            WHERE status IN ('agreed','superseded')""").fetchone()[0]
        if latest and effective.isoformat() <= latest:
            raise ValueError("A new rotation must start after the latest agreed rotation.")
        cursor = db.execute("""INSERT INTO together_rotations
            (author,effective_day,weeks,overnights,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?)""", (actor, effective.isoformat(), weeks,
                                        json.dumps(overnights, separators=(",", ":")),
                                        "proposed", now, now))
        _event(db, cursor.lastrowid, actor, "proposed")
    return cursor.lastrowid


def respond(db: sqlite3.Connection, actor: str, rotation_id: object,
            action: object, note: object = "") -> None:
    if (actor not in PARENTS or type(rotation_id) is not int
            or action not in ("agree", "decline") or not isinstance(note, str)
            or len(note.strip()) > 500 or "\x00" in note):
        raise ValueError("Invalid rotation response.")
    note = note.strip()
    if action == "decline" and not note:
        raise ValueError("Explain what needs to change.")
    ensure(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _row(db, rotation_id)
        if not row or row["status"] != "proposed" or row["author"] == actor:
            raise ValueError("Only the other parent can answer a pending rotation.")
        if action == "agree":
            db.execute("UPDATE together_rotations SET status='superseded',updated_at=? WHERE status='agreed'",
                       (int(time.time()),))
        db.execute("""UPDATE together_rotations SET status=?,decided_by=?,updated_at=? WHERE id=?""",
                   ("agreed" if action == "agree" else "declined", actor,
                    int(time.time()), rotation_id))
        _event(db, rotation_id, actor, action, note)


def feed(db: sqlite3.Connection, viewer: str) -> list[dict]:
    if viewer not in PARENTS:
        raise ValueError("Parent sign-in required.")
    ensure(db)
    ids = [row[0] for row in db.execute("SELECT id FROM together_rotations ORDER BY id DESC")]
    result = []
    for rotation_id in ids:
        row = _row(db, rotation_id)
        row["events"] = [dict(actor=actor, action=action, note=note, created_at=at)
                         for actor, action, note, at in db.execute("""SELECT actor,action,note,created_at
                             FROM together_rotation_events WHERE rotation_id=? ORDER BY id""",
                             (rotation_id,))]
        result.append(row)
    return result


def approved_patterns(db: sqlite3.Connection, through: str) -> list[tuple]:
    """Read the rotation history once for a batch of schedule requests."""
    ensure(db)
    return [(_day(day), weeks, json.loads(owners), rotation_id)
            for rotation_id, day, weeks, owners in db.execute("""SELECT id,effective_day,weeks,overnights
                FROM together_rotations WHERE status IN ('agreed','superseded')
                AND effective_day<=? ORDER BY effective_day,id""", (through,))]


def overnights_between(db: sqlite3.Connection, start_day: str, end_day: str) -> list[dict]:
    """Project only approved patterns, choosing the latest effective one per day."""
    return project_overnights(approved_patterns(db, end_day), start_day, end_day)


def project_overnights(patterns: list[tuple], start_day: str, end_day: str) -> list[dict]:
    start = date.fromisoformat(start_day)
    end = date.fromisoformat(end_day)
    if end < start or (end - start).days > 730:
        raise ValueError("Choose a range of two years or less.")
    result = []
    index = 0
    current = None
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        while index < len(patterns) and patterns[index][0] <= day:
            current = patterns[index]
            index += 1
        if current:
            anchor, weeks, owners, rotation_id = current
            result.append({"date": day.isoformat(), "owner": owners[(day - anchor).days % (weeks * 7)],
                           "rotation_id": rotation_id})
    return result


def calendar_rows(db: sqlite3.Connection, start_day: str, end_day: str) -> list[dict]:
    return [dict(date=row["date"], title="Regular overnight · " +
                 ("Parent One" if row["owner"] == "parent_one" else "Parent Two"),
                 child="", source="Together rotation", status="agreed",
                 rotation_id=row["rotation_id"], owner=row["owner"])
            for row in overnights_between(db, start_day, end_day)]


def current_plan(db: sqlite3.Connection, start_day: str, end_day: str) -> str:
    """Short, stable description to save on a one-off change request."""
    rows = overnights_between(db, start_day, end_day)
    if len(rows) != (date.fromisoformat(end_day) - date.fromisoformat(start_day)).days + 1:
        return ""
    shown = rows[:7]
    text = ", ".join(row["date"] + " " +
                     ("Parent One" if row["owner"] == "parent_one" else "Parent Two")
                     for row in shown)
    if len(rows) > len(shown):
        text += "; see the regular rotation for the remaining days through " + end_day
    return "Regular overnights: " + text
