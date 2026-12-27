"""Browser projections must exclude adult private Home data."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import home_bridge


class HomeBridgeTests(unittest.TestCase):
    def test_home_source_does_not_redirect_together_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "fictional-home"
            source.mkdir()
            (source / "home_link.py").write_text("def gup_readings(): return {}\n"
                                                 "def active_sources(data): return data\n")
            (source / "home_data.py").write_text("def database(): raise AssertionError('Wrong store')\n")
            env = {**os.environ, "PRISMO_HOME_CHECKOUT": str(source),
                   "TOGETHER_DATA_DIR": str(root / "data")}
            code = ("from together import home_bridge\n"
                    "with home_bridge.home_data.database() as db:\n"
                    "  assert db.execute('SELECT count(*) FROM together_plans').fetchone()[0] == 0\n"
                    "assert home_bridge.home_data.__name__.endswith('local_home_data')\n")
            result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parent.parent,
                                    env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_parent_meal_sources_and_private_plans_are_isolated(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, TOGETHER_DATA_DIR=temp):
            with patch.object(home_bridge, "_source", return_value={"family": {"kids": {
                "meals": {"available": True, "recipes": [{"title": "Private recipe"}],
                          "kids_slots": [{"date": "2026-12-19", "child": "Child One",
                                          "meals": ["Lunch"]}]}}}}):
                with home_bridge.home_data.database() as db:
                    private = home_bridge.together_plans.create(
                        db, "parent_two", "meal", "Pasta at Parent Two's", day="2026-12-19",
                        meal_slot="dinner", meal_for="children", meal_visibility="private")
                parent_one = home_bridge.snapshot("parent_one")
                parent_two = home_bridge.snapshot("parent_two")
                self.assertNotIn(private, [row["id"] for row in parent_one["plans"]])
                self.assertIn(private, [row["id"] for row in parent_two["plans"]])
                self.assertTrue(parent_one["meals"]["available"])
                self.assertFalse(parent_two["meals"]["available"])
                self.assertNotIn("Private recipe", str(parent_two))

    def test_child_projection_excludes_parent_drafts_and_private_feed(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, TOGETHER_DATA_DIR=temp):
            with patch.object(home_bridge, "_source", return_value={
                "generated_at": 10,
                "schedule": {"items": [{"title": "Private finances", "scope": "personal"}]},
                "family": {"kids": {
                    "calendar": [{"title": "School day", "start_date": "2026-12-18"}],
                    "meals": {"available": True, "kids_slots": [
                        {"date": "2026-12-18", "child": "Child One", "meals": ["Tacos"]}]},
                }, "parent_two": {"updates": [{"title": "Private conversation"}]}}
            }):
                with home_bridge.home_data.database() as db:
                    home_bridge.together_mailbox.create_parent(db, "parent_one", "child_one", "Pending")
                child = home_bridge.child_snapshot("child_one")
                self.assertEqual(child["posts"], [])
                self.assertIn("School day", [x["title"] for x in child["calendar"]])
                self.assertNotIn("Meal plan", [x["title"] for x in child["calendar"]])
                self.assertNotIn("Private finances", str(child))
                self.assertNotIn("Private conversation", str(child))


if __name__ == "__main__":
    unittest.main()
