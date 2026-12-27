"""Fictional backup migration checks for the installed local service."""

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from . import family_records, home_bridge, local_home_data, migrate_local, parenting_schedule, schedule_requests, together_plans
from .core import Store
from .supperlist_connector import Connector


class LocalMigrationTests(unittest.TestCase):
    def test_keeps_account_and_private_plan_in_new_standalone_store(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            auth = root / "legacy-auth.sqlite"
            shared = root / "legacy-home.sqlite"
            old_store = Store(auth)
            Connector(old_store)
            user_id = old_store.add_user("parent_one", "Alex", "a fictional long password")
            with closing(old_store.db()) as db, db:
                db.execute("UPDATE users SET username='legacy_alpha' WHERE id=?", (user_id,))
                db.execute("INSERT INTO sessions(token_hash,user_id,csrf,expires) VALUES(?,?,?,?)",
                           ("fictional-token-hash", user_id, "fictional-csrf", 4102444800))
            with closing(local_home_data.database(shared)) as db:
                family_records.ensure(db)
                schedule_requests.ensure(db)
                plan_id = together_plans.create(db, "parent_one", "meal", "Fictional dinner",
                                                day="2027-01-11", meal_slot="dinner",
                                                meal_for="child_one", meal_visibility="private")
                group_id = together_plans.create(db, "parent_one", "meal", "Fictional group dinner",
                                                 day="2027-01-12", meal_slot="dinner",
                                                 meal_for="children", meal_visibility="private")
                rotation_id = parenting_schedule.propose(db, "parent_one", dict(
                    effective_day="2027-01-11", weeks=1,
                    overnights=["parent_one", "parent_two"] * 3 + ["parent_one"]))
                parenting_schedule.respond(db, "parent_two", rotation_id, "agree")
                db.execute("PRAGMA ignore_check_constraints=ON")
                with db:
                    db.execute("UPDATE together_plans SET author='legacy_alpha',meal_for='legacy_child_a' WHERE id=?",
                               (plan_id,))
                    db.execute("UPDATE together_plans SET author='legacy_alpha',meal_for='boys' WHERE id=?",
                               (group_id,))
                    db.execute("""UPDATE together_rotations SET author='legacy_alpha',
                        decided_by='legacy_beta', overnights=? WHERE id=?""",
                        ('["legacy_alpha","legacy_beta","legacy_alpha","legacy_beta",'
                         '"legacy_alpha","legacy_beta","legacy_alpha"]', rotation_id))
                    db.execute("""UPDATE together_rotation_events SET actor=CASE actor
                        WHEN 'parent_one' THEN 'legacy_alpha' ELSE 'legacy_beta' END
                        WHERE rotation_id=?""", (rotation_id,))
            destination = root / "together"
            counts = migrate_local.migrate(
                auth, shared, destination,
                {"legacy_alpha": "parent_one", "legacy_beta": "parent_two"},
                {"legacy_child_a": "child_one", "legacy_child_b": "child_two"})
            self.assertEqual(counts["users"], 1)
            self.assertEqual(counts["together_plans"], 2)
            self.assertEqual(counts["together_rotations"], 1)
            self.assertEqual(counts["together_rotation_events"], 2)
            with closing(sqlite3.connect(destination / "together.sqlite")) as db:
                self.assertEqual(db.execute("SELECT username FROM users").fetchone()[0], "parent_one")
                self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 1)
            with patch.dict(os.environ, TOGETHER_DATA_DIR=str(destination)), patch.object(home_bridge, "_source", return_value={}):
                first = home_bridge.snapshot("parent_one")
                second = home_bridge.snapshot("parent_two")
                child = home_bridge.child_snapshot("child_one")
            self.assertEqual({row["title"] for row in first["plans"]},
                             {"Fictional dinner", "Fictional group dinner"})
            self.assertEqual(second["plans"], [])
            self.assertFalse(any(row.get("title") == "Fictional dinner" for row in child["calendar"]))
            with closing(local_home_data.database(destination / "home_shared.sqlite")) as db:
                self.assertEqual(set(map(tuple, db.execute("SELECT author,meal_for FROM together_plans"))),
                                 {("parent_one", "child_one"), ("parent_one", "children")})
                rotation = parenting_schedule.feed(db, "parent_one")[0]
                self.assertEqual(rotation["author"], "parent_one")
                self.assertEqual(rotation["decided_by"], "parent_two")
                self.assertEqual(rotation["overnights"][:2], ["parent_one", "parent_two"])
                self.assertEqual([event["actor"] for event in rotation["events"]],
                                 ["parent_one", "parent_two"])
                self.assertEqual(parenting_schedule.overnights_between(db, "2027-01-11", "2027-01-12"),
                                 [{"date": "2027-01-11", "owner": "parent_one", "rotation_id": rotation_id},
                                  {"date": "2027-01-12", "owner": "parent_two", "rotation_id": rotation_id}])
                together_plans.create(db, "parent_two", "note", "Future fictional note")
            with self.assertRaises(ValueError):
                migrate_local.migrate(auth, shared, destination,
                                      {"legacy_alpha": "parent_one", "legacy_beta": "parent_two"},
                                      {"legacy_child_a": "child_one", "legacy_child_b": "child_two"})


if __name__ == "__main__":
    unittest.main()
