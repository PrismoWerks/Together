-- Generated from the Together Python models with fictional sample data.
-- The Python ensure functions are authoritative for migrations.
PRAGMA foreign_keys=ON;

CREATE TABLE child_pairings (
                    code_hash TEXT PRIMARY KEY, child TEXT NOT NULL,
                    expires INTEGER NOT NULL
                );

CREATE TABLE child_sessions (
                    token_hash TEXT PRIMARY KEY, child TEXT NOT NULL,
                    csrf TEXT NOT NULL, expires INTEGER NOT NULL
                );

CREATE TABLE events (
                    id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id),
                    actor_id INTEGER NOT NULL REFERENCES users(id),
                    action TEXT NOT NULL, note TEXT NOT NULL, created_at INTEGER NOT NULL
                );

CREATE TABLE items (
                    id INTEGER PRIMARY KEY, author_id INTEGER NOT NULL REFERENCES users(id),
                    scope TEXT NOT NULL CHECK(scope IN ('private','shared')),
                    section TEXT NOT NULL CHECK(section IN ('kids','home','us')),
                    kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                    due_date TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
                    created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1
                );

CREATE TABLE login_attempts (
                    username TEXT PRIMARY KEY, window_start INTEGER NOT NULL,
                    attempts INTEGER NOT NULL
                );

CREATE TABLE parent_invites (
                    code_hash TEXT PRIMARY KEY, username TEXT NOT NULL,
                    expires INTEGER NOT NULL
                );

CREATE TABLE password_recovery (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id),
                    hint TEXT NOT NULL DEFAULT '',
                    code_hash TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                );

CREATE TABLE sessions (
                    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                    csrf TEXT NOT NULL, expires INTEGER NOT NULL
                );

CREATE TABLE users (
                    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL, password_hash TEXT NOT NULL
                );

CREATE INDEX events_item ON events(item_id,id);

CREATE INDEX items_scope_author ON items(scope,author_id,updated_at);
