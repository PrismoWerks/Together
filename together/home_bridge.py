"""Read a small, explicit family projection from the installed Prismo Home."""

from __future__ import annotations

import json
import os
import sys
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import urlopen

from . import family_records, local_home_data as home_data, parenting_schedule, schedule_requests, together_mailbox, together_plans

# Home is an explicit read-only source for calendar context. Together records
# always live in its own store, including when Home integration is enabled.
HOME_CHECKOUT = os.environ.get("PRISMO_HOME_CHECKOUT", "")
if HOME_CHECKOUT:
    sys.path.insert(0, str(Path(HOME_CHECKOUT).expanduser().resolve()))
    import home_link  # type: ignore
else:
    home_link = None


def _source() -> dict:
    if home_link is None:
        return {}
    try:
        data = home_link.gup_readings()
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        try:
            with urlopen("http://127.0.0.1:8788/api/data", timeout=3) as response:
                data = json.load(response)
        except (OSError, ValueError):
            data = {}
    return home_link.active_sources(data)


def _date(row: dict) -> str:
    for key in ("date", "start_date"):
        value = row.get(key)
        if isinstance(value, str) and len(value) >= 10:
            return value[:10]
    for key in ("start", "at", "start_at"):
        value = row.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return datetime.fromtimestamp(value).astimezone().date().isoformat()
    return ""


def calendar_projection(viewer: str = "parent_one") -> dict:
    data = _source()
    family = data.get("family") or {}
    kids = family.get("kids") or {}
    calendar = []
    for row in [*(kids.get("calendar") or []), *(kids.get("school_events") or [])]:
        if not isinstance(row, dict):
            continue
        day = _date(row)
        if day:
            calendar.append(dict(date=day, title=str(row.get("title") or row.get("name") or "School event")[:120],
                                 child=str(row.get("child") or "")[:30], source="Kids calendar"))
    for row in kids.get("parenting_time") or []:
        if isinstance(row, dict) and _date(row):
            calendar.append(dict(date=_date(row), title="Time together", child="", source="Parenting schedule"))
    # The existing Supperlist source belongs to Parent One's household. A
    # parent's private pantry and meal schedule do not become shared data.
    meals = (kids.get("meals") or {}) if viewer == "parent_one" else {}
    for row in meals.get("kids_slots") or []:
        if isinstance(row, dict) and _date(row):
            calendar.append(dict(date=_date(row), title="Meal plan", child=str(row.get("child") or "")[:30],
                                 source="Meals & pantry", meals=[str(x)[:80] for x in (row.get("meals") or [])[:5]]))
    # Do not put Parent One's private personal calendar, finances, messages, or
    # legal records into the browser response. These need deliberate review.
    seen = set()
    distinct = []
    for row in calendar:
        key = (row["date"], row["title"], row["child"], row["source"])
        if key not in seen:
            distinct.append(row)
            seen.add(key)
    return dict(calendar=sorted(distinct, key=lambda row: (row["date"], row["title"]))[:250],
                meals_available=bool(meals.get("available")),
                meals={"available": bool(meals.get("available")),
                       "recipes": [{"title": str(row.get("title") or "")[:120],
                                    "servings": row.get("servings")}
                                   for row in (meals.get("recipes") or [])[:20] if isinstance(row, dict)],
                       "kids_slots": [{"date": _date(row), "child": str(row.get("child") or "")[:30],
                                       "meals": [str(x)[:80] for x in (row.get("meals") or [])[:5]]}
                                      for row in (meals.get("kids_slots") or [])[:30]
                                      if isinstance(row, dict) and _date(row)]},
                source_updated=data.get("generated_at"),
                source_available=bool(data))


def snapshot(username: str, records_path: Path | None = None) -> dict:
    if username not in ("parent_one", "parent_two"):
        raise ValueError("A parent account is required.")
    view = calendar_projection(username)
    with closing(home_data.database(records_path)) as db:
        today = datetime.now().astimezone().date()
        rotation_rows = parenting_schedule.calendar_rows(
            db, (today - timedelta(days=30)).isoformat(),
            (today + timedelta(days=365)).isoformat())
        view["rotations"] = parenting_schedule.feed(db, username)
        view["posts"] = together_mailbox.parent_feed(db)
        view["plans"] = together_plans.parent_feed(db, username)
        view["family_records"] = family_records.feed(db, username)
        view["schedule_requests"] = schedule_requests.feed(db, username)
        view["pickup_store"] = together_plans.pickup_store(db, username)
        if rotation_rows:
            view["calendar"] = [row for row in view["calendar"] if row["source"] != "Parenting schedule"]
        view["calendar"] = sorted(view["calendar"] + rotation_rows
                                  + together_plans.calendar_rows(db, username)
                                  + schedule_requests.calendar_from_feed(view["schedule_requests"]),
                                  key=lambda row: (row["date"], row["title"]))
        view["source_available"] = view["source_available"] or bool(rotation_rows)
    return view


def child_snapshot(child: str, records_path: Path | None = None) -> dict:
    if child not in together_mailbox.CHILDREN:
        raise ValueError("Unknown child.")
    # Only the explicit family calendar projection and approved child mailbox.
    view = calendar_projection("child")
    calendar = [row for row in view["calendar"] if not row["child"] or row["child"].lower() == child]
    with closing(home_data.database(records_path)) as db:
        today = datetime.now().astimezone().date()
        rotation_rows = parenting_schedule.calendar_rows(
            db, (today - timedelta(days=30)).isoformat(),
            (today + timedelta(days=365)).isoformat())
        if rotation_rows:
            calendar = [row for row in calendar if row["source"] != "Parenting schedule"]
        calendar += rotation_rows
        posts = together_mailbox.child_feed(db, child)
    return dict(calendar=sorted(calendar, key=lambda row: (row["date"], row["title"])),
                posts=posts, source_available=view["source_available"] or bool(rotation_rows))
