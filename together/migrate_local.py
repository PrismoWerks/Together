"""Move a legacy local Together household into its standalone data store.

Run only against SQLite backups while the old service is stopped. The caller
supplies role mappings locally; no account names or records are logged.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from . import family_records, local_home_data, parenting_schedule, schedule_requests
from .core import Store
from .supperlist_connector import Connector


AUTH_TABLES = (
    "users", "login_attempts", "password_recovery", "sessions", "child_pairings",
    "child_sessions", "parent_invites", "items", "events", "supperlist_connections",
)
SHARED_TABLES = (
    "together_plans", "together_plan_replies", "together_meal_settings",
    "together_posts", "together_family_records", "together_family_events",
    "together_schedule_requests", "together_schedule_events",
    "together_rotations", "together_rotation_events",
)
ROLE_COLUMNS = {
    "users": ("username",), "login_attempts": ("username",),
    "parent_invites": ("username",), "child_pairings": ("child",),
    "child_sessions": ("child",),
    "together_plans": ("author", "decided_by", "done_by", "meal_for"),
    "together_plan_replies": ("author",), "together_meal_settings": ("parent",),
    "together_posts": ("author", "child", "approved_by"),
    "together_family_records": ("author",), "together_family_events": ("actor",),
    "together_schedule_requests": ("author", "child", "acknowledged_by", "decided_by"),
    "together_schedule_events": ("actor",),
    "together_rotations": ("author", "decided_by"),
    "together_rotation_events": ("actor",),
}
JSON_COLUMNS = {"together_family_events": ("snapshot",),
                "together_schedule_events": ("snapshot",),
                "together_rotations": ("overnights",)}


def _replace_json(value: str, roles: dict[str, str]) -> str:
    if not value:
        return value

    def walk(item):
        if isinstance(item, dict):
            return {roles.get(key, key): walk(child) for key, child in item.items()}
        if isinstance(item, list):
            return [walk(child) for child in item]
        if isinstance(item, str):
            return roles.get(item, item)
        return item

    return json.dumps(walk(json.loads(value)), ensure_ascii=False, separators=(",", ":"))


def _copy_table(source: sqlite3.Connection, destination: sqlite3.Connection,
                table: str, roles: dict[str, str]) -> int:
    old_columns = [row[1] for row in source.execute(f'PRAGMA table_info("{table}")')]
    new_columns = [row[1] for row in destination.execute(f'PRAGMA table_info("{table}")')]
    if not old_columns or set(old_columns) != set(new_columns):
        raise ValueError(f"Schema mismatch in {table}; review before migrating.")
    quoted = ",".join(f'"{column}"' for column in new_columns)
    rows = []
    for old in source.execute(f'SELECT {quoted} FROM "{table}"'):
        values = dict(zip(new_columns, old))
        for column in ROLE_COLUMNS.get(table, ()):
            if isinstance(values[column], str):
                values[column] = roles.get(values[column], values[column])
        if table == "together_plans" and values["meal_for"] == "boys":
            values["meal_for"] = "children"
        for column in JSON_COLUMNS.get(table, ()):
            values[column] = _replace_json(values[column], roles)
        rows.append(tuple(values[column] for column in new_columns))
    if rows:
        slots = ",".join("?" for _ in new_columns)
        destination.executemany(f'INSERT INTO "{table}" ({quoted}) VALUES ({slots})', rows)
    return len(rows)


def migrate(auth_backup: Path, shared_backup: Path, destination: Path,
            parent_roles: dict[str, str], child_roles: dict[str, str]) -> dict[str, int]:
    """Create a new store from consistent backups; never edit source files."""
    if (set(parent_roles.values()) != {"parent_one", "parent_two"}
            or set(child_roles.values()) != {"child_one", "child_two"}
            or len(parent_roles) != 2 or len(child_roles) != 2
            or len(set(parent_roles) | set(child_roles)) != 4):
        raise ValueError("Map two distinct parents and two distinct child roles.")
    roles = {**parent_roles, **child_roles}
    auth_backup, shared_backup, destination = map(Path, (auth_backup, shared_backup, destination))
    if not auth_backup.is_file() or not shared_backup.is_file() or destination.exists():
        raise ValueError("Use two existing backups and a new destination directory.")
    destination.mkdir(mode=0o700)
    os.chmod(destination, 0o700)
    auth_target = destination / "together.sqlite"
    shared_target = destination / "home_shared.sqlite"
    store = Store(auth_target)
    Connector(store)
    with closing(local_home_data.database(shared_target)) as db:
        family_records.ensure(db)
        schedule_requests.ensure(db)
        parenting_schedule.ensure(db)
    counts = {}
    for source_path, target_path, tables in (
        (auth_backup, auth_target, AUTH_TABLES),
        (shared_backup, shared_target, SHARED_TABLES),
    ):
        with closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)) as source:
            source.execute("PRAGMA query_only=ON")
            with closing(sqlite3.connect(target_path)) as target, target:
                target.execute("PRAGMA foreign_keys=ON")
                for table in tables:
                    counts[table] = _copy_table(source, target, table, roles)
                if target.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("Foreign key validation failed.")
        os.chmod(target_path, 0o600)
    return counts
