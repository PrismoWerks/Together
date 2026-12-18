"""Home-owned family mailbox with a two-parent delivery gate."""

from __future__ import annotations

import base64
import io
import sqlite3
import time
from PIL import Image, UnidentifiedImageError

CHILDREN = ("child_one", "child_two")
PARENTS = ("parent_one", "parent_two")
MAX_IMAGE_BYTES = 1_000_000


def ensure(db: sqlite3.Connection) -> None:
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS together_posts (
            id INTEGER PRIMARY KEY,
            author TEXT NOT NULL,
            child TEXT NOT NULL,
            kind TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            image BLOB,
            state TEXT NOT NULL,
            approved_by TEXT,
            created_at INTEGER NOT NULL,
            CHECK(author IN ('child_one','child_two','parent_one','parent_two')),
            CHECK(child IN ('child_one','child_two')),
            CHECK(kind IN ('note','drawing','photo')),
            CHECK(state IN ('parent_inbox','pending_parent','approved','declined'))
        )""")


def _clean_image(data: str | None) -> bytes | None:
    if not data:
        return None
    if not isinstance(data, str) or not data.startswith("data:image/png;base64,"):
        raise ValueError("Choose a PNG drawing or photo.")
    try:
        raw = base64.b64decode(data.split(",", 1)[1], validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError("Image could not be read.") from exc
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Image is too large. Choose a smaller picture.")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            if image.format != "PNG" or image.width > 1200 or image.height > 1200:
                raise ValueError("Choose a PNG image up to 1200 pixels per side.")
            clean = image.convert("RGB")
            output = io.BytesIO()
            clean.save(output, format="PNG", optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Image could not be read.") from exc
    result = output.getvalue()
    if len(result) > MAX_IMAGE_BYTES:
        raise ValueError("Image is too large. Choose a smaller picture.")
    return result


def create_child(db: sqlite3.Connection, child: str, kind: str,
                 body: str, image_data: str | None = None) -> int:
    if child not in CHILDREN or kind not in ("note", "drawing", "photo"):
        raise ValueError("Choose a child and a note, drawing, or photo.")
    if not isinstance(body, str) or len(body) > 600:
        raise ValueError("Keep the note under 600 characters.")
    image = _clean_image(image_data)
    if not body.strip() and image is None:
        raise ValueError("Add words or a picture first.")
    if kind in ("drawing", "photo") and image is None:
        raise ValueError("Add a picture first.")
    ensure(db)
    with db:
        cur = db.execute("INSERT INTO together_posts(author,child,kind,body,image,state,created_at) "
                         "VALUES(?,?,?,?,?,'parent_inbox',?)",
                         (child, child, kind, body.strip(), image, int(time.time())))
    return cur.lastrowid


def create_parent(db: sqlite3.Connection, parent: str, child: str, body: str) -> int:
    if parent not in PARENTS or child not in CHILDREN:
        raise ValueError("Choose a parent and child.")
    if not isinstance(body, str) or not body.strip() or len(body) > 600:
        raise ValueError("Write a message under 600 characters.")
    ensure(db)
    with db:
        cur = db.execute("INSERT INTO together_posts(author,child,kind,body,state,created_at) "
                         "VALUES(?,?,'note',?,'pending_parent',?)",
                         (parent, child, body.strip(), int(time.time())))
    return cur.lastrowid


def decide(db: sqlite3.Connection, post_id: int, approver: str, approve: bool) -> None:
    """Call only after authenticating the approver as the other parent."""
    if approver not in PARENTS or type(post_id) is not int or type(approve) is not bool:
        raise ValueError("Invalid approval.")
    ensure(db)
    with db:
        row = db.execute("SELECT author,state FROM together_posts WHERE id=?", (post_id,)).fetchone()
        if not row or row[1] != "pending_parent" or row[0] == approver:
            raise ValueError("Only the other parent can decide a pending message.")
        db.execute("UPDATE together_posts SET state=?,approved_by=? WHERE id=? AND state='pending_parent'",
                   ("approved" if approve else "declined", approver, post_id))


def _rows(db: sqlite3.Connection, where: str, params: tuple) -> list[dict]:
    ensure(db)
    rows = db.execute("SELECT id,author,child,kind,body,image,state,approved_by,created_at "
                      "FROM together_posts WHERE " + where + " ORDER BY id DESC LIMIT 80", params)
    return [dict(id=id_, author=author, child=child, kind=kind, body=body,
                 image=("data:image/png;base64," + base64.b64encode(image).decode()) if image else None,
                 state=state, approved_by=approved_by, created_at=created_at)
            for id_, author, child, kind, body, image, state, approved_by, created_at in rows]


def parent_feed(db: sqlite3.Connection) -> list[dict]:
    return _rows(db, "1=1", ())


def child_feed(db: sqlite3.Connection, child: str) -> list[dict]:
    if child not in CHILDREN:
        raise ValueError("Unknown child.")
    # Never deliver pending or declined parent messages to a child.
    return _rows(db, "child=? AND (author=? OR (state='approved' AND approved_by IS NOT NULL "
                 "AND approved_by<>author))", (child, child))
