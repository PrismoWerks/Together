"""Portable snapshot of the Home-owned Together records visible to one parent."""

from __future__ import annotations

import base64
import hashlib
import html
import sqlite3
import time
from datetime import datetime, timezone

from . import family_records, home_bridge, parenting_schedule, schedule_requests


def build(db: sqlite3.Connection, viewer: str) -> dict:
    if viewer not in ("parent_one", "parent_two"):
        raise ValueError("Parent sign-in required.")
    plans_model = home_bridge.together_plans
    mailbox_model = home_bridge.together_mailbox
    plans_model.ensure(db)
    mailbox_model.ensure(db)

    columns = ("id", "author", "kind", "title", "detail", "day", "start_time",
               "end_time", "location", "meal_slot", "meal_for", "meal_visibility",
               "grocery_items", "status", "decided_by", "done_by", "created_at", "updated_at")
    plans = []
    for row in db.execute("""SELECT id,author,kind,title,detail,day,start_time,end_time,location,
            meal_slot,meal_for,meal_visibility,grocery_items,status,decided_by,done_by,
            created_at,updated_at FROM together_plans
            WHERE kind!='meal' OR meal_visibility!='private' OR author=? ORDER BY id""", (viewer,)):
        plan = dict(zip(columns, row))
        plan["replies"] = [dict(zip(("id", "author", "body", "created_at"), reply))
                           for reply in db.execute("""SELECT id,author,body,created_at
                               FROM together_plan_replies WHERE plan_id=? ORDER BY id""", (plan["id"],))]
        plans.append(plan)

    posts = []
    for row in db.execute("""SELECT id,author,child,kind,body,image,state,approved_by,created_at
            FROM together_posts ORDER BY id"""):
        id_, author, child, kind, body, image, state, approved_by, created_at = row
        post = dict(id=id_, author=author, child=child, kind=kind, body=body,
                    state=state, approved_by=approved_by, created_at=created_at)
        if image:
            post["image"] = dict(mime_type="image/png", sha256=hashlib.sha256(image).hexdigest(),
                                 base64=base64.b64encode(image).decode("ascii"))
        posts.append(post)

    records = family_records.feed(db, viewer)
    schedules = schedule_requests.feed(db, viewer)
    rotations = parenting_schedule.feed(db, viewer)

    return {
        "format": "together-home-snapshot-v2",
        "exported_at": datetime.fromtimestamp(time.time(), timezone.utc).isoformat(),
        "exported_for": viewer,
        "scope": "Home-owned Together plans, replies, child posts, and family records visible to this parent",
        "limits": ["This is a current-state snapshot, not a complete change or read log.",
                   "The older standalone pilot and external Google data are not included.",
                   "Private household meals and family records from the other parent are excluded.",
                   "A reported payment or exchange check-in is a parent's entry, not bank or GPS verification."],
        "plans": plans,
        "posts": posts,
        "family_records": records,
        "schedule_requests": schedules,
        "rotations": rotations,
    }


def printable(document: dict) -> bytes:
    """Human-readable report for the browser's Print / Save as PDF action."""
    esc = lambda value: html.escape(str(value if value is not None else ""))
    parts = ["<!doctype html><html lang='en'><meta charset='utf-8'>",
             "<title>Together records</title><h1>Together records</h1>",
             f"<p>Exported for {esc(document['exported_for'])} at {esc(document['exported_at'])} UTC.</p>",
             "<p>This report contains entries visible to this parent. A reported payment or exchange "
             "check-in is a parent's entry, not independent verification.</p>"]
    for heading, rows, fields in (
        ("Plans and messages", document["plans"], ("author", "kind", "title", "detail", "day", "status")),
        ("Family records", document["family_records"],
         ("kind", "author", "visibility", "title", "body", "category", "day", "place",
          "bring", "amount_cents", "share_percent", "link", "status")),
        ("Schedule requests and availability", document["schedule_requests"],
         ("type", "author", "child", "reason", "start_day", "end_day", "start_time",
          "end_time", "current_plan", "proposed_plan", "exchange_place", "driver", "contact",
          "response_due", "private_note", "status")),
        ("Regular overnight rotations", document.get("rotations", []),
         ("author", "effective_day", "weeks", "overnights", "status", "decided_by")),
        ("Child mailbox", document["posts"], ("author", "child", "kind", "body", "state")),
    ):
        parts.append(f"<h2>{heading}</h2>")
        if not rows:
            parts.append("<p>No entries.</p>")
        for row in rows:
            parts.append(f"<article><h3>{esc(row.get('title') or row.get('kind'))}</h3><dl>")
            for field in fields:
                value = row.get(field)
                if value not in (None, "", 0):
                    if field == "amount_cents":
                        value = f"${value / 100:,.2f}"
                    parts.append(f"<dt>{esc(field.replace('_', ' ').title())}</dt><dd>{esc(value)}</dd>")
            parts.append("</dl>")
            history = row.get("events") or row.get("replies") or []
            if history:
                parts.append("<h4>History</h4><ul>")
                for event in history:
                    version = event.get("snapshot") or {}
                    parts.append(f"<li>{esc(event.get('actor') or event.get('author'))}: "
                                 f"{esc(event.get('action') or event.get('body'))} "
                                 f"{esc(event.get('note'))} ({esc(event.get('created_at'))})"
                                 f"{': ' + esc(version.get('body') or version.get('proposed_plan')) if version else ''}</li>")
                parts.append("</ul>")
            parts.append("</article>")
    parts.append("</html>")
    return "\n".join(parts).encode("utf-8")
