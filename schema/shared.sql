-- Generated from the Together Python models with fictional sample data.
-- The Python ensure functions are authoritative for migrations.
PRAGMA foreign_keys=ON;

CREATE TABLE together_meal_settings (
            parent TEXT PRIMARY KEY CHECK(parent IN ('parent_one','parent_two')),
            pickup_store TEXT NOT NULL DEFAULT '' CHECK(pickup_store IN ('','jewel','target','walmart'))
        );

CREATE TABLE together_plan_replies (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL REFERENCES together_plans(id),
            author TEXT NOT NULL CHECK(author IN ('parent_one','parent_two')),
            body TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );

CREATE TABLE together_plans (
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
        );

CREATE TABLE together_posts (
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
        );

CREATE INDEX together_plan_replies_plan ON together_plan_replies(plan_id,id);

CREATE INDEX together_plans_day ON together_plans(day,status);
