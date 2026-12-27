"""Small SQLite model for the local Together pilot."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path


SECTIONS = {"kids", "home", "us"}
KINDS = {"proposal", "question", "update", "checkin", "task", "event"}
SCOPES = {"private", "shared"}
SESSION_SECONDS = 7 * 24 * 60 * 60


class TogetherError(ValueError):
    pass


def password_hash(password: str) -> str:
    if not isinstance(password, str) or not 8 <= len(password) <= 256:
        raise TogetherError("Use at least 8 characters for the password.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + ":" + digest.hex()


def password_matches(password: str, stored: str) -> bool:
    if not isinstance(password, str) or len(password) > 256:
        return False
    try:
        salt, digest = stored.split(":", 1)
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(actual, bytes.fromhex(digest))
    except (ValueError, TypeError):
        return False


DUMMY_HASH = password_hash('not a real account password')


def clean_text(value: object, maximum: int, label: str, required: bool = False) -> str:
    if not isinstance(value, str):
        raise TogetherError(f"{label} must be text.")
    value = value.strip()
    if (required and not value) or len(value) > maximum or "\x00" in value:
        raise TogetherError(f"{label} is empty or too long.")
    return value


def sign_in_account(db: sqlite3.Connection, name: str):
    """Resolve a public sign-in name without changing internal parent roles."""
    key = name.strip().casefold()
    matches = [row for row in db.execute("SELECT * FROM users")
               if key in (row["username"].casefold(), row["display_name"].casefold())]
    return matches[0] if len(matches) == 1 else None


def available_sign_in_name(db: sqlite3.Connection, name: str, owner_id: int = 0) -> bool:
    key = name.casefold()
    return key not in ("parent_one", "parent_two") and not any(
        row["id"] != owner_id and key == row["display_name"].casefold()
        for row in db.execute("SELECT id,display_name FROM users"))


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        with closing(self.db()) as db, db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA foreign_keys=ON;
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL, password_hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS password_recovery (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id),
                    hint TEXT NOT NULL DEFAULT '',
                    code_hash TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                    csrf TEXT NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS login_attempts (
                    username TEXT PRIMARY KEY, window_start INTEGER NOT NULL,
                    attempts INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS child_pairings (
                    code_hash TEXT PRIMARY KEY, child TEXT NOT NULL,
                    expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS child_sessions (
                    token_hash TEXT PRIMARY KEY, child TEXT NOT NULL,
                    csrf TEXT NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS parent_invites (
                    code_hash TEXT PRIMARY KEY, username TEXT NOT NULL,
                    expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY, author_id INTEGER NOT NULL REFERENCES users(id),
                    scope TEXT NOT NULL CHECK(scope IN ('private','shared')),
                    section TEXT NOT NULL CHECK(section IN ('kids','home','us')),
                    kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                    due_date TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
                    created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id),
                    actor_id INTEGER NOT NULL REFERENCES users(id),
                    action TEXT NOT NULL, note TEXT NOT NULL, created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS items_scope_author ON items(scope,author_id,updated_at);
                CREATE INDEX IF NOT EXISTS events_item ON events(item_id,id);
            """)
        os.chmod(self.path, 0o600)

    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def add_user(self, username: str, display_name: str, password: str) -> int:
        username = clean_text(username.lower(), 40, "Username", True)
        display_name = clean_text(display_name, 80, "Display name", True)
        if not username.isascii() or not all(c.isalnum() or c in "_-" for c in username):
            raise TogetherError("Username may use letters, numbers, underscores, or hyphens.")
        hashed = password_hash(password)
        with closing(self.db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 2:
                raise TogetherError("This pilot supports two accounts.")
            if not available_sign_in_name(db, display_name):
                raise TogetherError("Choose a different sign-in name.")
            try:
                row = db.execute("INSERT INTO users(username,display_name,password_hash) VALUES (?,?,?)",
                                 (username, display_name, hashed))
            except sqlite3.IntegrityError as exc:
                raise TogetherError("That username already exists.") from exc
            return row.lastrowid

    def create_first_parent(self, display_name: object, password: object) -> int:
        display_name = clean_text(display_name, 80, "Sign-in name", True)
        hashed = password_hash(password)
        with closing(self.db()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                    raise TogetherError("Together is already set up. Sign in instead.")
                if not available_sign_in_name(db, display_name):
                    raise TogetherError("Choose a different sign-in name.")
                user = db.execute("INSERT INTO users(username,display_name,password_hash) VALUES(?,?,?)",
                                  ("parent_one", display_name, hashed))
                db.commit()
                return user.lastrowid
            except sqlite3.IntegrityError as exc:
                db.rollback()
                raise TogetherError("Together is already set up. Sign in instead.") from exc
            except TogetherError:
                db.rollback()
                raise

    def change_sign_in_name(self, user_id: int, current_password: object, name: object) -> None:
        name = clean_text(name, 80, "Sign-in name", True)
        if not isinstance(current_password, str):
            raise TogetherError("Enter your current password.")
        with closing(self.db()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                user = db.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
                if not user or not password_matches(current_password, user["password_hash"]):
                    raise TogetherError("Current password was not recognized.")
                if not available_sign_in_name(db, name, user_id):
                    raise TogetherError("Choose a different sign-in name.")
                db.execute("UPDATE users SET display_name=? WHERE id=?", (name, user_id))
                db.commit()
            except TogetherError:
                db.rollback()
                raise

    def counts(self) -> tuple[int, int]:
        with closing(self.db()) as db:
            users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            shared = db.execute("SELECT COUNT(*) FROM items WHERE scope='shared'").fetchone()[0]
        return users, shared

    def parent_names(self) -> dict[str, str]:
        """Display names shared between the two parent accounts."""
        with closing(self.db()) as db:
            return {row["username"]: row["display_name"] for row in db.execute(
                "SELECT username,display_name FROM users WHERE username IN ('parent_one','parent_two')")}

    def create_parent_invite(self) -> str:
        """Prepare a one-use code; the caller must authenticate Parent One first."""
        code = secrets.token_urlsafe(24)
        now = int(time.time())
        with closing(self.db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM users WHERE username='parent_two'").fetchone():
                raise TogetherError("Parent Two already has an account.")
            if not db.execute("SELECT 1 FROM users WHERE username='parent_one'").fetchone():
                raise TogetherError("Parent One must join first.")
            if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] != 1:
                raise TogetherError("The second parent account already exists.")
            db.execute("DELETE FROM parent_invites WHERE username='parent_two' OR expires<?", (now,))
            db.execute("INSERT INTO parent_invites VALUES(?,?,?)",
                       (hashlib.sha256(code.encode()).hexdigest(), "parent_two", now + 86400))
        return code

    def accept_parent_invite(self, code: object, password: object, display_name: object = "Parent Two") -> int:
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", code):
            raise TogetherError("Invitation code expired or incorrect.")
        if not isinstance(password, str) or len(password) > 256:
            raise TogetherError("Choose a password.")
        display_name = clean_text(display_name, 80, "Display name", True)
        with closing(self.db()) as db:
            if not db.execute("SELECT 1 FROM parent_invites WHERE code_hash=? AND expires>?",
                              (hashlib.sha256(code.encode()).hexdigest(), int(time.time()))).fetchone():
                raise TogetherError("Invitation code expired or incorrect.")
        hashed = password_hash(password)
        with closing(self.db()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT username FROM parent_invites WHERE code_hash=? AND expires>?",
                                 (hashlib.sha256(code.encode()).hexdigest(), int(time.time()))).fetchone()
                if not row or row[0] != "parent_two" or db.execute("SELECT COUNT(*) FROM users").fetchone()[0] != 1:
                    raise TogetherError("Invitation code expired or incorrect.")
                if not available_sign_in_name(db, display_name):
                    raise TogetherError("Choose a different sign-in name.")
                user = db.execute("INSERT INTO users(username,display_name,password_hash) VALUES(?,?,?)",
                                  ("parent_two", display_name, hashed))
                db.execute("DELETE FROM parent_invites WHERE username='parent_two'")
                db.commit()
                return user.lastrowid
            except sqlite3.IntegrityError:
                db.rollback()
                raise TogetherError("Invitation code expired or incorrect.")
            except TogetherError:
                db.rollback()
                raise

    def authenticate(self, username: str, password: str) -> dict | None:
        if (not isinstance(username, str) or len(username) > 80
                or not isinstance(password, str) or len(password) > 256):
            return None
        username = username.strip().casefold()
        now = int(time.time())
        with closing(self.db()) as db:
            row = sign_in_account(db, username)
            attempt_key = row["username"] if row else username
            attempt = db.execute("SELECT window_start,attempts FROM login_attempts WHERE username=?",
                                 (attempt_key,)).fetchone()
            if attempt and attempt['window_start'] > now - 900 and attempt['attempts'] >= 10:
                return None
        valid = password_matches(password, row['password_hash'] if row else DUMMY_HASH)
        with closing(self.db()) as db, db:
            if row and valid:
                db.execute("DELETE FROM login_attempts WHERE username=?", (attempt_key,))
            else:
                db.execute("INSERT INTO login_attempts VALUES(?,?,1) ON CONFLICT(username) DO UPDATE SET "
                           "window_start=CASE WHEN window_start<? THEN excluded.window_start ELSE window_start END, "
                           "attempts=CASE WHEN window_start<? THEN 1 ELSE attempts+1 END",
                           (attempt_key, now, now - 900, now - 900))
        if row and valid:
            return {"id": row["id"], "username": row["username"], "display_name": row["display_name"]}
        return None

    def reset_password(self, username: str, new_password: str) -> None:
        username = clean_text(username.lower(), 40, "Username", True)
        if not isinstance(new_password, str) or len(new_password) > 256:
            raise TogetherError("Choose a password under 257 characters.")
        hashed = password_hash(new_password)
        with closing(self.db()) as db, db:
            row = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
            if not row:
                raise TogetherError("That account does not exist.")
            db.execute("UPDATE users SET password_hash=? WHERE id=?", (hashed, row["id"]))
            db.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
            db.execute("DELETE FROM password_recovery WHERE user_id=?", (row["id"],))
            db.execute("DELETE FROM login_attempts WHERE username=?", (username,))

    def recovery_hint(self, username: object) -> str:
        if not isinstance(username, str) or len(username) > 80:
            return ""
        with closing(self.db()) as db:
            account = sign_in_account(db, username)
            row = db.execute("SELECT hint FROM password_recovery WHERE user_id=?",
                             (account["id"],)).fetchone() if account else None
        return row["hint"] if row else ""

    def configure_recovery(self, user_id: int, current_password: object, hint: object) -> str:
        if type(user_id) is not int or not isinstance(current_password, str):
            raise TogetherError("Enter your current password.")
        hint = clean_text(hint, 120, "Hint")
        if "\n" in hint or "\r" in hint or (hint and current_password.casefold() in hint.casefold()):
            raise TogetherError("Use a short reminder, not your password or private information.")
        code = secrets.token_urlsafe(24)
        digest = hashlib.sha256(code.encode()).hexdigest()
        with closing(self.db()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
            if not row or not password_matches(current_password, row["password_hash"]):
                db.rollback()
                raise TogetherError("Current password was not recognized.")
            db.execute("""INSERT INTO password_recovery(user_id,hint,code_hash,created_at)
                VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                hint=excluded.hint,code_hash=excluded.code_hash,created_at=excluded.created_at""",
                (user_id, hint, digest, int(time.time())))
            db.commit()
        return code

    def recover_password(self, username: object, code: object, new_password: object) -> None:
        if (not isinstance(username, str) or len(username) > 80
                or not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", code)):
            raise TogetherError("Backup code or sign-in name was not recognized.")
        if not isinstance(new_password, str) or len(new_password) > 256:
            raise TogetherError("Choose a password under 257 characters.")
        hashed = password_hash(new_password)
        digest = hashlib.sha256(code.encode()).hexdigest()
        with closing(self.db()) as db:
            db.execute("BEGIN IMMEDIATE")
            account = sign_in_account(db, username)
            row = db.execute("SELECT code_hash FROM password_recovery WHERE user_id=?",
                             (account["id"],)).fetchone() if account else None
            stored = row["code_hash"] if row and row["code_hash"] else "0" * 64
            if not hmac.compare_digest(digest, stored):
                db.rollback()
                raise TogetherError("Backup code or sign-in name was not recognized.")
            db.execute("UPDATE users SET password_hash=? WHERE id=?", (hashed, account["id"]))
            db.execute("UPDATE password_recovery SET code_hash='' WHERE user_id=?", (account["id"],))
            db.execute("DELETE FROM sessions WHERE user_id=?", (account["id"],))
            db.execute("DELETE FROM login_attempts WHERE username=?", (account["username"],))
            db.commit()

    def new_session(self, user_id: int) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        with closing(self.db()) as db, db:
            db.execute("DELETE FROM sessions WHERE expires < ?", (int(time.time()),))
            db.execute("INSERT INTO sessions VALUES (?,?,?,?)",
                       (hashlib.sha256(token.encode()).hexdigest(), user_id, csrf,
                        int(time.time()) + SESSION_SECONDS))
        return token, csrf

    def session(self, token: str) -> dict | None:
        if not token or len(token) > 128:
            return None
        with closing(self.db()) as db:
            row = db.execute("""SELECT u.id,u.username,u.display_name,s.csrf FROM sessions s
                JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>?""",
                (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
        return dict(row) if row else None

    def end_session(self, token: str) -> None:
        with closing(self.db()) as db, db:
            db.execute("DELETE FROM sessions WHERE token_hash=?",
                       (hashlib.sha256(token.encode()).hexdigest(),))

    def pair_child_code(self, child: str) -> str:
        """Create a short-lived one-use code for an adult to enter on a tablet."""
        if child not in ("child_one", "child_two"):
            raise TogetherError("Choose Child One or Child Two.")
        code = secrets.token_hex(8)  # 64 bits; entered once by a parent.
        now = int(time.time())
        with closing(self.db()) as db, db:
            db.execute("DELETE FROM child_pairings WHERE expires<?", (now,))
            db.execute("INSERT INTO child_pairings VALUES(?,?,?)",
                       (hashlib.sha256(code.encode()).hexdigest(), child, now + 600))
        return code

    def consume_child_code(self, code: str, parent_token: str = "") -> tuple[str, str, str] | None:
        if not isinstance(code, str) or not re.fullmatch("[a-f0-9]{16}", code):
            return None
        with closing(self.db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            row = db.execute("SELECT child FROM child_pairings WHERE code_hash=? AND expires>?",
                             (hashlib.sha256(code.encode()).hexdigest(), now)).fetchone()
            if not row:
                return None
            # Handing this browser to a child ends only its own adult session.
            if parent_token:
                db.execute("DELETE FROM sessions WHERE token_hash=?",
                           (hashlib.sha256(parent_token.encode()).hexdigest(),))
            db.execute("DELETE FROM child_pairings WHERE code_hash=?",
                       (hashlib.sha256(code.encode()).hexdigest(),))
            token = secrets.token_urlsafe(32)
            csrf = secrets.token_urlsafe(24)
            db.execute("INSERT INTO child_sessions VALUES(?,?,?,?)",
                       (hashlib.sha256(token.encode()).hexdigest(), row["child"], csrf,
                        now + 30 * 86400))
        return row["child"], token, csrf

    def child_session(self, token: str) -> dict | None:
        if not token or len(token) > 128:
            return None
        with closing(self.db()) as db:
            row = db.execute("SELECT child,csrf FROM child_sessions WHERE token_hash=? AND expires>?",
                             (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
        return dict(row) if row else None

    def end_child_session(self, token: str) -> None:
        with closing(self.db()) as db, db:
            db.execute("DELETE FROM child_sessions WHERE token_hash=?",
                       (hashlib.sha256(token.encode()).hexdigest(),))

    def view(self, user_id: int) -> dict:
        with closing(self.db()) as db:
            users = [dict(r) for r in db.execute("SELECT id,username,display_name FROM users ORDER BY id")]
            items = [dict(r) for r in db.execute("""SELECT i.*,u.display_name AS author_name
                FROM items i JOIN users u ON u.id=i.author_id
                WHERE i.scope='shared' OR i.author_id=? ORDER BY i.updated_at DESC,i.id DESC""",
                (user_id,))]
            for item in items:
                item["events"] = [dict(r) for r in db.execute("""SELECT e.action,e.note,e.created_at,
                    u.display_name AS actor_name FROM events e JOIN users u ON u.id=e.actor_id
                    WHERE e.item_id=? ORDER BY e.id""", (item["id"],))]
        return {"users": users, "items": items}

    def create(self, user_id: int, payload: dict) -> int:
        if not isinstance(payload, dict):
            raise TogetherError("Invalid item.")
        scope, section, kind = (payload.get(k) for k in ("scope", "section", "kind"))
        if (not isinstance(scope, str) or not isinstance(section, str) or
            not isinstance(kind, str) or scope not in SCOPES or
            section not in SECTIONS or kind not in KINDS):
            raise TogetherError("Choose a valid space, section, and kind.")
        title = clean_text(payload.get("title"), 120, "Title", True)
        body = clean_text(payload.get("body", ""), 2000, "Details")
        due = clean_text(payload.get("due_date", ""), 10, "Date")
        if due:
            from datetime import date
            try:
                if date.fromisoformat(due).isoformat() != due:
                    raise ValueError
            except ValueError as exc:
                raise TogetherError("Date must be YYYY-MM-DD.") from exc
        status = "suggested" if kind == "proposal" and scope == "shared" else "posted"
        now = int(time.time())
        with closing(self.db()) as db, db:
            row = db.execute("""INSERT INTO items
                (author_id,scope,section,kind,title,body,due_date,status,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (user_id, scope, section, kind, title, body, due, status, now, now))
            db.execute("INSERT INTO events(item_id,actor_id,action,note,created_at) VALUES (?,?,?,?,?)",
                       (row.lastrowid, user_id, "created", "", now))
            return row.lastrowid

    def respond(self, user_id: int, item_id: int, action: str, note: str = "") -> None:
        note = clean_text(note, 1000, "Response")
        if not isinstance(action, str) or action not in {"agree", "suggest_change", "decline", "cancel"}:
            raise TogetherError("Invalid response.")
        with closing(self.db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
            if not row or row["scope"] != "shared" or row["kind"] != "proposal":
                raise TogetherError("Proposal unavailable.")
            status = row["status"]
            author = row["author_id"]
            last_change = db.execute("""SELECT actor_id FROM events WHERE item_id=? AND action='suggest_change'
                ORDER BY id DESC LIMIT 1""", (item_id,)).fetchone()
            if action == "cancel":
                if user_id != author or status not in {"suggested", "change_suggested"}:
                    raise TogetherError("Only the proposer can cancel an open proposal.")
                next_status = "canceled"
            elif action == "suggest_change":
                if user_id == author or status != "suggested" or not note:
                    raise TogetherError("The recipient must describe the suggested change.")
                next_status = "change_suggested"
            elif status == "suggested" and user_id != author:
                next_status = "agreed" if action == "agree" else "declined"
            elif (status == "change_suggested" and user_id == author and last_change
                  and last_change["actor_id"] != user_id):
                next_status = "agreed" if action == "agree" else "declined"
            else:
                raise TogetherError("This response is not available for this proposal.")
            now = int(time.time())
            db.execute("UPDATE items SET status=?,updated_at=?,version=version+1 WHERE id=?",
                       (next_status, now, item_id))
            db.execute("INSERT INTO events(item_id,actor_id,action,note,created_at) VALUES (?,?,?,?,?)",
                       (item_id, user_id, action, note, now))

    def reply(self, user_id: int, item_id: int, note: str) -> None:
        note = clean_text(note, 1000, "Reply", True)
        with closing(self.db()) as db, db:
            row = db.execute("SELECT scope FROM items WHERE id=?", (item_id,)).fetchone()
            if not row or row["scope"] != "shared":
                raise TogetherError("Shared item unavailable.")
            now = int(time.time())
            db.execute("INSERT INTO events(item_id,actor_id,action,note,created_at) VALUES (?,?,?,?,?)",
                       (item_id, user_id, "reply", note, now))
            db.execute("UPDATE items SET updated_at=?,version=version+1 WHERE id=?", (now, item_id))

    def complete_task(self, user_id: int, item_id: int) -> None:
        with closing(self.db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
            if not row or row["kind"] != "task" or row["status"] != "posted" or (
                row["scope"] == "private" and row["author_id"] != user_id
            ):
                raise TogetherError("Task unavailable.")
            now = int(time.time())
            db.execute("UPDATE items SET status='done',updated_at=?,version=version+1 WHERE id=?",
                       (now, item_id))
            db.execute("INSERT INTO events(item_id,actor_id,action,note,created_at) VALUES (?,?,?,?,?)",
                       (item_id, user_id, "completed", "", now))
