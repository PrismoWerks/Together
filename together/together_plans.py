"""Home-owned shared plans for the two parent Together views."""

from __future__ import annotations

import sqlite3
import time
from datetime import date

PARENTS = ("parent_one", "parent_two")
KINDS = ("event", "meal", "task", "note")
MEAL_SLOTS = ("", "breakfast", "lunch", "dinner", "snack")
MEAL_FOR = ("", "self", "family", "children", "child_one", "child_two")
MEAL_VISIBILITY = ("shared", "private")
PICKUP_STORES = ("", "jewel", "target", "walmart")


def ensure(db: sqlite3.Connection) -> None:
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS together_plans (
            id INTEGER PRIMARY KEY,
            author TEXT NOT NULL CHECK(author IN ('parent_one','parent_two')),
            kind TEXT NOT NULL CHECK(kind IN ('event','meal','task','note')),
            title TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            day TEXT NOT NULL DEFAULT '',
            start_time TEXT NOT NULL DEFAULT '',
            end_time TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            meal_slot TEXT NOT NULL DEFAULT '',
            meal_for TEXT NOT NULL DEFAULT '',
            meal_visibility TEXT NOT NULL DEFAULT 'shared',
            grocery_items TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('proposed','agreed','declined','posted','done')),
            decided_by TEXT,
            done_by TEXT,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS together_plan_replies (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL REFERENCES together_plans(id),
            author TEXT NOT NULL CHECK(author IN ('parent_one','parent_two')),
            body TEXT NOT NULL,
            created_at INTEGER NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS together_plans_day ON together_plans(day,status)")
        db.execute("CREATE INDEX IF NOT EXISTS together_plan_replies_plan ON together_plan_replies(plan_id,id)")
        columns = {row[1] for row in db.execute("PRAGMA table_info(together_plans)")}
        for name in ("start_time", "end_time", "location", "meal_slot", "meal_for",
                     "grocery_items"):
            if name not in columns:
                db.execute(f"ALTER TABLE together_plans ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        if "meal_visibility" not in columns:
            db.execute("ALTER TABLE together_plans ADD COLUMN meal_visibility TEXT NOT NULL DEFAULT 'shared'")
        db.execute("""CREATE TABLE IF NOT EXISTS together_meal_settings (
            parent TEXT PRIMARY KEY CHECK(parent IN ('parent_one','parent_two')),
            pickup_store TEXT NOT NULL DEFAULT '' CHECK(pickup_store IN ('','jewel','target','walmart'))
        )""")


def _text(value: object, maximum: int, label: str, required: bool = False) -> str:
    if not isinstance(value, str) or "\x00" in value or len(value.strip()) > maximum:
        raise ValueError(f"{label} is too long or invalid.")
    cleaned = value.strip()
    if required and not cleaned:
        raise ValueError(f"Add a {label.lower()}.")
    return cleaned


def _day(value: object) -> str:
    cleaned = _text(value, 10, "Date")
    if not cleaned:
        return ""
    try:
        if date.fromisoformat(cleaned).isoformat() != cleaned:
            raise ValueError
    except ValueError as exc:
        raise ValueError("Date must be YYYY-MM-DD.") from exc
    return cleaned


def _time(value: object) -> str:
    cleaned = _text(value, 5, "Time")
    if not cleaned:
        return ""
    if (len(cleaned) != 5 or cleaned[2] != ":" or not cleaned[:2].isdigit()
            or not cleaned[3:].isdigit() or int(cleaned[:2]) > 23
            or int(cleaned[3:]) > 59):
        raise ValueError("Time must be HH:MM.")
    return cleaned


def create(db: sqlite3.Connection, author: str, kind: object, title: object,
           detail: object = "", day: object = "", start_time: object = "",
           end_time: object = "", location: object = "", meal_slot: object = "",
           meal_for: object = "", meal_visibility: object = "shared",
           grocery_items: object = "") -> int:
    if author not in PARENTS or kind not in KINDS:
        raise ValueError("Choose a parent and a plan type.")
    title = _text(title, 120, "Title", True)
    detail = _text(detail, 1200, "Details")
    day = _day(day)
    start_time = _time(start_time)
    end_time = _time(end_time)
    location = _text(location, 160, "Location")
    if meal_slot not in MEAL_SLOTS or meal_for not in MEAL_FOR or meal_visibility not in MEAL_VISIBILITY:
        raise ValueError("Choose a valid meal and who it is for.")
    grocery_items = _text(grocery_items, 1200, "Groceries")
    if kind != "meal" and (meal_slot or meal_for or grocery_items or meal_visibility != "shared"):
        raise ValueError("Meal details belong on a meal plan.")
    if kind == "meal" and meal_visibility == "private" and meal_for == "family":
        raise ValueError("A meal for everyone together must be shared.")
    if kind in ("event", "meal") and not day:
        raise ValueError("Choose a date for the calendar or meal.")
    if end_time and (not start_time or end_time <= start_time):
        raise ValueError("End time must be after the start time.")
    now = int(time.time())
    ensure(db)
    with db:
        row = db.execute("""INSERT INTO together_plans
            (author,kind,title,detail,day,start_time,end_time,location,meal_slot,meal_for,
             meal_visibility,grocery_items,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (author, kind, title, detail, day, start_time, end_time, location, meal_slot, meal_for,
             meal_visibility, grocery_items,
             "posted" if kind == "note" or (kind == "meal" and (meal_visibility == "private" or meal_for in ("self", "children", "child_one", "child_two")))
             else "proposed", now, now))
    return row.lastrowid


def decide(db: sqlite3.Connection, plan_id: object, actor: str, agree: object) -> None:
    if actor not in PARENTS or type(plan_id) is not int or type(agree) is not bool:
        raise ValueError("Invalid decision.")
    ensure(db)
    with db:
        row = db.execute("SELECT author,status FROM together_plans WHERE id=?", (plan_id,)).fetchone()
        if not row or row[1] != "proposed" or row[0] == actor:
            raise ValueError("Only the other parent can decide a pending plan.")
        db.execute("UPDATE together_plans SET status=?,decided_by=?,updated_at=? WHERE id=?",
                   ("agreed" if agree else "declined", actor, int(time.time()), plan_id))


def complete(db: sqlite3.Connection, plan_id: object, actor: str) -> None:
    if actor not in PARENTS or type(plan_id) is not int:
        raise ValueError("Invalid task completion.")
    ensure(db)
    with db:
        row = db.execute("SELECT kind,status FROM together_plans WHERE id=?", (plan_id,)).fetchone()
        if not row or row[0] != "task" or row[1] != "agreed":
            raise ValueError("Only an agreed task can be completed.")
        db.execute("UPDATE together_plans SET status='done',done_by=?,updated_at=? WHERE id=?",
                   (actor, int(time.time()), plan_id))


def reply(db: sqlite3.Connection, plan_id: object, author: str, body: object) -> int:
    if author not in PARENTS or type(plan_id) is not int:
        raise ValueError("Invalid reply.")
    body = _text(body, 600, "Reply", True)
    ensure(db)
    with db:
        plan = db.execute("SELECT author,kind,meal_visibility FROM together_plans WHERE id=?",
                          (plan_id,)).fetchone()
        if not plan:
            raise ValueError("Plan not found.")
        if plan[1] == "meal" and plan[2] == "private" and plan[0] != author:
            raise ValueError("Plan not found.")
        now = int(time.time())
        row = db.execute("INSERT INTO together_plan_replies(plan_id,author,body,created_at) VALUES(?,?,?,?)",
                         (plan_id, author, body, now))
        db.execute("UPDATE together_plans SET updated_at=? WHERE id=?", (now, plan_id))
    return row.lastrowid


def parent_feed(db: sqlite3.Connection, viewer: str = "parent_one") -> list[dict]:
    if viewer not in PARENTS:
        raise ValueError("A parent account is required.")
    ensure(db)
    rows = db.execute("""SELECT id,author,kind,title,detail,day,start_time,end_time,location,meal_slot,meal_for,
        meal_visibility,grocery_items,status,decided_by,done_by,
        created_at,updated_at FROM together_plans
        WHERE kind!='meal' OR meal_visibility!='private' OR author=?
        ORDER BY updated_at DESC,id DESC LIMIT 100""", (viewer,)).fetchall()
    result = []
    for row in rows:
        item = dict(zip(("id", "author", "kind", "title", "detail", "day",
                         "start_time", "end_time", "location", "meal_slot", "meal_for",
                         "meal_visibility", "grocery_items", "status",
                         "decided_by", "done_by", "created_at", "updated_at"), row))
        item["replies"] = [dict(id=r[0], author=r[1], body=r[2], created_at=r[3]) for r in
                           reversed(db.execute("""SELECT id,author,body,created_at
                               FROM together_plan_replies WHERE plan_id=? ORDER BY id DESC LIMIT 30""",
                               (row[0],)).fetchall())]
        result.append(item)
    return result


def calendar_rows(db: sqlite3.Connection, viewer: str = "parent_one") -> list[dict]:
    if viewer not in PARENTS:
        raise ValueError("A parent account is required.")
    ensure(db)
    rows = db.execute("""SELECT id,author,kind,title,detail,day,start_time,end_time,location,
        meal_slot,meal_for,meal_visibility,status FROM together_plans
        WHERE day<>'' AND kind IN ('event','meal','task')
          AND (status IN ('proposed','agreed','done') OR (kind='meal' AND status='posted'))
          AND (kind!='meal' OR meal_visibility!='private' OR author=?)
        ORDER BY day,id LIMIT 250""", (viewer,)).fetchall()
    return [dict(id=r[0], author=r[1], kind=r[2], title=r[3], detail=r[4], date=r[5],
                 start_time=r[6], end_time=r[7], location=r[8], meal_slot=r[9],
                 meal_for=r[10], meal_visibility=r[11], status=r[12],
                 source="Together", child="") for r in rows]


def pickup_store(db: sqlite3.Connection, parent: str) -> str:
    if parent not in PARENTS:
        raise ValueError("A parent account is required.")
    ensure(db)
    row = db.execute("SELECT pickup_store FROM together_meal_settings WHERE parent=?", (parent,)).fetchone()
    return row[0] if row else ""


def set_pickup_store(db: sqlite3.Connection, parent: str, store: object) -> None:
    if parent not in PARENTS or store not in PICKUP_STORES:
        raise ValueError("Choose Jewel-Osco, Target, or Walmart.")
    ensure(db)
    with db:
        db.execute("""INSERT INTO together_meal_settings(parent,pickup_store) VALUES(?,?)
            ON CONFLICT(parent) DO UPDATE SET pickup_store=excluded.pickup_store""", (parent, store))
