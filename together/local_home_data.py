"""Standalone storage for Together plans and messages.

Home may supply read-only calendar context. Account and family databases
stay together in the selected household directory.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from . import together_mailbox, together_plans


def data_root() -> Path:
    override = os.environ.get("TOGETHER_DATA_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_DATA_HOME")
    return (Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share") / "together"


def records_path(account_path: Path) -> Path:
    """Keep the standard filename for demos, migrations and existing installations."""
    name = account_path.name
    return account_path.with_name("home_shared.sqlite" if name == "together.sqlite"
                                  else name + ".home_shared.sqlite")


def database(path: Path | None = None) -> sqlite3.Connection:
    target = Path(path) if path is not None else data_root() / "home_shared.sqlite"
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(target.parent, 0o700)
    db = sqlite3.connect(target, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    together_plans.ensure(db)
    together_mailbox.ensure(db)
    os.chmod(target, 0o600)
    return db
