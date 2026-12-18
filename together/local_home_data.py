"""Standalone storage for Together plans and messages.

The installed Home integration can supply its own database explicitly through
PRISMO_HOME_CHECKOUT. This module keeps development data outside the checkout.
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
