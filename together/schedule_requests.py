"""Explicit two-parent schedule requests and parent-controlled busy blocks."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import date, timedelta

from . import parenting_schedule

PARENTS = ("parent_one", "parent_two")
TYPES = ("busy", "change", "vacation", "emergency")
CHILDREN = ("both", "child_one", "child_two")
REASONS = ("work", "school", "illness", "vacation", "emergency", "other")
FIELDS = ("id", "type", "author", "child", "reason", "start_day", "end_day", "start_time",
          "end_time", "current_plan", "proposed_plan", "exchange_place", "driver", "contact",
          "response_due", "private_note", "share_busy", "status", "acknowledged_by",
          "decided_by", "created_at", "updated_at")


def ensure(db: sqlite3.Connection) -> None:
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS together_schedule_requests (
            id INTEGER PRIMARY KEY,
            type TEXT NOT NULL CHECK(type IN ('busy','change','vacation','emergency')),
            author TEXT NOT NULL CHECK(author IN ('parent_one','parent_two')),
            child TEXT NOT NULL DEFAULT 'both',
            reason TEXT NOT NULL DEFAULT '',
            start_day TEXT NOT NULL,
            end_day TEXT NOT NULL,
            start_time TEXT NOT NULL DEFAULT '',
            end_time TEXT NOT NULL DEFAULT '',
            current_plan TEXT NOT NULL DEFAULT '',
            proposed_plan TEXT NOT NULL DEFAULT '',
            exchange_place TEXT NOT NULL DEFAULT '',
            driver TEXT NOT NULL DEFAULT '',
            contact TEXT NOT NULL DEFAULT '',
            response_due TEXT NOT NULL DEFAULT '',
            private_note TEXT NOT NULL DEFAULT '',
            share_busy INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL,
            acknowledged_by TEXT NOT NULL DEFAULT '',
            decided_by TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS together_schedule_events (
            id INTEGER PRIMARY KEY,
            request_id INTEGER NOT NULL REFERENCES together_schedule_requests(id),
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            snapshot TEXT NOT NULL,
            created_at INTEGER NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS together_schedule_dates ON together_schedule_requests(start_day,end_day,status)")


def _text(value: object, limit: int, label: str, required: bool = False) -> str:
    if not isinstance(value, str) or "\x00" in value or len(value.strip()) > limit:
        raise ValueError(f"{label} is invalid or too long.")
    value = value.strip()
    if required and not value:
        raise ValueError(f"Add {label.lower()}.")
    return value


def _date(value: object, required: bool = True) -> str:
    value = _text(value, 10, "Date", required)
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


def _row(db: sqlite3.Connection, request_id: int) -> dict | None:
    values = db.execute(f"SELECT {','.join(FIELDS)} FROM together_schedule_requests WHERE id=?",
                        (request_id,)).fetchone()
    return dict(zip(FIELDS, values)) if values else None


def _event(db: sqlite3.Connection, row: dict, actor: str, action: str, note: str = "") -> None:
    db.execute("""INSERT INTO together_schedule_events(request_id,actor,action,note,snapshot,created_at)
        VALUES(?,?,?,?,?,?)""", (row["id"], actor, action, note,
                                  json.dumps(row, separators=(",", ":")), int(time.time())))


def conflicts(db: sqlite3.Connection, actor: str, start: str, end: str,
              ignore_id: int = 0) -> list[dict]:
    """Explain overlaps without exposing the other parent's private shift notes."""
    result = []
    rows = db.execute("""SELECT type,author,start_day,end_day,start_time,end_time
        FROM together_schedule_requests WHERE id!=? AND start_day<=? AND end_day>=?
        AND status NOT IN ('declined','withdrawn') AND (type!='busy' OR author=? OR share_busy=1)
        ORDER BY start_day,id LIMIT 30""", (ignore_id, end, start, actor))
    for kind, owner, day, last, start_time, end_time in rows:
        result.append({"type": "busy" if kind == "busy" else "request",
                       "day": day, "end_day": last,
                       "message": "Your busy block" if kind == "busy" and owner == actor else
                                  "Other parent has a busy block" if kind == "busy" else
                                  "Another schedule request overlaps",
                       "start_time": start_time if kind == "busy" else "",
                       "end_time": end_time if kind == "busy" else ""})
    try:
        rows = db.execute("""SELECT day,title FROM together_plans WHERE day BETWEEN ? AND ?
            AND status='agreed' AND kind='event' ORDER BY day,id LIMIT ?""",
            (start, end, 30 - len(result))).fetchall()
    except sqlite3.OperationalError:
        rows = []
    for day, title in rows:
        result.append({"type": "agreed_plan", "day": day, "end_day": day,
                       "message": f"Agreed plan: {title[:120]}"})
    return result


def create(db: sqlite3.Connection, actor: str, payload: dict) -> tuple[int, list[dict]]:
    if actor not in PARENTS or not isinstance(payload, dict):
        raise ValueError("Parent sign-in required.")
    kind = payload.get("type")
    if kind not in TYPES:
        raise ValueError("Choose a scheduling type.")
    child = payload.get("child", "both")
    reason = payload.get("reason", "work" if kind == "busy" else "other")
    if child not in CHILDREN or reason not in REASONS:
        raise ValueError("Choose a valid child and reason.")
    start = _date(payload.get("start_day", ""))
    end = _date(payload.get("end_day") or start)
    if end < start or (date.fromisoformat(end) - date.fromisoformat(start)).days > 45:
        raise ValueError("Choose a date range of 45 days or less.")
    start_time = _time(payload.get("start_time", ""))
    end_time = _time(payload.get("end_time", ""))
    if (start_time and not end_time) or (end_time and not start_time) or (
            start == end and end_time and end_time <= start_time):
        raise ValueError("Add a valid start and end time, or leave both blank.")
    current_plan = _text(payload.get("current_plan", ""), 500, "Current plan")
    proposed_plan = _text(payload.get("proposed_plan", ""), 1000, "Proposed plan",
                          kind != "busy")
    exchange_place = _text(payload.get("exchange_place", ""), 160, "Exchange place")
    driver = _text(payload.get("driver", ""), 120, "Driver")
    contact = _text(payload.get("contact", ""), 240, "Emergency contact")
    response_due = _date(payload.get("response_due", ""), False)
    private_note = _text(payload.get("private_note", ""), 500, "Private note")
    share_busy = payload.get("share_busy", False)
    if type(share_busy) is not bool:
        raise ValueError("Choose whether to share only busy time.")
    if kind == "busy" and (current_plan or proposed_plan or exchange_place or driver or contact or response_due):
        raise ValueError("A busy block only shares its time range.")
    if kind != "busy" and private_note:
        raise ValueError("Private notes belong on busy blocks.")
    if kind == "vacation" and reason == "other":
        reason = "vacation"
    if kind == "emergency" and reason == "other":
        reason = "emergency"
    ensure(db)
    if kind == "change" and not current_plan:
        current_plan = parenting_schedule.current_plan(db, start, end)
        if not current_plan:
            raise ValueError("Describe the current arrangement before proposing a change.")
    overlap = conflicts(db, actor, start, end)
    now = int(time.time())
    status = "busy" if kind == "busy" else "proposed"
    with db:
        cursor = db.execute("""INSERT INTO together_schedule_requests
            (type,author,child,reason,start_day,end_day,start_time,end_time,current_plan,
             proposed_plan,exchange_place,driver,contact,response_due,private_note,share_busy,
             status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (kind, actor, child, reason, start, end, start_time, end_time, current_plan,
             proposed_plan, exchange_place, driver, contact, response_due, private_note,
             int(share_busy), status, now, now))
        id_ = cursor.lastrowid
        _event(db, _row(db, id_), actor, "created")
    return id_, overlap


def respond(db: sqlite3.Connection, actor: str, request_id: object,
            action: object, note: object = "") -> None:
    if actor not in PARENTS or type(request_id) is not int or not isinstance(action, str):
        raise ValueError("Invalid scheduling response.")
    note = _text(note, 500, "Response")
    ensure(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _row(db, request_id)
        if not row or row["type"] == "busy":
            raise ValueError("Request not found.")
        if action == "comment":
            if not note:
                raise ValueError("Write a response first.")
            _event(db, row, actor, action, note)
            return
        owner = actor == row["author"]
        if action == "withdraw" and owner and row["status"] == "proposed":
            status = "withdrawn"
        elif (action == "acknowledge" and not owner and row["type"] == "emergency"
              and row["status"] == "proposed" and not row["acknowledged_by"]):
            status = row["status"]
            row["acknowledged_by"] = actor
        elif action in ("agree", "decline") and not owner and row["status"] == "proposed":
            status = "agreed" if action == "agree" else "declined"
            row["decided_by"] = actor
        else:
            raise ValueError("This response is unavailable.")
        if action == "decline" and not note:
            raise ValueError("Add a short response explaining what needs to change.")
        db.execute("""UPDATE together_schedule_requests SET status=?,acknowledged_by=?,decided_by=?,
            updated_at=? WHERE id=?""", (status, row["acknowledged_by"], row["decided_by"],
                                         int(time.time()), request_id))
        _event(db, _row(db, request_id), actor, action, note)


def feed(db: sqlite3.Connection, viewer: str) -> list[dict]:
    if viewer not in PARENTS:
        raise ValueError("Parent sign-in required.")
    ensure(db)
    rows = [dict(zip(FIELDS, values)) for values in db.execute(f"""SELECT {','.join(FIELDS)}
        FROM together_schedule_requests WHERE type!='busy' OR author=? OR share_busy=1
        ORDER BY id DESC""", (viewer,))]
    history = {}
    for request_id, actor, action, note, snapshot, at in db.execute("""
            SELECT e.request_id,e.actor,e.action,e.note,e.snapshot,e.created_at
            FROM together_schedule_events e JOIN together_schedule_requests r ON r.id=e.request_id
            WHERE r.type!='busy' OR r.author=? ORDER BY e.id""", (viewer,)):
        history.setdefault(request_id, []).append(dict(actor=actor, action=action, note=note,
                                                       created_at=at, snapshot=json.loads(snapshot)))
    through = max((row["end_day"] for row in rows if row["type"] != "busy"), default=None)
    patterns = parenting_schedule.approved_patterns(db, through) if through else []
    for row in rows:
        row["events"] = history.get(row["id"], [])
        if row["type"] == "busy":
            if row["author"] != viewer:
                row.update(reason="", private_note="", child="both")
            row.update(normal_overnights=[], conflicts=[])
            continue
        row["normal_overnights"] = parenting_schedule.project_overnights(
            patterns, row["start_day"], row["end_day"])
        row["conflicts"] = conflicts(db, viewer, row["start_day"], row["end_day"], row["id"])
    return rows


def calendar_rows(db: sqlite3.Connection, viewer: str) -> list[dict]:
    return calendar_from_feed(feed(db, viewer))


def calendar_from_feed(requests: list[dict]) -> list[dict]:
    rows = []
    for item in requests:
        if item["type"] == "busy" or item["status"] in ("declined", "withdrawn"):
            continue
        label = "Agreed" if item["status"] == "agreed" else "Proposed"
        title = ("Urgent change" if item["type"] == "emergency" else
                 "Vacation" if item["type"] == "vacation" else "Schedule change")
        start = date.fromisoformat(item["start_day"])
        last = date.fromisoformat(item["end_day"])
        for offset in range((last - start).days + 1):
            day = start + timedelta(days=offset)
            rows.append(dict(date=day.isoformat(), title=f"{label}: {title}",
                             child="" if item["child"] == "both" else item["child"],
                             source="Together scheduling", request_id=item["id"],
                             status=item["status"], detail=item["proposed_plan"][:200]))
    return rows
