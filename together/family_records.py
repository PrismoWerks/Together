"""Parent-owned Together expenses, information, journal, and exchange handoffs.

The Home database is the local pilot store. Every shared item is an explicit
choice by its author; a private item never appears in the other parent's feed.
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

PARENTS = ("parent_one", "parent_two")
KINDS = ("expense", "info", "journal", "handoff")
INFO_CATEGORIES = ("medical", "insurance", "school", "emergency", "contacts", "other")
JOURNAL_CATEGORIES = ("moment", "exchange")
FIELDS = ("id", "kind", "author", "visibility", "title", "body", "category", "day",
          "at_time", "place", "bring", "amount_cents", "share_percent", "link", "status",
          "created_at", "updated_at")


def ensure(db: sqlite3.Connection) -> None:
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS together_family_records (
            id INTEGER PRIMARY KEY,
            kind TEXT NOT NULL CHECK(kind IN ('expense','info','journal','handoff')),
            author TEXT NOT NULL CHECK(author IN ('parent_one','parent_two')),
            visibility TEXT NOT NULL CHECK(visibility IN ('private','shared')),
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '',
            day TEXT NOT NULL DEFAULT '',
            at_time TEXT NOT NULL DEFAULT '',
            place TEXT NOT NULL DEFAULT '',
            bring TEXT NOT NULL DEFAULT '',
            amount_cents INTEGER NOT NULL DEFAULT 0,
            share_percent INTEGER NOT NULL DEFAULT 0,
            link TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS together_family_events (
            id INTEGER PRIMARY KEY,
            record_id INTEGER NOT NULL REFERENCES together_family_records(id),
            actor TEXT NOT NULL CHECK(actor IN ('parent_one','parent_two')),
            action TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            snapshot TEXT NOT NULL,
            created_at INTEGER NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS together_family_scope ON together_family_records(visibility,author,id)")
        db.execute("CREATE INDEX IF NOT EXISTS together_family_history ON together_family_events(record_id,id)")


def _text(value: object, limit: int, label: str, required: bool = False) -> str:
    if not isinstance(value, str) or "\x00" in value or len(value.strip()) > limit:
        raise ValueError(f"{label} is invalid or too long.")
    value = value.strip()
    if required and not value:
        raise ValueError(f"Add {label.lower()}.")
    return value


def _day(value: object) -> str:
    value = _text(value, 10, "Date")
    if value:
        try:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError as exc:
            raise ValueError("Date must be YYYY-MM-DD.") from exc
    return value


def _time(value: object) -> str:
    value = _text(value, 5, "Time")
    if value and (len(value) != 5 or value[2] != ":" or not value[:2].isdigit()
                  or not value[3:].isdigit() or int(value[:2]) > 23 or int(value[3:]) > 59):
        raise ValueError("Time must be HH:MM.")
    return value


def _money(value: object) -> int:
    if not isinstance(value, str):
        raise ValueError("Enter an amount in dollars and cents.")
    try:
        amount = Decimal(value.strip())
    except InvalidOperation as exc:
        raise ValueError("Enter an amount in dollars and cents.") from exc
    if not amount.is_finite() or amount <= 0 or amount > Decimal("100000.00") or amount.as_tuple().exponent < -2:
        raise ValueError("Enter a positive amount with at most two decimal places.")
    return int(amount * 100)


def _google_link(value: object) -> str:
    value = _text(value, 500, "Google document link")
    if not value:
        return ""
    parts = urlsplit(value)
    if (parts.scheme != "https" or parts.hostname not in ("drive.google.com", "docs.google.com")
            or parts.username or parts.password or parts.port or not parts.path.startswith("/")):
        raise ValueError("Use a Google Drive or Docs HTTPS link.")
    return value


def _row(db: sqlite3.Connection, record_id: int) -> dict | None:
    row = db.execute(f"SELECT {','.join(FIELDS)} FROM together_family_records WHERE id=?",
                     (record_id,)).fetchone()
    return dict(zip(FIELDS, row)) if row else None


def _event(db: sqlite3.Connection, row: dict, actor: str, action: str, note: str = "") -> None:
    db.execute("""INSERT INTO together_family_events(record_id,actor,action,note,snapshot,created_at)
        VALUES(?,?,?,?,?,?)""", (row["id"], actor, action, note,
                                  json.dumps(row, separators=(",", ":")), int(time.time())))


def create(db: sqlite3.Connection, actor: str, payload: dict) -> int:
    if actor not in PARENTS or not isinstance(payload, dict):
        raise ValueError("Parent sign-in required.")
    kind = payload.get("kind")
    visibility = payload.get("visibility", "private")
    if kind not in KINDS or visibility not in ("private", "shared"):
        raise ValueError("Choose a valid type and audience.")
    if kind == "handoff" and visibility != "shared":
        raise ValueError("An exchange handoff must be shared with the other parent.")
    title = _text(payload.get("title", ""), 120, "Title", True)
    body = _text(payload.get("body", ""), 2000, "Details")
    day = _day(payload.get("day", ""))
    at_time = _time(payload.get("at_time", ""))
    place = _text(payload.get("place", ""), 160, "Exchange place")
    bring = _text(payload.get("bring", ""), 500, "Items and health notes")
    category = _text(payload.get("category", ""), 30, "Category")
    link = _google_link(payload.get("link", ""))
    amount_cents = share_percent = 0
    if kind == "expense":
        amount_cents = _money(payload.get("amount", ""))
        share_percent = payload.get("share_percent", 50)
        if type(share_percent) is not int or not 0 <= share_percent <= 100:
            raise ValueError("Choose a share from 0 to 100 percent.")
        if not day:
            raise ValueError("Choose the expense date.")
    elif kind == "info":
        if category not in INFO_CATEGORIES:
            raise ValueError("Choose an information category.")
        if not body and not link:
            raise ValueError("Add details or a Google document link.")
    elif kind == "journal":
        if category not in JOURNAL_CATEGORIES or not body:
            raise ValueError("Choose a journal type and add a note.")
    else:
        if not day or not place or not body:
            raise ValueError("Add the exchange date, place, and plan.")
    if kind not in ("expense", "info") and link:
        raise ValueError("Document links belong with information or expenses.")
    if kind != "handoff" and (at_time or place or bring):
        raise ValueError("Exchange details belong on a handoff.")
    status = ("requested" if visibility == "shared" else "private") if kind == "expense" else (
        "proposed" if kind == "handoff" else "current")
    now = int(time.time())
    ensure(db)
    with db:
        cursor = db.execute("""INSERT INTO together_family_records
            (kind,author,visibility,title,body,category,day,at_time,place,bring,amount_cents,
             share_percent,link,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (kind, actor, visibility, title, body, category, day, at_time, place, bring,
             amount_cents, share_percent, link, status, now, now))
        record_id = cursor.lastrowid
        _event(db, _row(db, record_id), actor, "created")
    return record_id


def act(db: sqlite3.Connection, actor: str, record_id: object, action: object,
        note: object = "") -> None:
    if actor not in PARENTS or type(record_id) is not int or not isinstance(action, str):
        raise ValueError("Invalid record action.")
    note = _text(note, 500, "Response")
    ensure(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _row(db, record_id)
        if not row or (row["visibility"] == "private" and row["author"] != actor):
            raise ValueError("Record not found.")
        if action == "comment":
            if not note:
                raise ValueError("Write a response first.")
            _event(db, row, actor, action, note)
            return
        owner = actor == row["author"]
        status = row["status"]
        if row["kind"] == "expense":
            if (action == "acknowledge" and not owner and status in ("requested", "disputed")):
                status = "acknowledged"
            elif action == "dispute" and not owner and status in ("requested", "acknowledged"):
                status = "disputed"
            elif action == "report_paid" and not owner and status in ("requested", "acknowledged", "disputed"):
                status = "payment_reported"
            elif action == "confirm_paid" and owner and status == "payment_reported":
                status = "settled"
            else:
                raise ValueError("This expense action is unavailable.")
        elif row["kind"] == "handoff":
            if owner or status != "proposed" or action not in ("acknowledge", "dispute"):
                raise ValueError("Only the other parent can answer a pending handoff.")
            status = "acknowledged" if action == "acknowledge" else "needs_review"
        else:
            raise ValueError("This record has no response action.")
        if action == "dispute" and not note:
            raise ValueError("Add a short reason so the other parent knows what needs review.")
        db.execute("UPDATE together_family_records SET status=?,updated_at=? WHERE id=?",
                   (status, int(time.time()), record_id))
        _event(db, _row(db, record_id), actor, action, note)


def revise_info(db: sqlite3.Connection, actor: str, record_id: object, payload: dict) -> None:
    if actor not in PARENTS or type(record_id) is not int or not isinstance(payload, dict):
        raise ValueError("Invalid information update.")
    ensure(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _row(db, record_id)
        if not row or row["kind"] != "info" or row["author"] != actor:
            raise ValueError("Only the author can update this information.")
        title = _text(payload.get("title", ""), 120, "Title", True)
        body = _text(payload.get("body", ""), 2000, "Details")
        category = payload.get("category")
        link = _google_link(payload.get("link", ""))
        if category not in INFO_CATEGORIES or not (body or link):
            raise ValueError("Choose a category and add details or a document link.")
        db.execute("""UPDATE together_family_records SET title=?,body=?,category=?,link=?,updated_at=?
            WHERE id=?""", (title, body, category, link, int(time.time()), record_id))
        _event(db, _row(db, record_id), actor, "revised")


def revise_handoff(db: sqlite3.Connection, actor: str, record_id: object, payload: dict) -> None:
    if actor not in PARENTS or type(record_id) is not int or not isinstance(payload, dict):
        raise ValueError("Invalid handoff update.")
    ensure(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _row(db, record_id)
        if not row or row["kind"] != "handoff" or row["author"] != actor:
            raise ValueError("Only the author can update this handoff.")
        title = _text(payload.get("title", ""), 120, "Title", True)
        body = _text(payload.get("body", ""), 2000, "Plan", True)
        day = _day(payload.get("day", ""))
        at_time = _time(payload.get("at_time", ""))
        place = _text(payload.get("place", ""), 160, "Exchange place", True)
        bring = _text(payload.get("bring", ""), 500, "Items and health notes")
        if not day:
            raise ValueError("Choose the exchange date.")
        db.execute("""UPDATE together_family_records SET title=?,body=?,day=?,at_time=?,place=?,bring=?,
            status='proposed',updated_at=? WHERE id=?""",
            (title, body, day, at_time, place, bring, int(time.time()), record_id))
        _event(db, _row(db, record_id), actor, "revised")


def feed(db: sqlite3.Connection, viewer: str) -> list[dict]:
    if viewer not in PARENTS:
        raise ValueError("Parent sign-in required.")
    ensure(db)
    rows = db.execute(f"""SELECT {','.join(FIELDS)} FROM together_family_records
        WHERE visibility='shared' OR author=? ORDER BY id DESC""", (viewer,)).fetchall()
    result = []
    for values in rows:
        row = dict(zip(FIELDS, values))
        row["events"] = [dict(zip(("actor", "action", "note", "snapshot", "created_at"),
                                  (actor, action, note, json.loads(snapshot), at)))
                         for actor, action, note, snapshot, at in db.execute("""SELECT actor,action,note,snapshot,created_at
                             FROM together_family_events WHERE record_id=? ORDER BY id""", (row["id"],))]
        result.append(row)
    return result
